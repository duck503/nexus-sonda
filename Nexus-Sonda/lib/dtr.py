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
import time

try:
    from ssr.rawdev import _io_event
except Exception:          # dtr is also used standalone
    def _io_event(msg):
        pass

__all__ = ["write_stream", "verify_written", "check_update_geometry", "inspect_single_zip_member", "ImgStreamReader", "extract_compressed_image"]

WRITE_CHUNK = 8 * 1024 * 1024   # 8 MiB window
VERIFY_CHUNK = 4 * 1024 * 1024  # 4 MiB window
SYNC_WINDOW = 64 * 1024 * 1024  # fsync every 64 MiB when extracting/writing temporaries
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

import lzma
import tarfile
import zipfile
from pathlib import Path

def inspect_single_zip_member(src_path: str):
    if not zipfile.is_zipfile(src_path):
        return None
    with zipfile.ZipFile(src_path) as zf:
        files = [
            zi for zi in zf.infolist()
            if not zi.is_dir()
            and not zi.filename.startswith("__MACOSX/")
            and not os.path.basename(zi.filename).startswith("._")
        ]
        if len(files) != 1 or not files[0].filename.lower().endswith(".img"):
            raise RuntimeError("iris_detect_failed")
        zi = files[0]
        if zi.compress_type not in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED) or zi.file_size <= 0:
            raise RuntimeError("iris_detect_failed")
        return zi.filename, int(zi.file_size)

class ImgStreamReader:
    def __init__(self, src_path: str):
        self._zf = None
        if zipfile.is_zipfile(src_path):
            self._zf = zipfile.ZipFile(src_path)
            self._f = self._zf.open(self._first_member(), "r")
            self.seekable = False
        else:
            self._f = open(src_path, "rb")
            self.seekable = True

    def _first_member(self):
        """First useful file of the zip (ignores directories, __MACOSX and ._*)."""
        files = [
            zi for zi in self._zf.infolist()
            if not zi.is_dir()
            and not zi.filename.startswith("__MACOSX/")
            and not os.path.basename(zi.filename).startswith("._")
        ]
        if not files:
            raise RuntimeError("zip_empty")
        return files[0]

    def read_exact(self, size: int) -> bytes:
        chunks = []
        rem = size
        while rem > 0:
            b = self._f.read(rem)
            if not b:
                break
            chunks.append(b)
            rem -= len(b)
        return b"".join(chunks)

    def readinto_exact(self, mv) -> int:
        """Fill the buffer mv (without making copies); returns the bytes read (< len(mv) only at the end)."""
        got, n = 0, len(mv)
        while got < n:
            r = self._f.readinto(mv[got:])
            if not r:
                break
            got += r
        return got

    def read_at(self, offset: int, size: int) -> bytes:
        if self.seekable:
            self._f.seek(offset)
            return self.read_exact(size)
        if self._zf is not None:
            self._f.close()
            self._f = self._zf.open(self._first_member(), "r")
        skip = offset
        while skip > 0:
            b = self._f.read(min(WRITE_CHUNK, skip))
            if not b:
                return b""
            skip -= len(b)
        return self.read_exact(size)

    def close(self):
        try: self._f.close()
        except Exception: pass
        if self._zf is not None:
            try: self._zf.close()
            except Exception: pass

    def __enter__(self): return self
    def __exit__(self, exc_type, exc, tb): self.close()

