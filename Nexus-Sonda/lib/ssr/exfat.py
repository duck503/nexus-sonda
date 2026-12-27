#!/usr/bin/env python3
"""Pure-Python exFAT formatter (32K clusters) with folder tree creation for SSR."""
import datetime
import struct
import zlib

__all__ = ["format_exfat_partition", "parse_exfat_vbr_tree", "read_exfat_tree", "read_existing_part3_tree", "load_exfat_template"]


def _exfat_vbr_checksum(sectors_0_to_10: bytes) -> int:
    csum = 0
    for idx, b in enumerate(sectors_0_to_10):
        if idx in (106, 107, 112):
            continue
        csum = (((csum & 1) << 31) | (csum >> 1)) + b
        csum &= 0xFFFFFFFF
    return csum


def _exfat_name_hash(name: str) -> int:
    up = name.upper().encode("utf-16le")
    h = 0
    for b in up:
        h = (((h & 1) << 15) | (h >> 1)) + b
        h &= 0xFFFF   # la especificacion exFAT usa UInt16: se trunca en CADA paso, no solo al final
    return h


def _exfat_entry_checksum(entries: bytes) -> int:
    csum = 0
    for idx, b in enumerate(entries):
        if idx in (2, 3):
            continue
        csum = (((csum & 1) << 15) | (csum >> 1)) + b
        csum &= 0xFFFF   # UInt16 en cada paso: con 0xFFFFFFFF el acarreo se colaba en la rotacion (~7 % de los formateos)
    return csum


