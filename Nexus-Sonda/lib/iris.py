#!/usr/bin/env python3
# [EASTER EGG - iris.py] Voyager IRIS spectrometer guided by Berion's Light (APA-Jail) and guarded by Pink1 & Bucanero's APA Seal.
"""
Iris — Universal PSBBN Structural & APA Inspector for Nexus Sonda.
Incorporates # BLOQUE BALIZA (APA profile detection & checksum validation/repair).
"""
import argparse, hashlib, json, lzma, os, stat, struct, subprocess, sys, tarfile, zipfile
from pathlib import Path

__all__ = ["inspect_target", "baliza_analyze_sec0", "baliza_fix_checksum"]

# ==============================================================================
# BLOQUE BALIZA — Detección de perfil APA y validación/reparación de Checksum
# ==============================================================================
def baliza_analyze_sec0(sec0: bytes, profile_override: str = "") -> dict:
    if len(sec0) < 512:
        raise RuntimeError("truncated_sector0")
    stored = struct.unpack("<I", sec0[:4])[0]
    calc_nx = sum(struct.unpack("<127I", sec0[4:512])) & 0xFFFFFFFF
    calc_df = sum(struct.unpack("<109I", sec0[4:440])) & 0xFFFFFFFF
    has_apa = (sec0[4:8] == b"APA\x00")
    if has_apa and stored == calc_nx:
        prof, cstat, rng = "nexus", "valid", "4:512"
    elif has_apa and stored == calc_df:
        prof, cstat, rng = "definitive", "valid", "4:440"
    elif has_apa:
        prof = profile_override or "apa_broken"
        cstat = "invalid"
        rng = "4:440" if profile_override == "definitive" else "4:512"
    else:
        prof, cstat, rng = "unknown", "raw", "none"
    return {
        "has_apa": has_apa,
        "profile": prof,
        "checksum_status": cstat,
        "range": rng,
        "stored": f"{stored:#010x}",
        "calc_nexus": f"{calc_nx:#010x}",
        "calc_definitive": f"{calc_df:#010x}",
    }


