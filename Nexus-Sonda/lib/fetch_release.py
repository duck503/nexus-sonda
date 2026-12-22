#!/usr/bin/env python3
import hashlib, json, lzma, os, re, sys, urllib.request, zipfile
from pathlib import Path

try:
    os.nice(15)
except Exception:
    pass

HOST = "github.com"
UA = {"User-Agent": "Nexus-Sonda/2.0"}

def _http_text(url: str, timeout: int = 15) -> str:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")

def get_sorted_tags(repo: str) -> list[str]:
    r = repo.strip("/")
    xml = _http_text(f"https://{HOST}/{r}/releases.atom")
    vt = re.findall(rf"/{re.escape(r)}/releases/tag/([^\"\x27<]+)", xml)
    return sorted(set(vt), key=lambda x: [int(n) for n in re.findall(r"\d+", x)], reverse=True)

def find_release_asset(repo: str, suffixes: list[str], keyword: str = ""):
    r = repo.strip("/")
    for tag in get_sorted_tags(r):
        html = _http_text(f"https://{HOST}/{r}/releases/expanded_assets/{tag}")
        paths = sorted(set(re.findall(rf"/{re.escape(r)}/releases/download/[^\"\x27]+", html)))
        for p in paths:
            low = p.lower()
            if any(low.endswith(s.lower()) for s in suffixes) and "arm" not in low and "aarch64" not in low:
                if not keyword or keyword.lower() in low:
                    sha = next((x for x in paths if x.lower().endswith("sha256sums.txt")), "")
                    return tag, p, sha
    return "", "", ""

def fetch_latest_asset(repo: str, suffixes: list[str], dest_dir: str, keyword: str = "") -> str:
    tag, chosen, sha_path = find_release_asset(repo, suffixes, keyword)
    if not chosen:
        raise RuntimeError(f"Asset {suffixes} not found in {repo}")
    print(f"[FETCH] Repo: {repo} | Tag: {tag} | Asset: {os.path.basename(chosen)}", file=sys.stderr, flush=True)
    dest = Path(dest_dir)
    dest.mkdir(parents=True, exist_ok=True)
    out_file = dest / os.path.basename(chosen)
    part = out_file.with_suffix(out_file.suffix + ".part")
    req = urllib.request.Request(f"https://{HOST}{chosen}", headers=UA)
    with urllib.request.urlopen(req, timeout=30) as resp, open(part, "wb") as fout:
        total = int(resp.headers.get("Content-Length") or 0)
        done = 0
        pend = 0
        last_pct = -1
        while True:
            chunk = resp.read(1024 * 1024)
            if not chunk:
                break
            fout.write(chunk)
            done += len(chunk)
            pend += len(chunk)
            if pend >= 64 * 1024 * 1024:   # acota las paginas sucias durante la descarga
                fout.flush()
                os.fsync(fout.fileno())
                try:
                    os.posix_fadvise(fout.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                except (AttributeError, OSError):
                    pass
                pend = 0
            if total > 0:
                pct = int(done * 100 / total)
                if pct != last_pct:
                    last_pct = pct
                    print(f"PROGRESS:{pct}%", file=sys.stderr, flush=True)
    part.replace(out_file)
    if sha_path:
        sums = _http_text(f"https://{HOST}{sha_path}")
        exp = next((l.split()[0].lower() for l in sums.splitlines() if out_file.name in l), "")
        if not exp:
            out_file.unlink(missing_ok=True)
            raise RuntimeError(f"Asset {out_file.name} missing from SHA256SUMS.txt")
        print("STEP:VERIFY_DL", file=sys.stderr, flush=True)
        h = hashlib.sha256()
        with open(out_file, "rb") as hf:
            while (b := hf.read(4194304)):
                h.update(b)
        if h.hexdigest().lower() != exp:
            out_file.unlink(missing_ok=True)
            raise RuntimeError("SHA256 mismatch!")
        print("SHA256:OK", file=sys.stderr, flush=True)
    else:
        print("SHA256:NONE", file=sys.stderr, flush=True)

    low = out_file.name.lower()
    if low.endswith(".img.xz"):
        print("STEP:EXTRACT_DL", file=sys.stderr, flush=True)
        img_out = out_file.with_suffix("")
        with open(out_file, "rb") as raw_in, lzma.open(raw_in, "rb") as src, open(img_out, "wb") as dst:
            while (b := src.read(4194304)):
                dst.write(b)
        out_file.unlink(missing_ok=True)
        return str(img_out)
    if low.endswith(".zip"):
        import shutil
        print("STEP:EXTRACT_DL", file=sys.stderr, flush=True)
        base_r = dest.resolve()
        with zipfile.ZipFile(out_file) as zf:
            for m in zf.namelist():
                if not (base_r / m).resolve().is_relative_to(base_r):
                    raise RuntimeError(f"Unsafe zip path: {m}")
            t = [n for n in zf.namelist() if not n.endswith("/") and n.lower().endswith((".img", ".appimage"))]
            if t:
                out_extracted = (dest / os.path.basename(t[0])).resolve()
                with zf.open(t[0], "r") as zsrc, open(out_extracted, "wb") as zdst:
                    shutil.copyfileobj(zsrc, zdst, length=4 * 1024 * 1024)
        # El zip ya esta cerrado aqui: en Windows no se puede borrar un fichero abierto.
        if t:
            try:
                out_file.unlink(missing_ok=True)
            except Exception:
                pass
            return str(out_extracted)
    return str(out_file)

def list_release_assets(repo: str, suffixes: list[str]) -> dict:
    r = repo.strip("/")
    for tag in get_sorted_tags(r):
        html = _http_text(f"https://{HOST}/{r}/releases/expanded_assets/{tag}")
        paths = sorted(set(re.findall(rf"/{re.escape(r)}/releases/download/[^\"\x27]+", html)))
        valid = [os.path.basename(x) for x in paths if any(x.lower().endswith(s.lower()) for s in suffixes) and "arm" not in x.lower() and "aarch64" not in x.lower()]
        if valid:
            return {"tag": tag, "assets": valid}
    return {"tag": "", "assets": []}

def main() -> None:
    if len(sys.argv) > 2 and sys.argv[1] == "--list-assets":
        suf = sys.argv[3].split(",") if len(sys.argv) > 3 else [".img.xz", ".zip", ".img"]
        print(json.dumps(list_release_assets(sys.argv[2], suf)))
        return
    if len(sys.argv) > 2 and sys.argv[1] == "--check-tag":
        suf = sys.argv[3].split(",") if len(sys.argv) > 3 else [".zip", ".img.xz", ".appimage", ".img"]
        print(find_release_asset(sys.argv[2], suf)[0])
        return
    kw = sys.argv[4] if len(sys.argv) > 4 else ""
    try:
        print(fetch_latest_asset(sys.argv[1], sys.argv[2].split(","), sys.argv[3], kw))
    except Exception as ex:
        print(f"FETCH_ERR:{ex}", file=sys.stderr, flush=True)
        sys.exit(1)

if __name__ == "__main__":
    main()