def _dos_timestamp() -> int:
    now = datetime.datetime.now()
    y = max(0, min(127, now.year - 1980))
    return (y << 25) | (now.month << 21) | (now.day << 16) | (now.hour << 11) | (now.minute << 5) | (now.second // 2)


def _build_upcase_table() -> bytes:
    out = bytearray()
    run = 0
    for cp in range(65536):
        up = chr(cp).upper()
        val = ord(up[0]) if len(up) == 1 else cp
        if val == cp:
            run += 1
        else:
            if run >= 2:
                out.extend(struct.pack("<HH", 0xFFFF, run))
            elif run == 1:
                out.extend(struct.pack("<H", cp - 1))
            run = 0
            out.extend(struct.pack("<H", val))
    if run >= 2:
        out.extend(struct.pack("<HH", 0xFFFF, run))
    elif run == 1:
        out.extend(struct.pack("<H", 65535))
    return bytes(out)


def _upcase_checksum(data: bytes) -> int:
    csum = 0
    for b in data:
        csum = (((csum & 1) << 31) | (csum >> 1)) + b
        csum &= 0xFFFFFFFF
    return csum


def _make_dir_record(name: str, first_cluster: int, data_len: int, is_dir: bool, ts: int) -> bytes:
    u16 = name.encode("utf-16le")
    nlen = len(name)
    name_entries = (nlen + 14) // 15
    sec_count = 1 + name_entries
    rec = bytearray((sec_count + 1) * 32)
    attr = 0x0010 if is_dir else 0x0020
    rec[0] = 0x85
    rec[1] = sec_count
    struct.pack_into("<H", rec, 4, attr)
    struct.pack_into("<III", rec, 8, ts, ts, ts)

    rec[32] = 0xC0
    rec[33] = 0x01 if is_dir else 0x03  # NoFatChain for single-cluster dir
    rec[35] = nlen
    struct.pack_into("<H", rec, 36, _exfat_name_hash(name))
    struct.pack_into("<Q", rec, 40, data_len)
    struct.pack_into("<I", rec, 52, first_cluster)
    struct.pack_into("<Q", rec, 56, data_len)

    for i in range(name_entries):
        off = (2 + i) * 32
        rec[off] = 0xC1
        chunk = u16[i * 30 : (i + 1) * 30]
        rec[off + 2 : off + 2 + len(chunk)] = chunk

    struct.pack_into("<H", rec, 2, _exfat_entry_checksum(bytes(rec)))
    return bytes(rec)



def _write_chunked(raw_dev, offset: int, data: bytes | bytearray, step: int = 8 * 1024 * 1024) -> None:
    mv = memoryview(data)
    total = len(mv)
    pos = 0
    while pos < total:
        end = min(pos + step, total)
        raw_dev.seek(offset + pos)
        raw_dev.write_aligned(mv[pos:end])
        pos = end

def format_exfat_partition(
    raw_dev,
    part_start_sector: int,
    part_sectors: int,
    label: str = "nexus",
    folders: list[str] | None = None,
    cluster_bytes: int = 32768,
    files: list[tuple[str, bytes]] | None = None,
) -> None:
    """Format Partition 3 as exFAT (32K clusters) and populate folder tree directly on raw device."""
    sec_shift = 9  # 512 bytes
    spc = max(1, cluster_bytes // 512)
    spc_shift = (spc - 1).bit_length()
    clus_bytes = 512 * spc

    fat_offset = 2048 if part_sectors > 16384 else 24
    est_clusters = max(16, (part_sectors - fat_offset) // spc)
    fat_sectors = ((est_clusters + 2) * 4 + 511) // 512
    heap_offset = ((fat_offset + fat_sectors + spc - 1) // spc) * spc
    cluster_count = (part_sectors - heap_offset) // spc
    fat_sectors = ((cluster_count + 2) * 4 + 511) // 512
    heap_offset = ((fat_offset + fat_sectors + spc - 1) // spc) * spc
    cluster_count = (part_sectors - heap_offset) // spc
    if cluster_count < 16:
        raise ValueError("partition_too_small_for_exfat")

    upcase_bytes = _build_upcase_table()
    upcase_csum = _upcase_checksum(upcase_bytes)
    upcase_clusters = (len(upcase_bytes) + clus_bytes - 1) // clus_bytes

    bitmap_bytes_len = (cluster_count + 7) // 8
    bitmap_clusters = (bitmap_bytes_len + clus_bytes - 1) // clus_bytes

    bitmap_start = 2
    upcase_start = bitmap_start + bitmap_clusters
    root_start = upcase_start + upcase_clusters

    # Build directory tree map: "" -> root children, "A" -> children of A, etc.
    tree: dict[str, list[str]] = {"": []}
    file_entries: list[tuple[str, str, bytes]] = []
    norm_folders = list(folders or [])
    for raw_fp, raw_data in (files or []):
        clean_fp = "/".join(p for p in raw_fp.replace("\\", "/").split("/") if p and p not in (".", ".."))
        if not clean_fp:
            continue
        parts_fp = clean_fp.split("/")
        if len(parts_fp) > 1:
            norm_folders.append("/".join(parts_fp[:-1]))
        file_entries.append(("/".join(parts_fp[:-1]), parts_fp[-1], bytes(raw_data)))

    for raw_f in norm_folders:
        clean = "/".join(p for p in raw_f.replace("\\", "/").split("/") if p and p not in (".", ".."))
        if not clean:
            continue
        parts = clean.split("/")
        for depth in range(1, len(parts) + 1):
            parent = "/".join(parts[: depth - 1])
            child = parts[depth - 1]
            full = "/".join(parts[:depth])
            tree.setdefault(parent, [])
            if child not in tree[parent]:
                tree[parent].append(child)
            tree.setdefault(full, [])

    dir_paths = [""] + [k for k in tree.keys() if k != ""]
    dir_cluster_map = {dp: root_start + idx for idx, dp in enumerate(dir_paths)}
    next_free_clus = root_start + len(dir_paths)
    allocated_files: list[tuple[str, str, int, bytes]] = []
    for f_parent, f_name, f_data in file_entries:
        n_clus = max(1, (len(f_data) + clus_bytes - 1) // clus_bytes) if f_data else 0
        f_start = next_free_clus if n_clus > 0 else 0
        next_free_clus += n_clus
        allocated_files.append((f_parent, f_name, f_start, f_data))
    total_used_clusters = next_free_clus - 2
    if total_used_clusters >= cluster_count:
        raise ValueError("too_many_folders_for_partition")

    # 1. Build VBR (sectors 0..11)
    vbr = bytearray(12 * 512)
    vbr[0:3] = b"\xEB\x76\x90"
    vbr[3:11] = b"EXFAT   "
    struct.pack_into("<QQ", vbr, 64, part_start_sector, part_sectors)
    struct.pack_into("<IIIII", vbr, 80, fat_offset, fat_sectors, heap_offset, cluster_count, root_start)
    vol_serial = zlib.crc32(f"{part_start_sector}:{part_sectors}:{label}".encode()) & 0xFFFFFFFF
    struct.pack_into("<IHHB", vbr, 100, vol_serial, 0x0100, 0x0000, sec_shift)
    vbr[109] = spc_shift
    vbr[110] = 1  # NumberOfFats
    vbr[111] = 0x80  # DriveSelect
    vbr[112] = 0xFF  # PercentInUse unknown
    vbr[510:512] = b"\x55\xAA"
    for s in range(1, 9):
        vbr[s * 512 + 510 : s * 512 + 512] = b"\x55\xAA"
    csum = _exfat_vbr_checksum(bytes(vbr[: 11 * 512]))
    for i in range(128):
        struct.pack_into("<I", vbr, 11 * 512 + i * 4, csum)

    base_off = part_start_sector * 512
    _write_chunked(raw_dev, base_off, vbr)
    _write_chunked(raw_dev, base_off + 12 * 512, vbr)  # Backup VBR at sectors 12..23

    # 2. Build FAT table
    fat_buf = bytearray(fat_sectors * 512)
    struct.pack_into("<II", fat_buf, 0, 0xFFFFFFF8, 0xFFFFFFFF)
    for start_c, cnt in ((bitmap_start, bitmap_clusters), (upcase_start, upcase_clusters)):
        for i in range(cnt):
            c = start_c + i
            nxt = (c + 1) if (i + 1 < cnt) else 0xFFFFFFFF
            struct.pack_into("<I", fat_buf, c * 4, nxt)
    for c in range(root_start, root_start + len(dir_paths)):
        struct.pack_into("<I", fat_buf, c * 4, 0xFFFFFFFF)
    for _, _, f_start, f_data in allocated_files:
        n_clus = max(1, (len(f_data) + clus_bytes - 1) // clus_bytes) if f_data else 0
        for i in range(n_clus):
            c = f_start + i
            nxt = (c + 1) if (i + 1 < n_clus) else 0xFFFFFFFF
            struct.pack_into("<I", fat_buf, c * 4, nxt)

    _write_chunked(raw_dev, base_off + fat_offset * 512, fat_buf)

    # 3. Build Allocation Bitmap
    bmp_buf = bytearray(bitmap_clusters * clus_bytes)
    for bit_idx in range(total_used_clusters):
        bmp_buf[bit_idx // 8] |= 1 << (bit_idx % 8)

    heap_off = base_off + heap_offset * 512
    _write_chunked(raw_dev, heap_off + (bitmap_start - 2) * clus_bytes, bmp_buf)

    # 4. Write Up-case Table
    up_padded = bytearray(upcase_clusters * clus_bytes)
    up_padded[: len(upcase_bytes)] = upcase_bytes
    _write_chunked(raw_dev, heap_off + (upcase_start - 2) * clus_bytes, up_padded)

    # 5. Write Root and Subdirectory Clusters
    ts = _dos_timestamp()
    for dp in dir_paths:
        cbuf = bytearray(clus_bytes)
        pos = 0
        if dp == "":
            # Volume label entry (0x83)
            lbl_clean = (label or "nexus")[:11]
            cbuf[0] = 0x83
            cbuf[1] = len(lbl_clean)
            u_lbl = lbl_clean.encode("utf-16le")
            cbuf[2 : 2 + len(u_lbl)] = u_lbl
            pos += 32

            # Bitmap entry (0x81)
            cbuf[pos] = 0x81
            struct.pack_into("<IQ", cbuf, pos + 20, bitmap_start, bitmap_bytes_len)
            pos += 32

            # Up-case table entry (0x82)
            cbuf[pos] = 0x82
            struct.pack_into("<I", cbuf, pos + 4, upcase_csum)
            struct.pack_into("<IQ", cbuf, pos + 20, upcase_start, len(upcase_bytes))
            pos += 32

        for child in tree.get(dp, []):
            child_full = f"{dp}/{child}" if dp else child
            child_clus = dir_cluster_map[child_full]
            rec = _make_dir_record(child, child_clus, clus_bytes, True, ts)
            if pos + len(rec) <= clus_bytes:
                cbuf[pos : pos + len(rec)] = rec
                pos += len(rec)

        for f_parent, f_name, f_start, f_data in allocated_files:
            if f_parent == dp:
                rec = _make_dir_record(f_name, f_start, len(f_data), False, ts)
                if pos + len(rec) <= clus_bytes:
                    cbuf[pos : pos + len(rec)] = rec
                    pos += len(rec)

        clus_idx = dir_cluster_map[dp]
        raw_dev.seek(heap_off + (clus_idx - 2) * clus_bytes)
        raw_dev.write_aligned(cbuf)

    # 6. Write initial file payloads
    for _, _, f_start, f_data in allocated_files:
        if f_start >= 2 and f_data:
            n_clus = (len(f_data) + clus_bytes - 1) // clus_bytes
            f_padded = bytearray(n_clus * clus_bytes)
            f_padded[: len(f_data)] = f_data
            _write_chunked(raw_dev, heap_off + (f_start - 2) * clus_bytes, f_padded)

import json
import os
from pathlib import Path
from .mbr import read_mbr_partition3

# --- Lectura del arbol de carpetas de un volumen exFAT existente --------------------------------------
# Lector con seek directo: lee el sector de arranque y despues solo los clusters de cada carpeta, siguiendo
# la cadena del FAT (o el rango contiguo si la carpeta usa NoFatChain). No depende del tamano del volumen
# (el montón de clusters puede empezar a decenas de MiB del inicio) ni de que cada carpeta quepa en un cluster.
# Acotado: nunca lee mas de TREE_MAX_READ_MIB ni recorre mas de TREE_MAX_DIRS carpetas.
TREE_MAX_DIRS = 4096
TREE_MAX_DEPTH = 16
TREE_MAX_DIR_CLUSTERS = 256
TREE_MAX_READ = 128 * 1024 * 1024
_BAD_NAME_CHARS = set('\\/:*?"<>|')


def _valid_folder_name(name: str) -> bool:
    return bool(name) and not name.startswith(".") and name != "System Volume Information" and not any(
        ord(ch) < 32 or ch in _BAD_NAME_CHARS for ch in name)


def read_exfat_tree(read_at, base: int = 0, info: dict | None = None, first_only: bool = False) -> tuple[str, list[str], int]:
    """Devuelve (etiqueta, carpetas, bytes_por_cluster) del volumen exFAT que empieza en el byte `base`.

    read_at(offset, size) -> bytes debe admitir desplazamientos y tamanos multiplo de 512. Una lectura corta
    (fin de imagen o de medio) se trata como fin de esa carpeta. Si se alcanza algun tope, info["truncated"] = True.
    first_only=True se detiene en la primera carpeta valida (deteccion rapida: "hay carpetas?")."""
    info = info if info is not None else {}
    info["truncated"] = False
    try:
        vbr = read_at(base, 512)
        if len(vbr) < 512 or vbr[3:11] != b"EXFAT   ":
            return "", [], 32768
        fat_off, _fat_len, clus_off, clus_cnt, root_clus = struct.unpack("<IIIII", vbr[80:100])
        sec_shift, spc_shift = vbr[108], vbr[109]
        if sec_shift < 9 or sec_shift > 12 or spc_shift > 25:
            return "", [], 32768
        sec_sz = 1 << sec_shift
        clus_sz = sec_sz << spc_shift
        fat_base, heap_base = base + fat_off * sec_sz, base + clus_off * sec_sz
        budget = [TREE_MAX_READ]

        def fat_next(c: int) -> int:
            sector = read_at(fat_base + (c * 4 // 512) * 512, 512)
            if len(sector) < 512:
                return 0
            return struct.unpack_from("<I", sector, (c * 4) % 512)[0]

        def chain(first: int, size: int | None, nofat: bool) -> list[int]:
            if first < 2 or first >= clus_cnt + 2:
                return []
            if nofat and size:
                n = min(-(-size // clus_sz), TREE_MAX_DIR_CLUSTERS)
                if n == -(-size // clus_sz) and first + n <= clus_cnt + 2:
                    return list(range(first, first + n))
                info["truncated"] = True
                return list(range(first, min(first + n, clus_cnt + 2)))
            out, c, seen = [], first, set()
            while 2 <= c < clus_cnt + 2 and c not in seen:
                if len(out) >= TREE_MAX_DIR_CLUSTERS:
                    info["truncated"] = True
                    break
                seen.add(c)
                out.append(c)
                nxt = fat_next(c)
                if nxt >= 0xFFFFFFF8 or nxt < 2:
                    break
                c = nxt
            return out

        def read_dir(clusters: list[int]) -> bytes:
            buf = bytearray()
            for c in clusters:
                if budget[0] < clus_sz:
                    info["truncated"] = True
                    break
                part = read_at(heap_base + (c - 2) * clus_sz, clus_sz)
                budget[0] -= clus_sz
                buf += part
                if len(part) < clus_sz:
                    break
            return bytes(buf)

        lbl, dirs = "", []
        queue, seen_first = [(chain(root_clus, None, False), "", 0)], {root_clus}
        while queue:
            clusters, prefix, depth = queue.pop(0)
            buf = read_dir(clusters)
            off = 0
            while off + 32 <= len(buf):
                et = buf[off]
                if et == 0x00:
                    break
                if et == 0x83 and buf[off + 1] > 0 and not prefix:
                    nlen = min(buf[off + 1], 11)
                    lbl = buf[off + 2 : off + 2 + nlen * 2].decode("utf-16le", "ignore")
                elif et == 0x85:
                    sec_cnt = buf[off + 1]
                    end = off + (sec_cnt + 1) * 32
                    if sec_cnt < 2 or end > len(buf) or buf[off + 32] != 0xC0:
                        off += 32
                        continue
                    attr = struct.unpack_from("<H", buf, off + 4)[0]
                    nofat = bool(buf[off + 33] & 0x02)
                    nlen = buf[off + 35]
                    (size,) = struct.unpack_from("<Q", buf, off + 56)
                    (fclus,) = struct.unpack_from("<I", buf, off + 52)
                    raw_name = bytearray()
                    for k in range(2, sec_cnt + 1):
                        if buf[off + k * 32] == 0xC1:
                            raw_name.extend(buf[off + k * 32 + 2 : off + k * 32 + 32])
                    name = bytes(raw_name[: nlen * 2]).decode("utf-16le", "ignore")
                    if (attr & 0x10) and _valid_folder_name(name):
                        rel = f"{prefix}/{name}" if prefix else name
                        if len(dirs) >= TREE_MAX_DIRS:
                            info["truncated"] = True
                        else:
                            dirs.append(rel)
                            if first_only:
                                return lbl, dirs, clus_sz
                            if fclus >= 2 and fclus not in seen_first and depth + 1 < TREE_MAX_DEPTH:
                                seen_first.add(fclus)
                                queue.append((chain(fclus, size, nofat), rel, depth + 1))
                            elif depth + 1 >= TREE_MAX_DEPTH:
                                info["truncated"] = True
                    off = end
                    continue
                off += 32
        return lbl, dirs, clus_sz
    except Exception:
        return "", [], 32768


def parse_exfat_vbr_tree(data: bytes) -> tuple[str, list[str], int]:
    """Compatibilidad: igual que read_exfat_tree, sobre un bloque en memoria que empieza en el sector de arranque."""
    return read_exfat_tree(lambda off, n: bytes(data[off : off + n]), 0)


def read_existing_part3_tree(raw_dev, info: dict | None = None) -> tuple[str, list[str]]:
    """Etiqueta y carpetas de la particion 3 (segun el MBR) de un dispositivo o imagen abiertos."""
    try:
        sec0 = raw_dev.read_at(0, 512)
        p3_start, p3_size, _ = read_mbr_partition3(sec0)
        if p3_start <= 0 or p3_size <= 0:
            return "", []
        lbl, dirs, _ = read_exfat_tree(raw_dev.read_at, p3_start * 512, info)
        return lbl, dirs
    except Exception:
        return "", []


def load_exfat_template(tpl_file: str) -> tuple[str, list[str], int]:
    if not tpl_file or not os.path.isfile(tpl_file):
        return "", [], 32768
    if tpl_file.lower().endswith(".bin"):
        with open(tpl_file, "rb") as f:
            def _rd(off: int, n: int) -> bytes:
                f.seek(off)
                return f.read(n)
            return read_exfat_tree(_rd, 0)
    d = json.loads(Path(tpl_file).read_text(encoding="utf-8"))
    dp = d.get("data_partition") or d.get("exfat") or {}
    return str(dp.get("label", "")), [str(x) for x in (dp.get("folders") or [])], int(dp.get("cluster_bytes") or 32768)
