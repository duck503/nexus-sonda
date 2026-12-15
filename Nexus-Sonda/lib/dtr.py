#!/usr/bin/env python3
"""
DTR (Voyager Digital Tape Recorder) — Bounded 8 MiB streaming writer,
single-pass SHA-256, and strict/fast verification engine for Nexus Sonda.
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys

__all__ = ["write_stream", "verify_written", "check_update_geometry"]

WRITE_CHUNK = 8 * 1024 * 1024   # 8 MiB window
VERIFY_CHUNK = 4 * 1024 * 1024  # 4 MiB window
FAST_HEAD = 64 * 1024 * 1024    # First 64 MiB (MBR, APA, OSD, system)
FAST_TAIL = 16 * 1024 * 1024    # Last 16 MiB (fake capacity detection)

def _advise_dontneed(fd: int, offset: int, length: int) -> None:
    try:
        os.posix_fadvise(fd, offset, length, os.POSIX_FADV_DONTNEED)
    except Exception:
        pass

def _advise_noreuse(fd: int) -> None:
    try:
        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_NOREUSE)
    except Exception:
        pass

def write_stream(img_path: str, dev_path: str, max_bytes: int = 0, report_progress: bool = True) -> dict:
    """Writes img_path to dev_path in 8 MiB windows while computing source SHA-256 on the fly."""
    h_img = hashlib.sha256()
    written = 0
    last_pct = -1
    tot = max_bytes if max_bytes > 0 else os.path.getsize(img_path)

    with open(img_path, "rb") as f_in, open(dev_path, "r+b", buffering=0) as f_out:
        _advise_noreuse(f_in.fileno())
        while True:
            if max_bytes > 0 and written >= max_bytes:
                break
            to_read = WRITE_CHUNK if max_bytes <= 0 else min(WRITE_CHUNK, max_bytes - written)
            buf = f_in.read(to_read)
            if not buf:
                if max_bytes > 0 and written < max_bytes:
                    raise OSError("unexpected_eof")
                break
            h_img.update(buf)
            mv = memoryview(buf)
            while mv:
                w = f_out.write(mv)
                if not w:
                    raise OSError("short_write")
                mv = mv[w:]
            f_out.flush()
            os.fsync(f_out.fileno())
            _advise_dontneed(f_in.fileno(), written, len(buf))
            written += len(buf)
            if report_progress:
                pct = min(100, int(written * 100 / max(1, tot)))
                if pct != last_pct:
                    last_pct = pct
                    print(f"PROGRESS:{pct}% | {written // 1048576}/{tot // 1048576} MB", file=sys.stderr, flush=True)

    return {"written_bytes": written, "image_sha256": h_img.hexdigest()}

def _hash_region(fd: int, start: int, length: int) -> str:
    h = hashlib.sha256()
    os.lseek(fd, start, os.SEEK_SET)
    done = 0
    while done < length:
        b = os.read(fd, min(VERIFY_CHUNK, length - done))
        if not b:
            break
        h.update(b)
        _advise_dontneed(fd, start + done, len(b))
        done += len(b)
    return h.hexdigest()

def _hash_path(path: str, limit: int) -> str:
    h = hashlib.sha256()
    done = 0
    with open(path, "rb") as f:
        _advise_noreuse(f.fileno())
        while done < limit:
            b = f.read(min(VERIFY_CHUNK, limit - done))
            if not b:
                break
            h.update(b)
            _advise_dontneed(f.fileno(), done, len(b))
            done += len(b)
    return h.hexdigest()

def verify_written(img_path: str, dev_path: str, total_bytes: int, mode: str = "strict", precomputed_img_sha: str = "") -> dict:
    """Verifies written bytes against source image using 'strict' (full) or 'fast' (head+tail+mid)."""
    if mode == "strict":
        dev_sha = _hash_path(dev_path, total_bytes)
        img_sha = precomputed_img_sha or _hash_path(img_path, total_bytes)
        return {"ok": dev_sha == img_sha, "mode": "strict", "image_sha256": img_sha, "disk_sha256": dev_sha}

    if total_bytes <= (FAST_HEAD + FAST_TAIL):
        res = verify_written(img_path, dev_path, total_bytes, mode="strict", precomputed_img_sha=precomputed_img_sha)
        if res["ok"]:
            res["disk_sha256"] = "fast_verified"
        return res

    mid_off = ((total_bytes // 2) // 4096) * 4096
    mid_len = min(VERIFY_CHUNK, total_bytes - mid_off)
    regions = [(0, FAST_HEAD), (mid_off, mid_len), (total_bytes - FAST_TAIL, FAST_TAIL)]

    with open(img_path, "rb") as f_in, open(dev_path, "rb") as f_dev:
        _advise_noreuse(f_in.fileno())
        _advise_noreuse(f_dev.fileno())
        for off, length in regions:
            if _hash_region(f_in.fileno(), off, length) != _hash_region(f_dev.fileno(), off, length):
                return {"ok": False, "mode": "fast", "failed_offset": off}

    return {"ok": True, "mode": "fast", "image_sha256": precomputed_img_sha, "disk_sha256": "fast_verified"}

def check_update_geometry(img_path: str, dev_path: str) -> dict:
    """Validates MBR partition 1-3 compatibility between source image and target drive."""
    ti = json.loads(subprocess.check_output(["sfdisk", "-J", img_path], text=True))["partitiontable"]
    td = json.loads(subprocess.check_output(["sfdisk", "-J", dev_path], text=True))["partitiontable"]
    if ti.get("label") != "dos" or td.get("label") != "dos" or int(td.get("sectorsize", 512)) != 512:
        raise RuntimeError("geom_mismatch")
    pi = {x["node"][-1]: x for x in ti["partitions"]}
    pd = {x["node"][-1]: x for x in td["partitions"]}
    for k in ("1", "2"):
        if k not in pi or k not in pd or int(pi[k]["start"]) != int(pd[k]["start"]) or int(pi[k]["size"]) != int(pd[k]["size"]):
            raise RuntimeError("geom_mismatch")
    if "3" not in pi or "3" not in pd or int(pi["3"]["start"]) != int(pd["3"]["start"]) or int(pd["3"]["size"]) < int(pi["3"]["size"]):
        raise RuntimeError("geom_mismatch")
    return {
        "p3_start": int(pi["3"]["start"]),
        "p3_size": int(pd["3"]["size"]),
        "p3_type": str(pd["3"].get("type", "7")),
    }

def main() -> None:
    ap = argparse.ArgumentParser(description="Voyager DTR — Bounded I/O & Verification Engine")
    sub = ap.add_subparsers(dest="cmd", required=True)

    w = sub.add_parser("write")
    w.add_argument("--img", required=True)
    w.add_argument("--dev", required=True)
    w.add_argument("--bytes", type=int, default=0)
    w.add_argument("--no-progress", action="store_true")

    v = sub.add_parser("verify")
    v.add_argument("--img", required=True)
    v.add_argument("--dev", required=True)
    v.add_argument("--bytes", type=int, required=True)
    v.add_argument("--mode", choices=("strict", "fast"), default="strict")
    v.add_argument("--img-sha", default="")

    g = sub.add_parser("geom")
    g.add_argument("--img", required=True)
    g.add_argument("--dev", required=True)

    args = ap.parse_args()
    try:
        if args.cmd == "write":
            res = write_stream(args.img, args.dev, args.bytes, not args.no_progress)
            print(json.dumps({"schema_version": 1, "status": "ok", **res}))
        elif args.cmd == "verify":
            res = verify_written(args.img, args.dev, args.bytes, args.mode, args.img_sha)
            print(json.dumps({"schema_version": 1, "status": "ok" if res["ok"] else "error", **res}))
            sys.exit(0 if res["ok"] else 4)
        elif args.cmd == "geom":
            res = check_update_geometry(args.img, args.dev)
            print(json.dumps({"schema_version": 1, "status": "ok", **res}))
    except Exception as e:
        print(json.dumps({"schema_version": 1, "status": "error", "error": str(e)}), file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