def extract_compressed_image(src_path: str, tmp_dir: str, out_mode: str = "human", extract_zip: bool = False) -> str:
    """Extracts .xz / .tar.gz / .7z to tmp_dir. A .zip is returned untouched (it is streamed) unless extract_zip is true:
    the engine asks for it with a hybrid image, so that every compressed hybrid is treated the same way."""
    low = src_path.lower()
    is_zip = zipfile.is_zipfile(src_path)
    zip_meta = None
    if is_zip:
        zip_meta = inspect_single_zip_member(src_path)
        if not extract_zip:
            return src_path
    elif not low.endswith((".zip", ".xz", ".tar.gz", ".tgz", ".7z")):
        return src_path
    sys.stderr.write("[0.5/4] Extracting compressed image...\n" if out_mode == "human" else "STEP:EXTRACT_IMG\n")
    sys.stderr.flush()
    def pick_one(names: list[str]) -> str:
        files = [n for n in names if not n.endswith("/") and not n.startswith("__MACOSX/") and not os.path.basename(n).startswith("._")]
        if len(files) != 1 or not files[0].lower().endswith(".img"):
            raise RuntimeError("iris_detect_failed")
        return files[0]
    def stream_copy(fobj, out_file: Path) -> str:
        pending = 0
        with open(out_file, "wb") as dst:
            while True:
                chunk = fobj.read(4 * 1024 * 1024)
                if not chunk: break
                dst.write(chunk)
                pending += len(chunk)
                if pending >= SYNC_WINDOW:   # bounds the dirty pages (smooth desktop with slow adapters)
                    dst.flush()
                    os.fsync(dst.fileno())
                    _advise_dontneed(dst.fileno(), 0, 0)
                    pending = 0
            dst.flush()
            os.fsync(dst.fileno())
        return str(out_file)
    dst_dir = Path(tmp_dir)
    if is_zip:
        member = os.path.basename(zip_meta[0])      # basename only: a member name can never leave tmp_dir
        if not member:
            raise RuntimeError("iris_detect_failed")
        with zipfile.ZipFile(src_path) as zf, zf.open(zip_meta[0], "r") as fin:
            return stream_copy(fin, dst_dir / member)
    if low.endswith((".img.xz", ".xz")):
        out_f = dst_dir / Path(src_path).stem
        if not str(out_f).lower().endswith(".img"):
            out_f = dst_dir / "extracted.img"
        with open(src_path, "rb") as raw_in, lzma.open(raw_in, "rb") as fin:
            return stream_copy(fin, out_f)
    if low.endswith((".tar.gz", ".tgz")):
        with tarfile.open(src_path, "r:gz") as tf:
            mems = {m.name: m for m in tf.getmembers() if m.isfile()}
            mem = mems[pick_one(list(mems.keys()))]
            fin = tf.extractfile(mem)
            if fin is None: raise RuntimeError("iris_detect_failed")
            return stream_copy(fin, dst_dir / os.path.basename(mem.name))
    if low.endswith(".7z"):
        try:
            out_l = subprocess.check_output(["7z", "l", "-ba", src_path], text=True)
            mem = pick_one([l.split()[-1] for l in out_l.splitlines() if l.strip()])
            out_f = dst_dir / os.path.basename(mem)
            proc = subprocess.Popen(["7z", "e", "-so", src_path, mem], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            res_p = stream_copy(proc.stdout, out_f)
            if proc.stdout: proc.stdout.close()
            if proc.wait() != 0: raise RuntimeError("iris_detect_failed")
            return res_p
        except Exception:
            raise RuntimeError("iris_detect_failed")
    return src_path

def stream_write_and_hash(img_path: str, raw_dev, total_bytes: int, out_mode: str = "human") -> str:
    h = hashlib.sha256()
    written = 0
    last_pct = -1
    raw_dev.seek(0)
    buf = bytearray(WRITE_CHUNK)   # a single reused buffer (no new bytes per chunk)
    mvb = memoryview(buf)
    with ImgStreamReader(img_path) as fin:
        while written < total_bytes:
            to_read = min(WRITE_CHUNK, total_bytes - written)
            t_a = time.perf_counter()
            got = fin.readinto_exact(mvb[:to_read])
            if not got:
                break
            t_b = time.perf_counter()
            h.update(mvb[:got])
            t_c = time.perf_counter()
            if got % 512 != 0:
                pad = 512 - (got % 512)
                buf[got:got + pad] = bytes(pad)
                got += pad
            chunk = mvb[:got]
            if hasattr(raw_dev, "last_call_max"):
                raw_dev.last_call_max = 0.0
            raw_dev.write_aligned(chunk)
            t_d = time.perf_counter()
            if t_d - t_a >= 1.0:     # slow 8 MiB stretch: shows where the time went
                _io_event(f"slow_chunk:off_mib={written // (1024 * 1024)}:total={t_d - t_a:.1f}s:"
                          f"src_read={t_b - t_a:.1f}s:hash={t_c - t_b:.1f}s:write={t_d - t_c:.1f}s:"
                          f"slowest_call={getattr(raw_dev, 'last_call_max', 0.0):.2f}s")
            written += len(chunk)
            pct = int((written * 100) / total_bytes) if total_bytes > 0 else 100
            if pct != last_pct:
                last_pct = pct
                mb_done = written // (1024 * 1024)
                mb_tot = total_bytes // (1024 * 1024)
                if out_mode == "human":
                    sys.stderr.write(f"\r[1/4] Writing drive: {pct}% ({mb_done}/{mb_tot} MB)")
                else:
                    sys.stderr.write(f"PROGRESS:{pct}%|{mb_done}/{mb_tot} MB\n")
                sys.stderr.flush()
    if out_mode == "human":
        sys.stderr.write("\n")
        sys.stderr.flush()
    raw_dev.flush()
    if written < total_bytes:
        raise RuntimeError(f"image_truncated:wrote_{written}_of_{total_bytes}")
    return h.hexdigest()

def _first_diff(a: bytes, b: bytes) -> int:
    n = min(len(a), len(b))
    step = 4096
    for i in range(0, n, step):
        if a[i:i + step] != b[i:i + step]:
            j = i
            while j < min(i + step, n) and a[j] == b[j]:
                j += 1
            return j
    return n if len(a) != len(b) else -1

def _locate_mismatch(img_path: str, raw_dev, total_bytes: int) -> int:
    """Second pass (only if verification already failed): first differing offset."""
    with ImgStreamReader(img_path) as fin:
        off = 0
        while off < total_bytes:
            step = min(VERIFY_CHUNK, total_bytes - off)
            ib = fin.read_exact(step)
            db = raw_dev.read_at(off, step)
            k = _first_diff(ib, db)
            if k >= 0:
                return off + k
            off += step
    return -1

def _verify_progress(pct: int, done: int, total: int, out_mode: str) -> None:
    """Progress of the full (strict) read-back. Its own prefix: PROGRESS: means "writing" to the GUI and to integrators."""
    mb = f"{done // 1048576}/{total // 1048576} MB"
    if out_mode == "human":
        sys.stderr.write(f"\r      Verifying drive: {pct}% ({mb})")
    else:
        sys.stderr.write(f"VERIFY_PROGRESS:{pct}%|{mb}\n")
    sys.stderr.flush()


def verify_disk_raw(img_path: str, raw_dev, total_bytes: int, mode: str, img_sha: str, out_mode: str = "human") -> str:
    sys.stderr.write(f"[1.5/4] Verifying written disk ({mode})...\n" if out_mode == "human" else "VERIFYING_HASH\n")
    sys.stderr.flush()
    if mode == "fast":
        head_len = min(total_bytes, 64 * 1024 * 1024)
        tail_len = min(max(0, total_bytes - head_len), 16 * 1024 * 1024)
        with ImgStreamReader(img_path) as fin:
            ih = fin.read_exact(head_len)
            dh = raw_dev.read_at(0, head_len)
            if ih != dh:
                raise RuntimeError(f"verification_failed:head_off_{_first_diff(ih, dh)}_of_{total_bytes}")
            if tail_len > 0 and fin.seekable:
                tail_off = ((total_bytes - tail_len) // 512) * 512
                actual_tail = total_bytes - tail_off
                it = fin.read_at(tail_off, actual_tail)
                dt = raw_dev.read_at(tail_off, actual_tail)
                if it != dt:
                    raise RuntimeError(f"verification_failed:tail_off_{tail_off + _first_diff(it, dt)}_of_{total_bytes}")
        return "fast_verified"
    h = hashlib.sha256()
    checked = 0
    last_pct = -1
    while True:
        pct = int(checked * 100 / total_bytes) if total_bytes > 0 else 100
        if pct != last_pct:      # at most 101 lines, so a stalled read is visible and a slow one is not silent
            last_pct = pct
            _verify_progress(pct, checked, total_bytes, out_mode)
        if checked >= total_bytes:
            break
        step = min(WRITE_CHUNK, total_bytes - checked)
        block = raw_dev.read_at(checked, step)
        if len(block) != step:
            if out_mode == "human":
                sys.stderr.write("\n")
            raise RuntimeError(f"verification_failed:short_read_off_{checked}_of_{total_bytes}")
        h.update(block)
        checked += step
    if out_mode == "human":
        sys.stderr.write("\n")
        sys.stderr.flush()
    disk_sha = h.hexdigest()
    if disk_sha != img_sha:
        off = _locate_mismatch(img_path, raw_dev, total_bytes)
        raise RuntimeError(f"verification_failed:off_{off}_of_{total_bytes}")
    return disk_sha