class _WinRawStreamAdapter:
    r"""File-like sector-aligned adapter over ssr.open_raw_device for Windows \\.\PhysicalDriveN."""
    def __init__(self, path: str, write: bool = False):
        from ssr import open_raw_device
        # Se deja el comportamiento validado de la 0.5.0 (con 'diskpart clean'): el flasheo y la actualizacion llaman a
        # 'iris --fix-checksum' como subproceso, y quitarlo hizo fallar el flasheo en un VHD (29 Dic 2026, beta.1).
        self._dev = open_raw_device(path, write=write)
        self._pos = 0
        self.size = self._dev.size_bytes

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self._dev.close()

    def flush(self) -> None:
        self._dev.flush()

    def seek(self, offset: int, whence: int = 0) -> int:
        if whence == 0:
            self._pos = max(0, offset)
        elif whence == 1:
            self._pos = max(0, self._pos + offset)
        elif whence == 2:
            self._pos = max(0, self.size + offset)
        return self._pos

    def read(self, size: int = -1) -> bytes:
        if size == 0 or self._pos >= self.size:
            return b""
        if size < 0:
            size = self.size - self._pos
        size = min(size, self.size - self._pos)
        aligned_start = (self._pos // 512) * 512
        lead = self._pos - aligned_start
        aligned_len = ((lead + size + 511) // 512) * 512
        raw = self._dev.read_at(aligned_start, aligned_len)
        self._pos += size
        return raw[lead : lead + size]

    def write(self, data: bytes | bytearray) -> int:
        raw_b = bytes(data)
        if not raw_b:
            return 0
        aligned_start = (self._pos // 512) * 512
        lead = self._pos - aligned_start
        end_pos = self._pos + len(raw_b)
        aligned_end = ((end_pos + 511) // 512) * 512
        total_len = aligned_end - aligned_start
        if lead == 0 and len(raw_b) == total_len:
            buf = raw_b
        else:
            existing = bytearray(self._dev.read_at(aligned_start, total_len))
            existing[lead : lead + len(raw_b)] = raw_b
            buf = bytes(existing)
        self._dev.seek(aligned_start)
        self._dev.write_aligned(buf)
        self._dev.flush()
        self._pos = end_pos
        return len(raw_b)

def _open_iris_target(path: str, mode: str = "rb", buffering: int = -1):
    if os.name == "nt" and str(path).lower().startswith("\\\\.\\"):
        return _WinRawStreamAdapter(str(path), write=("+" in mode or "w" in mode))
    if buffering >= 0:
        return open(path, mode, buffering=buffering)
    return open(path, mode)

def baliza_fix_checksum(target: str, profile_override: str = "") -> dict:
    with _open_iris_target(target, "rb") as f:
        sec0 = bytearray(f.read(512))
    info = baliza_analyze_sec0(bytes(sec0), profile_override)
    if not info["has_apa"]:
        raise RuntimeError("not_an_apa_target")
    if profile_override and info["checksum_status"] == "valid" and info["profile"] in ("nexus", "definitive") and info["profile"] != profile_override:
        raise RuntimeError(f"profile_conflict:valid_{info['profile']}_cannot_overwrite_with_{profile_override}")
    prof = profile_override or info["profile"]
    if prof not in ("nexus", "definitive"):
        raise RuntimeError(f"unsupported_profile:{prof}")
    csum = (sum(struct.unpack("<109I", sec0[4:440])) if prof == "definitive" else sum(struct.unpack("<127I", sec0[4:512]))) & 0xFFFFFFFF
    sec0[:4] = struct.pack("<I", csum)
    with _open_iris_target(target, "r+b") as f:
        f.write(sec0)
        f.flush()
        if hasattr(f, "fileno"):      # el adaptador de Windows escribe con WRITE_THROUGH y no tiene descriptor
            os.fsync(f.fileno())
    return {"schema_version": 2, "status": "ok", "action": "fix-checksum", "profile": prof, "checksum": f"{csum:#010x}"}
# ==============================================================================

def _pick_single_img(names):
    files = [n for n in names if not n.endswith("/") and not n.startswith("__MACOSX/") and not os.path.basename(n).startswith("._")]
    imgs = [n for n in files if n.lower().endswith(".img")]
    if not imgs:
        raise RuntimeError("no_img_in_archive")
    if len(files) > 1:
        raise RuntimeError(f"multiple_files_in_archive:{len(files)}")
    return imgs[0]

def _read_sec0_stream(p: str):
    low = p.lower()
    if zipfile.is_zipfile(p):
        with zipfile.ZipFile(p) as z:
            img = _pick_single_img(z.namelist())
            return z.open(img).read(512), True
    if low.endswith((".img.xz", ".xz")):
        with lzma.open(p) as f:
            return f.read(512), True
    if low.endswith((".tar.gz", ".tgz")):
        with tarfile.open(p, "r:gz") as tf:
            mems = {x.name: x for x in tf.getmembers() if x.isfile()}
            img = _pick_single_img(list(mems.keys()))
            return tf.extractfile(mems[img]).read(512), True
    if low.endswith(".7z"):
        out_l = subprocess.check_output(["7z", "l", "-ba", p], text=True)
        cand = [l.split()[-1] for l in out_l.splitlines() if l.strip()]
        img = _pick_single_img(cand)
        proc = subprocess.Popen(["7z", "e", "-so", p, img], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        sec0 = proc.stdout.read(512)
        proc.stdout.close(); proc.terminate(); proc.wait()
        return sec0, True
    with _open_iris_target(p, "rb") as f:
        return f.read(512), False

def _scan_apa_chain(p: str, total_sectors: int):
    chain, seen, sec, last_end = [], set(), 0, 0
    try:
        with _open_iris_target(p, "rb", buffering=0) as f:
            while sec not in seen and sec < total_sectors and len(chain) < 256:
                seen.add(sec); f.seek(sec * 512); hdr = f.read(512)
                if len(hdr) < 512 or hdr[4:8] != b"APA\x00": break
                nxt, _ = struct.unpack("<II", hdr[8:16])
                pid = hdr[16:48].split(b"\x00")[0].decode("ascii", "ignore")
                chain.append({"sector": sec, "offset_mb": round(sec * 512 / (1024**2), 1), "id": pid, "next": nxt})
                if nxt == 0:
                    last_end = total_sectors if len(chain) == 1 else sec + (sec - chain[-2]["sector"])
                    break
                sec = nxt
    except Exception:
        pass
    return chain, last_end

def _p3_has_folders(f, base: int) -> bool:
    """Senal de "estructura del desarrollador": hay al menos una carpeta en el indice (la etiqueta, los ficheros
    y las carpetas ocultas o de sistema, como "System Volume Information", no cuentan)."""
    try:
        from ssr.exfat import read_exfat_tree

        def _rd(off: int, n: int) -> bytes:
            f.seek(off)
            return f.read(n)
        return bool(read_exfat_tree(_rd, base, {}, True)[1])
    except Exception:
        return False

def _scan_exfat_root(f, base: int, size_bytes: int) -> dict:
    """Lee la raiz de la exFAT que empieza en base dentro de f (fichero, dispositivo o memoria)."""
    res = {"part3_present": False, "part3_has_data": False, "part3_has_folders": False, "part3_label": ""}
    try:
        f.seek(base)
        vbr = f.read(512)
        if len(vbr) < 512 or vbr[3:11] != b"EXFAT   ":
            return res
        res["part3_present"] = True
        fat_off, _fat_len, clus_off, clus_cnt, root_clus = struct.unpack("<IIIII", vbr[80:100])
        sec_shift, spc_shift = vbr[108], vbr[109]
        if sec_shift < 9 or sec_shift > 12 or spc_shift > 25:
            return res
        sec_sz = 1 << sec_shift
        clus_sz = sec_sz << spc_shift
        heap_base = base + clus_off * sec_sz
        queue, seen = [root_clus], set()
        while queue and len(seen) < 64:
            clus = queue.pop(0)
            if clus < 2 or clus >= clus_cnt + 2 or clus in seen:
                continue
            seen.add(clus)
            pos = heap_base + (clus - 2) * clus_sz
            if pos + clus_sz > size_bytes:
                continue
            f.seek(pos)
            buf = f.read(clus_sz)
            for off in range(0, len(buf), 32):
                etype = buf[off]
                if etype == 0x00:
                    break
                if etype == 0x83 and buf[off + 1] > 0:
                    nlen = min(buf[off + 1], 11)
                    res["part3_label"] = buf[off + 2 : off + 2 + nlen * 2].decode("utf-16le", "ignore")
                elif etype == 0x85:
                    res["part3_has_data"] = True
                    res["part3_has_folders"] = _p3_has_folders(f, base)
                    return res
    except Exception:
        pass
    return res

def _inspect_exfat_part3(p: str, mbr_parts: list, size_bytes: int, compressed: bool) -> dict:
    res = {"part3_present": False, "part3_has_data": False, "part3_has_folders": False, "part3_label": ""}
    p3 = next((pt for pt in mbr_parts if pt["num"] == 3), None)
    if not p3 or p3["start"] <= 0:
        return res
    base = p3["start"] * 512
    if compressed:
        return res   # dentro de un comprimido solo se ve el sector 0; la GUI descomprime las hibridas y vuelve a mirar
    if size_bytes < base + 65536:
        return res
    try:
        with _open_iris_target(p, "rb") as f:
            return _scan_exfat_root(f, base, size_bytes)
    except Exception:
        return res

def inspect_target(p: str, profile_override: str = "", full_chain: bool = True) -> dict:
    if os.name == "nt" and str(p).lower().startswith("\\\\.\\"):
        with _open_iris_target(p, "rb") as f_blk:
            size_bytes = f_blk.size
    else:
        st_file = os.stat(p)
        if stat.S_ISBLK(st_file.st_mode):
            with _open_iris_target(p, "rb") as f_blk:
                size_bytes = f_blk.seek(0, os.SEEK_END)
        else:
            size_bytes = st_file.st_size
    total_sectors = size_bytes // 512
    sec0, compressed = _read_sec0_stream(p)
    bal = baliza_analyze_sec0(sec0, profile_override)

    mbr_parts = []
    for i in range(4):
        ent = sec0[446 + i * 16 : 446 + (i + 1) * 16]
        ptype, start, sectors = ent[4], struct.unpack("<I", ent[8:12])[0], struct.unpack("<I", ent[12:16])[0]
        if ptype or sectors:
            mbr_parts.append({"num": i + 1, "type": f"{ptype:#04x}", "start": start, "sectors": sectors})

    apa_chain, apa_end = _scan_apa_chain(p, total_sectors) if (bal["has_apa"] and full_chain and not compressed) else ([], 0)
    if bal["has_apa"] and mbr_parts:
        arch, flash_mode = "HYBRID_APA_EXFAT", "hybrid_exfat"
    elif bal["has_apa"] and not mbr_parts:
        arch, flash_mode = "PURE_APA_NATIVE", "pure_apa"
    else:
        arch, flash_mode = "UNKNOWN_OR_NON_APA", "manual_review"

    p3_info = _inspect_exfat_part3(p, mbr_parts, size_bytes, compressed)
    return {
        "schema_version": 2, "status": "ok", "target": p, "size_bytes": size_bytes, "size_gib": round(size_bytes / (1024**3), 2),
        "total_sectors": total_sectors, "compressed": compressed,
        "profile": bal["profile"], "checksum_status": bal["checksum_status"], "range": bal["range"],
        "stored": bal["stored"], "calc_nexus": bal["calc_nexus"], "calc_definitive": bal["calc_definitive"],
        "architecture": arch, "recommended_flash_mode": flash_mode,
        "mbr_partitions_count": len(mbr_parts), "mbr_partitions": mbr_parts,
        "apa_partitions_count": len(apa_chain), "apa_end_sector_est": apa_end, "apa_chain": apa_chain,
        "part3_present": p3_info["part3_present"], "part3_has_data": p3_info["part3_has_data"], "part3_has_folders": p3_info["part3_has_folders"], "part3_label": p3_info["part3_label"],
    }

def main():
    ap = argparse.ArgumentParser(description="Iris — Universal PSBBN Inspector (with Baliza APA Engine)")
    ap.add_argument("target", help="Image file (.img, .xz, .zip, .7z, .tar.gz) or block device (/dev/sdX)")
    ap.add_argument("--detect", action="store_true", help="Fast Sector 0 + MBR + APA profile detection")
    ap.add_argument("--inspect", action="store_true", help="Full structural inspection including APA partition chain")
    ap.add_argument("--fix-checksum", action="store_true", help="Repair Sector 0 APA checksum in-place")
    ap.add_argument("--profile", default="", help="Expected or override profile (nexus, definitive)")
    ap.add_argument("--human", dest="out", action="store_const", const="human")
    ap.add_argument("--json", dest="out", action="store_const", const="json", default="human")
    ap.add_argument("--plain", "-q", "--quiet", dest="out", action="store_const", const="plain")
    args = ap.parse_args()

    t = args.target
    is_win_raw = (os.name == "nt" and t.lower().startswith("\\\\.\\"))
    if not is_win_raw and not os.path.exists(t) and os.path.exists(f"/dev/{t}"):
        t = f"/dev/{t}"
    if not is_win_raw and not os.path.exists(t):
        msg = json.dumps({"schema_version": 2, "status": "error", "code": 1, "message": "not_found"}) if args.out == "json" else f"[ERROR] Target not found: {t}"
        print(msg, file=sys.stdout if args.out == "json" else sys.stderr)
        sys.exit(1)

    if not is_win_raw and stat.S_ISBLK(os.stat(t).st_mode) and hasattr(os, "geteuid") and os.geteuid() != 0:
        if sys.stdin.isatty():
            os.execvp("sudo", ["sudo", sys.executable, os.path.abspath(__file__)] + sys.argv[1:])
        msg = json.dumps({"schema_version": 2, "status": "error", "code": 6, "error_code": "root_required", "message": "Administrator privileges (sudo) are required to inspect a block device."}) if args.out == "json" else "[ERROR 6] Administrator privileges (sudo) are required to inspect a block device."
        print(msg, file=sys.stdout if args.out == "json" else sys.stderr)
        sys.exit(6)

    try:
        if args.fix_checksum:
            res = baliza_fix_checksum(t, args.profile)
            if args.out == "json":
                print(json.dumps(res))
            elif args.out == "plain":
                print(f"STATUS=ok\nPROFILE={res['profile']}\nCHECKSUM={res['checksum']}")
            else:
                print(f"[OK] Checksum ({res['profile']}) -> {res['checksum']}")
            sys.exit(0)

        full = args.inspect or not args.detect
        res = inspect_target(t, args.profile, full_chain=full)
        if not full:
            res.pop("apa_chain", None)

        if args.out == "json":
            print(json.dumps(res))
        elif args.out == "plain":
            print(f"PROFILE={res['profile']}\nCHECKSUM_STATUS={res['checksum_status']}\nRANGE={res['range']}\nSTORED={res['stored']}\nARCHITECTURE={res['architecture']}\nFLASH_MODE={res['recommended_flash_mode']}\nMBR_PARTS={res['mbr_partitions_count']}\nAPA_PARTS={res['apa_partitions_count']}")
        else:
            print(f"Target: {t} ({res['size_gib']} GiB) | Architecture: {res['architecture']} [{res['recommended_flash_mode']}]")
            print(f"APA Profile: {res['profile']} ({res['checksum_status']}, {res['range']}) | Stored: {res['stored']} | APA Parts: {res['apa_partitions_count']}")
            for pt in res["mbr_partitions"]:
                print(f"  MBR Part {pt['num']}: type={pt['type']} start={pt['start']} sectors={pt['sectors']}")
            if full and res.get("apa_chain"):
                print(f"  APA Chain ({len(res['apa_chain'])}): {res['apa_chain'][0]['id']} -> ... -> {res['apa_chain'][-1]['id']} (end_est={res['apa_end_sector_est']})")
    except Exception as e:
        raw = str(e)
        human_map = {
            "truncated_sector0": "Sector 0 is incomplete (fewer than 512 bytes). The image or drive may be corrupted.",
            "not_an_apa_target": "No valid PlayStation 2 APA header was found on this image or drive.",
            "no_img_in_archive": "No .img file was found inside the compressed archive.",
        }
        if raw.startswith("multiple_files_in_archive:"):
            human = f"Archive contains multiple files ({raw.split(':', 1)[1]}). Only single-.img archives are allowed; extract the .img first or use a JSON profile."
        elif raw.startswith("profile_conflict:"):
            human = f"Profile conflict ({raw.split(':', 1)[1].replace('_', ' ')}). Refusing to overwrite a valid checksum."
        elif raw.startswith("unsupported_profile:"):
            human = f"Cannot repair checksum for profile '{raw.split(':', 1)[1]}'. Specify --profile nexus or definitive."
        else:
            human = human_map.get(raw, raw)
        msg = json.dumps({"schema_version": 2, "status": "error", "code": 3, "error_code": raw, "message": human}) if args.out == "json" else f"[ERROR 3] {human}"
        print(msg, file=sys.stdout if args.out == "json" else sys.stderr)
        sys.exit(3)

if __name__ == "__main__":
    main()
