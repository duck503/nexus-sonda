#!/usr/bin/env python3
import json
import hashlib, os, re, subprocess, sys, lzma, zipfile
from pathlib import Path

try: os.nice(15)
except Exception: pass
HOST = "github.com"

def get_sorted_tags(repo):
    r = repo.strip("/")
    out = subprocess.check_output(["git", "ls-remote", "--tags", "--refs", f"https://{HOST}/{r}.git"], text=True, stderr=subprocess.DEVNULL)
    vt = [l.split("/")[-1].strip().removesuffix("^{}") for l in out.splitlines() if "/" in l]
    return sorted(set(vt), key=lambda x: [int(n) for n in re.findall(r"\d+", x)], reverse=True)

def find_release_asset(repo, suffixes, keyword=""):
    r = repo.strip("/")
    for tag in get_sorted_tags(r):
        html = subprocess.check_output(["curl", "-fsSL", f"https://{HOST}/{r}/releases/expanded_assets/{tag}"], text=True)
        paths = sorted(set(re.findall(rf"/{re.escape(r)}/releases/download/[^\"']+", html)))
        for p in paths:
            low = p.lower()
            if any(low.endswith(s.lower()) for s in suffixes) and "arm" not in low and "aarch64" not in low:
                if not keyword or keyword.lower() in low:
                    sha = next((x for x in paths if x.lower().endswith("sha256sums.txt")), "")
                    return tag, p, sha
    return "", "", ""

def fetch_latest_asset(repo, suffixes, dest_dir, keyword=""):
    tag, chosen, sha_path = find_release_asset(repo, suffixes, keyword)
    if not chosen: raise RuntimeError(f"Asset {suffixes} not found in {repo}")
    print(f"[FETCH] Repo: {repo} | Tag: {tag} | Asset: {os.path.basename(chosen)}", file=sys.stderr, flush=True)
    dest = Path(dest_dir); dest.mkdir(parents=True, exist_ok=True)
    out_file = dest / os.path.basename(chosen)
    part = out_file.with_suffix(out_file.suffix + ".part")
    proc = subprocess.Popen(["curl", "-fL", "--progress-bar", f"https://{HOST}{chosen}", "-o", str(part)], stderr=subprocess.PIPE, text=True)
    buf = ""
    while True:
        ch = proc.stderr.read(1)
        if not ch: break
        if ch in ("\r", "\n"):
            m = re.search(r"(\d+(?:\.\d+)?)%", buf)
            if m: print(f"PROGRESS:{int(float(m.group(1)))}%", file=sys.stderr, flush=True)
            buf = ""
        else: buf += ch
    if proc.wait() != 0: raise RuntimeError("curl download failed")
    part.replace(out_file)
    if sha_path:
        sums = subprocess.check_output(["curl", "-fsSL", f"https://{HOST}{sha_path}"], text=True)
        exp = next((l.split()[0].lower() for l in sums.splitlines() if out_file.name in l), "")
        if not exp:
            out_file.unlink(missing_ok=True)
            raise RuntimeError(f"Asset {out_file.name} missing from SHA256SUMS.txt")
        if exp:
            print("STEP:VERIFY_DL", file=sys.stderr, flush=True)
            h = hashlib.sha256(); pos = 0
            with open(out_file, "rb") as hf:
                while (b := hf.read(4194304)):
                    h.update(b)
                    try: os.posix_fadvise(hf.fileno(), pos, len(b), os.POSIX_FADV_DONTNEED)
                    except Exception: pass
                    pos += len(b)
            got = h.hexdigest().lower()
            if got != exp: out_file.unlink(missing_ok=True); raise RuntimeError("SHA256 mismatch!")
            print("SHA256:OK", file=sys.stderr, flush=True)
    else:
        print("SHA256:NONE", file=sys.stderr, flush=True)
    low = out_file.name.lower()
    if low.endswith(".img.xz"):
        print("STEP:EXTRACT_DL", file=sys.stderr, flush=True)
        print(f"[EXTRACT] Decompressing XZ archive: {out_file.name}...", file=sys.stderr, flush=True)
        img_out = out_file.with_suffix(""); w_pos = 0; since_sync = 0
        with open(out_file, "rb") as raw_in, lzma.open(raw_in, "rb") as src, open(img_out, "wb") as dst:
            while (b := src.read(4194304)):
                dst.write(b); since_sync += len(b)
                if since_sync >= 16777216:
                    dst.flush(); os.fsync(dst.fileno())
                    try: os.posix_fadvise(dst.fileno(), w_pos, since_sync, os.POSIX_FADV_DONTNEED)
                    except Exception: pass
                    w_pos += since_sync; since_sync = 0
            dst.flush(); os.fsync(dst.fileno())
            try: os.posix_fadvise(dst.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            except Exception: pass
        out_file.unlink(missing_ok=True); return str(img_out)
    if low.endswith(".zip"):
        print("STEP:EXTRACT_DL", file=sys.stderr, flush=True)
        base_r = dest.resolve()
        with zipfile.ZipFile(out_file) as zf:
            for m in zf.namelist():
                if not (base_r / m).resolve().is_relative_to(base_r):
                    raise RuntimeError(f"Unsafe zip path: {m}")
            t = [n for n in zf.namelist() if n.lower().endswith((".img", ".appimage"))]
            if t: zf.extract(t[0], dest); out_file.unlink(missing_ok=True); return str(dest / t[0])
    return str(out_file)

def list_release_assets(repo, suffixes):
    r = repo.strip("/")
    for tag in get_sorted_tags(r):
        html = subprocess.check_output(["curl", "-fsSL", f"https://{HOST}/{r}/releases/expanded_assets/{tag}"], text=True)
        paths = sorted(set(re.findall(rf"/{re.escape(r)}/releases/download/[^\"']+", html)))
        valid = [os.path.basename(x) for x in paths if any(x.lower().endswith(s.lower()) for s in suffixes) and "arm" not in x.lower() and "aarch64" not in x.lower()]
        if valid:
            return {"tag": tag, "assets": valid}
    return {"tag": "", "assets": []}

if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "--list-assets":
        suf = sys.argv[3].split(",") if len(sys.argv) > 3 else [".img.xz", ".zip", ".img"]
        print(json.dumps(list_release_assets(sys.argv[2], suf))); sys.exit(0)
    if len(sys.argv) > 2 and sys.argv[1] == "--check-tag":
        suf = sys.argv[3].split(",") if len(sys.argv) > 3 else [".zip", ".img.xz", ".appimage", ".img"]
        print(find_release_asset(sys.argv[2], suf)[0]); sys.exit(0)
    kw = sys.argv[4] if len(sys.argv) > 4 else ""
    try:
        print(fetch_latest_asset(sys.argv[1], sys.argv[2].split(","), sys.argv[3], kw))
    except Exception as ex:
        print(f"FETCH_ERR:{ex}", file=sys.stderr, flush=True)
        sys.exit(1)
