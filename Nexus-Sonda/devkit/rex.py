#!/usr/bin/env python3
"""rex.py - REX (Radio-science EXfat trimmer): make small, ready-to-test PSBBN images from a drive or image
that already carries APA + an expanded exFAT with folders.

    source:  [APA + MBR][ exFAT of hundreds of GB with folders (and maybe files) ]
    output:  [APA + MBR][ exFAT trimmed to the last cluster actually in use ]

Integrators can use it to build an *integrated image*: an APA image whose own exFAT carries the folder layout
that Nexus Sonda / Iris will copy to the target drive (a folder in the exFAT index is the signal; files are not).

The source is opened READ-ONLY (O_RDONLY). The output is written to "<output>.part" with exclusive creation and
renamed when done; nothing is ever overwritten. No device is written to: the output must be a regular file and must
not live on the drive being read.

By default only the FOLDERS are kept: file entry sets are marked deleted (name and cluster zeroed) and their clusters
are freed, as an operating system would. Folder, bitmap and upcase clusters keep their number, so nothing has to be
relocated: trimming is truncating the heap and shrinking the FAT and the bitmap. With --keep-files the files are kept
too (with a size cap). The result is checked internally and, if available, with fsck.exfat.

Usage (Linux only):
    python3 devkit/rex.py                       interactive: choose a drive, confirm, done (needs a terminal)
    python3 devkit/rex.py SOURCE --image OUT.img
    python3 devkit/rex.py SOURCE --blob  OUT.bin     (exFAT only; usable as --tpl)
On real drives: nice -n 19 ionice -c3 python3 devkit/rex.py ...
"""
import argparse
import ntpath
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from ssr.mbr import read_mbr_partition3, restore_mbr_partition3  # noqa: E402

SECTOR = 512
EOC = 0xFFFFFFFF
MIB = 1024 * 1024
IS_WIN = os.name == "nt"
# Folders Windows creates on its own at the root of an exFAT volume; they are never part of an image
IGNORED_ROOT_DIRS = ("system volume information", "$recycle.bin")
_PHYS = re.compile(r"^\\\\\.\\PhysicalDrive\d+$", re.IGNORECASE)   # \\.\PhysicalDriveN


class _Src:
    """Positional reader (pread) of the source on any system: a regular file, a Linux device, or a Windows physical
    drive (read through the engine's raw reader: sector-aligned, read-only)."""

    def __init__(self, path: str):
        self.path, self.fd, self._dev, self._f = path, None, None, None
        if IS_WIN and _PHYS.match(path):
            from ssr import open_raw_device
            self._dev = open_raw_device(path, write=False)
            self.size = int(self._dev.size_bytes)
        elif hasattr(os, "pread"):
            self.fd = os.open(path, os.O_RDONLY)
            self.size = os.lseek(self.fd, 0, os.SEEK_END)
        else:
            self._f = open(path, "rb")
            self.size = self._f.seek(0, os.SEEK_END)

    def pread(self, n: int, off: int) -> bytes:
        if self._dev is not None:
            if n <= 0 or off >= self.size:
                return b""
            n = min(n, self.size - off)
            start = off // SECTOR * SECTOR
            lead = off - start
            length = min((lead + n + SECTOR - 1) // SECTOR * SECTOR, self.size - start)
            return bytes(self._dev.read_at(start, length)[lead:lead + n])
        if self.fd is not None:
            return os.pread(self.fd, n, off)
        self._f.seek(off)
        return self._f.read(n)

    def close(self) -> None:
        if self._dev is not None:
            self._dev.close()
        elif self.fd is not None:
            os.close(self.fd)
        elif self._f is not None:
            self._f.close()


def _pread(src, n: int, off: int) -> bytes:
    """src is a _Src or, for compatibility, a plain file descriptor."""
    return src.pread(n, off) if hasattr(src, "pread") else os.pread(src, n, off)


def _is_admin() -> bool:
    if not IS_WIN:
        return True
    try:
        import ctypes
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def _win_output_on_source_disk(out: str, src: str) -> bool:
    """Windows: True if the output file would live on a volume of the physical drive being read."""
    from ssr.platform_win import _get_drive_disk_numbers, parse_physical_drive_number
    drive = ntpath.splitdrive(ntpath.abspath(out))[0]
    if not drive or drive.startswith("\\\\"):
        return False
    return parse_physical_drive_number(src) in _get_drive_disk_numbers(drive[0])


def _cdiv(a: int, b: int) -> int:
    return -(-a // b)


class RexError(Exception):
    pass


def _boot_checksum(data: bytes) -> int:
    """Boot-region checksum (sectors 0-10); VolumeFlags and PercentInUse are skipped."""
    csum = 0
    for i, b in enumerate(data):
        if i in (106, 107, 112):
            continue
        csum = (((csum & 1) << 31) | (csum >> 1)) + b
        csum &= 0xFFFFFFFF
    return csum


class Vol:
    """Read-only reader of an exFAT volume inside a file or device."""

    def __init__(self, fd: int, base: int, total: int):
        self.fd, self.base, self.total = fd, base, total
        boot = self.rd(0, 12 * SECTOR)
        if len(boot) < 12 * SECTOR or boot[3:11] != b"EXFAT   ":
            raise RexError("not_exfat")
        self.boot = boot
        (self.vol_len,) = struct.unpack_from("<Q", boot, 72)
        self.fat_off, self.fat_len, self.heap_off, self.ccount, self.root = struct.unpack_from("<IIIII", boot, 80)
        self.sec_shift, self.spc_shift, self.nfats = boot[108], boot[109], boot[110]
        if self.sec_shift != 9:
            raise RexError(f"unsupported_sector_size:{1 << self.sec_shift}")
        if self.nfats != 1:
            raise RexError(f"unsupported_fat_count:{self.nfats}")
        self.spc = 1 << self.spc_shift
        self.clus = SECTOR * self.spc
        self.boot_ok = _boot_checksum(boot[: 11 * SECTOR]) == struct.unpack_from("<I", boot, 11 * SECTOR)[0] and all(
            struct.unpack_from("<I", boot, 11 * SECTOR + i * 4)[0] == struct.unpack_from("<I", boot, 11 * SECTOR)[0]
            for i in range(128)
        )

    def rd(self, off: int, n: int) -> bytes:
        out = bytearray()
        while len(out) < n:
            chunk = _pread(self.fd, n - len(out), self.base + off + len(out))
            if not chunk:
                break
            out += chunk
        return bytes(out)

    def cluster_off(self, c: int) -> int:
        return (self.heap_off + (c - 2) * self.spc) * SECTOR

    def read_run(self, c: int, n: int) -> bytes:
        data = self.rd(self.cluster_off(c), n * self.clus)
        if len(data) != n * self.clus:
            raise RexError(f"short_read_cluster_{c}")
        return data

    def fat(self, c: int) -> int:
        return struct.unpack("<I", self.rd(self.fat_off * SECTOR + c * 4, 4))[0]

    def chain(self, first: int, size: int | None, nofat: bool) -> list[int]:
        if first < 2 or first >= self.ccount + 2:
            return []
        if nofat:
            n = max(1, -(-size // self.clus)) if size else 1
            return list(range(first, first + n))
        out, c, seen = [], first, set()
        while 2 <= c < self.ccount + 2:
            if c in seen or len(out) > 4_000_000:
                raise RexError(f"chain_loop_at_{c}")
            seen.add(c)
            out.append(c)
            nxt = self.fat(c)
            if nxt >= 0xFFFFFFF8:
                break
            if nxt < 2:
                raise RexError(f"broken_chain_at_{c}")
            c = nxt
        return out


def parse_sets(buf: bytes | bytearray):
    """Walk a directory and return its entry sets (read-only)."""
    off, sets = 0, []
    while off + 32 <= len(buf):
        t = buf[off]
        if t == 0x00:
            break
        if t == 0x85:
            sc = buf[off + 1]
            end = off + (sc + 1) * 32
            if sc < 2 or end > len(buf) or buf[off + 32] != 0xC0:
                off += 32
                continue
            attr = struct.unpack_from("<H", buf, off + 4)[0]
            flags, nlen = buf[off + 33], buf[off + 35]
            (valid,) = struct.unpack_from("<Q", buf, off + 40)
            (first,) = struct.unpack_from("<I", buf, off + 52)
            (size,) = struct.unpack_from("<Q", buf, off + 56)
            raw = bytearray()
            for k in range(2, sc + 1):
                if buf[off + k * 32] == 0xC1:
                    raw += buf[off + k * 32 + 2 : off + k * 32 + 32]
            name = bytes(raw[: nlen * 2]).decode("utf-16le", "replace")
            sets.append({"kind": "file", "off": off, "len": (sc + 1) * 32, "name": name, "dir": bool(attr & 0x10),
                         "first": first, "size": size, "valid": valid, "nofat": bool(flags & 0x02)})
            off = end
            continue
        if t in (0x81, 0x82):
            (first,) = struct.unpack_from("<I", buf, off + 20)
            (size,) = struct.unpack_from("<Q", buf, off + 24)
            sets.append({"kind": "bitmap" if t == 0x81 else "upcase", "off": off, "first": first, "size": size})
        elif t == 0x83:
            nlen = min(buf[off + 1], 11)
            sets.append({"kind": "label", "off": off, "name": bytes(buf[off + 2 : off + 2 + nlen * 2]).decode("utf-16le", "replace")})
        off += 32
    return sets


def walk(vol: Vol):
    """Return (directories, files, root_info). Each directory carries its clusters and its buffer."""
    root_cl = vol.chain(vol.root, None, False)
    if not root_cl:
        raise RexError("invalid_root")
    dirs = {"": {"clusters": root_cl, "buf": bytearray(b"".join(vol.read_run(c, 1) for c in root_cl))}}
    files, info, queue = [], {"label": ""}, [""]
    while queue:
        path = queue.pop(0)
        for s in parse_sets(dirs[path]["buf"]):
            if s["kind"] in ("bitmap", "upcase", "label"):
                if path == "":
                    info[s["kind"]] = s
                continue
            full = f"{path}/{s['name']}" if path else s["name"]
            if s["dir"]:
                if path == "" and s["name"].lower() in IGNORED_ROOT_DIRS:
                    info.setdefault("ignored", []).append({"parent": "", "set": s})
                    continue
                if len(dirs) > 100_000:
                    raise RexError("too_many_folders")
                cl = vol.chain(s["first"], s["size"], s["nofat"])
                dirs[full] = {"clusters": cl, "buf": bytearray(b"".join(vol.read_run(c, 1) for c in cl)),
                              "parent": path, "set_off": s["off"]}
                queue.append(full)
            else:
                files.append({"path": full, "parent": path, "set": s})
    if "bitmap" not in info or "upcase" not in info:
        raise RexError("missing_bitmap_or_upcase")
    if info.get("label"):
        info["label"] = info["label"]["name"]
    return dirs, files, info


def _obj_chain(vol: Vol, first: int, size: int):
    nofat = vol.fat(first) == 0
    return vol.chain(first, size, nofat), nofat


def _src_bitmap_used(vol: Vol, bm: dict) -> set[int]:
    cl, _ = _obj_chain(vol, bm["first"], bm["size"])
    data = b"".join(vol.read_run(c, 1) for c in cl)[: bm["size"]]
    used = set()
    for i, b in enumerate(data):
        if b:
            for bit in range(8):
                if b >> bit & 1 and i * 8 + bit < vol.ccount:
                    used.add(i * 8 + bit + 2)
    return used


def plan(vol: Vol, dirs, files, info, keep_files: bool, spare: int, max_blob_mib: int):
    bm, up = info["bitmap"], info["upcase"]
    bm_old, bm_chained = _obj_chain(vol, bm["first"], bm["size"])
    up_cl, _ = _obj_chain(vol, up["first"], up["size"])
    others = set(up_cl)
    for d in dirs.values():
        others |= set(d["clusters"])
    kept_files = []
    if keep_files:
        for f in files:
            s = f["set"]
            if s["first"] >= 2 and s["size"]:
                cl = vol.chain(s["first"], s["size"], s["nofat"])
                others |= set(cl)
            kept_files.append(f)
    src_used = _src_bitmap_used(vol, bm)
    if bm_old != list(range(bm["first"], bm["first"] + len(bm_old))):
        raise RexError("bitmap_not_contiguous")
    top = max(others | {bm["first"]})
    for _ in range(16):
        count = min(max(top - 1 + spare, 1), vol.ccount)
        k = min(len(bm_old), max(1, _cdiv(_cdiv(count, 8), vol.clus)))
        fat_len = -(-((count + 2) * 4) // SECTOR)
        heap = vol.fat_off + fat_len
        if vol.heap_off % vol.spc == 0:
            heap = -(-heap // vol.spc) * vol.spc
        if heap + count * vol.spc < 2048:  # an exFAT volume is at least 1 MiB
            count = min(vol.ccount, -(-(2048 - heap) // vol.spc))
            k = min(len(bm_old), max(1, _cdiv(_cdiv(count, 8), vol.clus)))
        bm_len = _cdiv(count, 8)
        new_top = max(others | set(bm_old[:k]))
        if new_top == top:
            break
        top = new_top
    else:
        raise RexError("plan_does_not_converge")
    bm_new = bm_old[:k]
    reach = others | set(bm_new)
    if max(reach) - 1 > count:
        raise RexError("plan_inconsistent")
    total_sectors = heap + count * vol.spc
    blob_bytes = total_sectors * SECTOR
    if blob_bytes > max_blob_mib * MIB:
        raise RexError(f"output_too_large:{blob_bytes // MIB}MiB_limit_{max_blob_mib}MiB"
                           + ("" if keep_files else ":a_folder_is_near_the_end_of_the_volume"))
    return {"count": count, "bm_len": bm_len, "bm_new": bm_new, "bm_old": bm_old, "bm_chained": bm_chained,
            "fat_len": fat_len, "heap": heap, "sectors": total_sectors, "reach": reach, "up_cl": up_cl,
            "src_used": src_used, "kept_files": kept_files}


def _drop_file_sets(dirs, files):
    """Mark file entry sets as deleted (as an OS would) and zero their name and cluster."""
    for f in files:
        buf, s = dirs[f["parent"]]["buf"], f["set"]
        off = s["off"]
        for k in range(s["len"] // 32):
            e = off + k * 32
            buf[e] &= 0x7F
            if k == 1:
                buf[e + 8 : e + 32] = bytes(24)  # valid length, first cluster and length
            elif k >= 2:
                buf[e + 2 : e + 32] = bytes(30)


def build_blob(vol: Vol, dirs, files, info, pl, keep_files: bool, out_path: str) -> None:
    count, clus = pl["count"], vol.clus
    if not keep_files:
        _drop_file_sets(dirs, files)
    _drop_file_sets(dirs, info.get("ignored", []))      # Windows' own folders (System Volume Information, $RECYCLE.BIN)
    bm_len, k, bm_new = pl["bm_len"], len(pl["bm_new"]), pl["bm_new"]
    # root 0x81 entry: new bitmap length
    root_buf = dirs[""]["buf"]
    struct.pack_into("<Q", root_buf, info["bitmap"]["off"] + 24, bm_len)
    # new bitmap
    bitmap = bytearray(k * clus)
    for c in pl["reach"]:
        i = c - 2
        if i < count:
            bitmap[i // 8] |= 1 << (i % 8)
    # new FAT (copied from the source for the kept clusters)
    fat = bytearray(pl["fat_len"] * SECTOR)
    fat_src = vol.rd(vol.fat_off * SECTOR, (max(pl["reach"]) + 2) * 4)
    struct.pack_into("<II", fat, 0, *struct.unpack_from("<II", fat_src, 0))
    bm_set = set(bm_new)
    for c in pl["reach"]:
        if c in bm_set or c < 2:
            continue
        struct.pack_into("<I", fat, c * 4, struct.unpack_from("<I", fat_src, c * 4)[0])
    if pl["bm_chained"]:
        for i, c in enumerate(bm_new):
            struct.pack_into("<I", fat, c * 4, bm_new[i + 1] if i + 1 < len(bm_new) else EOC)
    # boot region
    boot = bytearray(vol.boot)
    struct.pack_into("<Q", boot, 72, pl["sectors"])
    struct.pack_into("<IIII", boot, 80, vol.fat_off, pl["fat_len"], pl["heap"], count)
    boot[112] = 0xFF
    csum = _boot_checksum(bytes(boot[: 11 * SECTOR]))
    for i in range(128):
        struct.pack_into("<I", boot, 11 * SECTOR + i * 4, csum)

    heap_bytes = pl["heap"] * SECTOR
    with open(out_path, "xb") as f:
        f.truncate(pl["sectors"] * SECTOR)
        f.seek(0), f.write(boot)
        f.seek(12 * SECTOR), f.write(boot)
        f.seek(vol.fat_off * SECTOR), f.write(fat)
        # directories (modified) and bitmap
        for d in dirs.values():
            for i, c in enumerate(d["clusters"]):
                f.seek(heap_bytes + (c - 2) * clus), f.write(bytes(d["buf"][i * clus : (i + 1) * clus]))
        f.seek(heap_bytes + (bm_new[0] - 2) * clus)
        # the bitmap occupies contiguous clusters from the first one (as tools read it)
        f.write(bitmap)
        # the rest: upcase and (with --keep-files) file data, in contiguous runs
        done = set(bm_new)
        for d in dirs.values():
            done |= set(d["clusters"])
        rest = sorted(c for c in pl["reach"] if c not in done)
        i = 0
        while i < len(rest):
            j = i
            while j + 1 < len(rest) and rest[j + 1] == rest[j] + 1 and (j + 1 - i) < 256:
                j += 1
            run = rest[j] - rest[i] + 1
            f.seek(heap_bytes + (rest[i] - 2) * clus), f.write(vol.read_run(rest[i], run))
            i = j + 1
        f.flush()
        os.fsync(f.fileno())


def verify_blob(blob_path: str, src_dirs: set[str], keep_files: bool, n_files: int, run_fsck: bool) -> dict:
    fd = _Src(blob_path)
    try:
        total = fd.size
        v = Vol(fd, 0, total)
        if not v.boot_ok:
            raise RexError("verification:invalid_boot_checksum")
        if v.vol_len * SECTOR != total:
            raise RexError("verification:volume_size_mismatch")
        d2, f2, info2 = walk(v)
        if set(d2) - {""} != src_dirs:
            raise RexError("verification:folders_do_not_match")
        if (len(f2) != n_files) if keep_files else (len(f2) != 0):
            raise RexError(f"verification:unexpected_files:{len(f2)}")
        used = _src_bitmap_used(v, info2["bitmap"])
        expect = set()
        for d in d2.values():
            expect |= set(d["clusters"])
        cl_up, _ = _obj_chain(v, info2["upcase"]["first"], info2["upcase"]["size"])
        cl_bm, _ = _obj_chain(v, info2["bitmap"]["first"], info2["bitmap"]["size"])
        expect |= set(cl_up) | set(cl_bm)
        for f in f2:
            s = f["set"]
            if s["first"] >= 2:
                expect |= set(v.chain(s["first"], s["size"], s["nofat"]))
        if used != expect:
            raise RexError(f"verification:bitmap_mismatch:{len(used)}_vs_{len(expect)}")
        res = {"fsck": "not_run", "label": info2["label"], "dirs": len(d2) - 1}
    finally:
        fd.close()
    if run_fsck and shutil.which("fsck.exfat"):
        p = subprocess.run(["fsck.exfat", "-n", blob_path], capture_output=True, text=True)
        res["fsck"] = "clean" if p.returncode == 0 else f"fsck_rc_{p.returncode}"
        if p.returncode != 0:
            raise RexError("fsck.exfat_rejects_the_output:" + (p.stdout + p.stderr).strip().splitlines()[-1][:160])
    return res


def _copy_range(src, dst, start: int, length: int, label: str) -> None:
    """Bounded copy: fsync and fadvise every 64 MiB so the desktop is not saturated."""
    done, step, since = 0, 8 * MIB, 0
    while done < length:
        chunk = _pread(src, min(step, length - done), start + done)
        if not chunk:
            raise RexError(f"source_shorter_than_expected:{label}")
        dst.write(chunk)
        done += len(chunk)
        since += len(chunk)
        if since >= 64 * MIB:
            dst.flush()
            os.fsync(dst.fileno())
            if hasattr(os, "posix_fadvise"):
                sfd = src if isinstance(src, int) else getattr(src, "fd", None)
                if sfd is not None:
                    os.posix_fadvise(sfd, 0, 0, os.POSIX_FADV_DONTNEED)
                os.posix_fadvise(dst.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            since = 0
        if done % (512 * MIB) < step:
            print(f"  {label}: {done // MIB} / {length // MIB} MiB", flush=True)


_DISK_SUFFIX = re.compile(r"p?\d+")


def _read_mounts(path: str = "/proc/mounts") -> list[tuple[str, str]]:
    """(device, mount point) pairs from /proc/mounts, with the octal escapes (\\040 ...) undone."""
    out = []
    try:
        with open(path) as m:
            for line in m:
                f = line.split()
                if len(f) >= 2:
                    out.append((f[0].replace("\\040", " "), f[1].replace("\\040", " ")))
    except OSError:
        pass
    return out


def _is_part_of(dev: str, disk: str) -> bool:
    """True if dev is the disk itself or one of its partitions (sda1, nvme0n1p2, mmcblk0p1...), never a sibling (sdab)."""
    return dev == disk or (dev.startswith(disk) and bool(_DISK_SUFFIX.fullmatch(dev[len(disk):])))


def _mounted_partitions(dev: str, mounts: list[tuple[str, str]] | None = None) -> list[tuple[str, str]]:
    disk = os.path.realpath(dev)
    mounts = _read_mounts() if mounts is None else mounts
    return [(d, mp) for d, mp in mounts if d.startswith("/dev/") and _is_part_of(os.path.realpath(d), disk)]


def _is_mounted(path: str) -> bool:
    return bool(_mounted_partitions(path))


def _whole_disk_devnum(devnum: int, sys_root: str = "/sys/dev/block") -> str | None:
    """"major:minor" of the whole disk that holds devnum (a partition resolves to its parent), or None."""
    p = os.path.realpath(os.path.join(sys_root, f"{os.major(devnum)}:{os.minor(devnum)}"))
    if os.path.exists(os.path.join(p, "partition")):
        p = os.path.dirname(p)
    try:
        with open(os.path.join(p, "dev")) as f:
            return f.read().strip() or None
    except OSError:
        return None


def _same_disk(devnum_a: int, devnum_b: int, sys_root: str = "/sys/dev/block") -> bool:
    a, b = _whole_disk_devnum(devnum_a, sys_root), _whole_disk_devnum(devnum_b, sys_root)
    return a is not None and a == b


def _give_to_invoking_user(path: str) -> None:
    """With "sudo rex.py ..." the output used to be born as root. If the command comes from sudo, the file goes to the
    user who ran it (SUDO_UID/SUDO_GID). Only the output file is touched; without sudo, or on failure, nothing happens."""
    try:
        if not hasattr(os, "geteuid") or os.geteuid() != 0:
            return
        uid, gid = os.environ.get("SUDO_UID", ""), os.environ.get("SUDO_GID", "")
        if uid.isdigit() and gid.isdigit() and int(uid) != 0:
            os.chown(path, int(uid), int(gid), follow_symlinks=False)
    except OSError:
        pass


def _yes(answer: str) -> bool:
    return answer.strip().lower() in ("y", "yes")


def wizard(input_fn=input, say=print, disks: list[dict] | None = None, mounts_fn=None,
           runner=subprocess.run, inspect=None, cwd: str | None = None, windows: bool | None = None) -> list[str] | None:
    """Interactive mode: pick a drive, validate it, offer to unmount it, choose the output. Returns the argv for run()
    or None if the user cancelled or the drive is not suitable. Nothing is read from the drive until the user confirms."""
    if disks is None:
        from ssr import list_physical_disks
        disks = list_physical_disks()
    if inspect is None:
        import iris
        inspect = lambda p: iris.inspect_target(p, full_chain=False)   # noqa: E731
    if not disks:
        say("No external drives were found (system drives are never listed). You can pass an image or a device path instead.")
        return None
    say("Drives that REX can read (it never writes to them):")
    for n, d in enumerate(disks, 1):
        say(f"  {n}) {d['path']}   {d['size_human']}   {d.get('model', '')}   {d.get('transport', '')}")
    pick = input_fn("Which drive do you want to trim? [number, empty to cancel]: ").strip()
    if not pick:
        return None
    if not pick.isdigit() or not 1 <= int(pick) <= len(disks):
        say("[ERROR] not a valid choice")
        return None
    dev = disks[int(pick) - 1]["path"]

    det = inspect(dev)
    if det.get("architecture") != "HYBRID_APA_EXFAT" or not det.get("part3_present"):
        say(f"[ERROR] {dev} does not hold an APA + exFAT hybrid system, so there is no folder layout to copy.")
        return None
    say(f"{dev}: hybrid APA + exFAT, profile {det.get('profile')}, label '{det.get('part3_label', '')}'")
    if not det.get("part3_has_folders"):
        say("[WARNING] its exFAT has no folders: the image would carry no layout for Iris to copy.")
        if not _yes(input_fn("Continue anyway? [y/N]: ")):
            return None

    windows = IS_WIN if windows is None else windows
    mounts_fn = mounts_fn or _read_mounts
    parts = [] if windows else _mounted_partitions(dev, mounts_fn())
    if windows:
        say("[NOTE] REX reads the raw drive and never writes to it; nothing is unmounted. Do not write to the drive while REX runs.")
    if parts:
        say("These partitions of the selected drive are mounted:")
        for d, mp in parts:
            say(f"  {d}  ->  {mp}")
        if not _yes(input_fn("To continue, the selected drive must be unmounted. Unmount it now? [y/N]: ")):
            say("Nothing was done.")
            return None
        for d, _mp in reversed(parts):
            r = runner(["umount", d], capture_output=True, text=True)
            if r.returncode != 0:
                say(f"[ERROR] could not unmount {d}: {(r.stderr or r.stdout or '').strip()}")
                return None
        if _mounted_partitions(dev, mounts_fn()):
            say("[ERROR] the drive is still mounted")
            return None

    label = re.sub(r"[^A-Za-z0-9_-]", "", det.get("part3_label", "")) or "image"
    default_out = os.path.join(cwd or os.getcwd(), f"rex_{label}.img")
    out = input_fn(f"Output image [{default_out}]: ").strip() or default_out
    say(f"REX will READ {dev} (it never writes to it) and create {out}")
    if not _yes(input_fn("Continue? [y/N]: ")):
        return None
    return [dev, "--image", out]


def run(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Trim the exFAT of an APA+exFAT image or drive, keeping its folders (the source is only read).")
    ap.add_argument("source", nargs="?", help="SOURCE image or device (read-only); omit it in a terminal for the interactive mode")
    ap.add_argument("--image", help="output file: APA + MBR + trimmed exFAT")
    ap.add_argument("--blob", help="output file: only the trimmed exFAT partition (usable as --tpl)")
    ap.add_argument("--keep-files", action="store_true", help="keep the files too (by default only the folders)")
    ap.add_argument("--spare-clusters", type=int, default=0, help="free clusters left as margin (default 0)")
    ap.add_argument("--max-blob-mib", type=int, default=512, help="cap on the size of the trimmed exFAT (default 512)")
    ap.add_argument("--no-fsck", action="store_true", help="do not run fsck.exfat on the result")
    ap.add_argument("--no-fix-checksum", action="store_true", help="do not recalculate the APA checksum of the output image")
    ap.add_argument("--allow-mounted", action="store_true", help="allow reading a mounted device")
    a = ap.parse_args(argv)

    if not a.source:
        if not sys.stdin.isatty():
            ap.error("SOURCE is required when not running in a terminal")
        if hasattr(os, "geteuid") and os.geteuid() != 0:
            os.execvp("sudo", ["sudo", sys.executable, os.path.abspath(__file__)] + sys.argv[1:])
        if IS_WIN and not _is_admin():
            raise RexError("administrator_required:open_the_terminal_as_administrator_to_list_drives")
        chosen = wizard()
        if not chosen:
            return 1
        a.source, a.image = chosen[0], chosen[2]
    if not a.image and not a.blob:
        ap.error("give --image and/or --blob")
    is_phys = IS_WIN and bool(_PHYS.match(a.source))
    if is_phys:
        if not _is_admin():
            raise RexError("administrator_required:open_the_terminal_as_administrator_to_read_a_physical_drive")
        st, is_blk = None, False
    else:
        st = os.stat(a.source)
        is_blk = stat.S_ISBLK(st.st_mode)
    for o in (a.image, a.blob):
        if o and os.path.realpath(o) == os.path.realpath(a.source):
            raise RexError("output_cannot_be_the_source")
        if o and (os.path.exists(o) or os.path.exists(o + ".part")):
            raise RexError(f"output_already_exists:{o}")
        if o and (os.path.realpath(o).startswith("/dev/") or o.startswith("\\\\.\\")):
            raise RexError("output_must_be_a_regular_file")
        if o and is_phys and _win_output_on_source_disk(o, a.source):
            raise RexError("output_is_on_the_drive_being_read:choose_another_drive_or_folder")
        if o and is_blk and _same_disk(os.stat(os.path.dirname(os.path.abspath(o))).st_dev, st.st_rdev):
            raise RexError("output_is_on_the_drive_being_read:choose_another_drive_or_folder")
    if is_blk and not a.allow_mounted and _is_mounted(a.source):
        raise RexError("source_is_mounted:unmount_it_or_use_--allow-mounted")
    fd = _Src(a.source)
    try:
        total = fd.size
        sec0 = _pread(fd, SECTOR, 0)
        try:
            p3_start, p3_size, p3_type = read_mbr_partition3(sec0)
        except ValueError as ex:
            raise RexError(f"not_an_apa_exfat_source:{ex}")
        if p3_start <= 0 or p3_size <= 0:
            raise RexError("no_partition_3")
        vol = Vol(fd, p3_start * SECTOR, total - p3_start * SECTOR)
        if not vol.boot_ok:
            print("[WARN] the boot checksum of the source is not valid; it is recalculated in the output")
        dirs, files, info = walk(vol)
        pl = plan(vol, dirs, files, info, a.keep_files, a.spare_clusters, a.max_blob_mib)
        n_dirs = len(dirs) - 1
        print(f"Source: partition 3 at sector {p3_start}, {p3_size * SECTOR / 2**30:.1f} GiB, cluster {vol.clus // 1024} KiB, "
              f"label '{info['label']}'")
        print(f"  folders: {n_dirs}  files: {len(files)}  clusters in use at the source: {len(pl['src_used'])}")
        print(f"  clusters kept: {len(pl['reach'])}; the exFAT shrinks to {pl['sectors'] * SECTOR / MIB:.1f} MiB "
              f"({pl['count']} clusters)")
        lost = len(pl["src_used"] - pl["reach"])
        print(f"  clusters no longer in use: {lost} (file data and surplus bitmap)")
        if info.get("ignored"):
            print("  ignored Windows folders: " + ", ".join(i["set"]["name"] for i in info["ignored"]))
        tmp_blob = None
        blob_final = a.blob
        if not blob_final:
            tmp_blob = tempfile.mkdtemp(prefix="rex_")
            blob_part = os.path.join(tmp_blob, "vol.bin")
        else:
            blob_part = a.blob + ".part"
        try:
            build_blob(vol, dirs, files, info, pl, a.keep_files, blob_part)
            res = verify_blob(blob_part, set(dirs) - {""}, a.keep_files, len(files), not a.no_fsck)
            print(f"  internal check: OK  |  fsck.exfat: {res['fsck']}")
            if a.image:
                img_part = a.image + ".part"
                need = p3_start * SECTOR + pl["sectors"] * SECTOR + 64 * MIB
                free = shutil.disk_usage(os.path.dirname(os.path.abspath(a.image))).free
                if free < need:
                    raise RexError(f"insufficient_space:{free // MIB}MiB_free_{need // MIB}MiB_needed")
                try:
                    print(f"Writing the image ({p3_start * SECTOR // MIB} MiB of APA + exFAT)...")
                    with open(img_part, "xb") as out:
                        _copy_range(fd, out, 0, p3_start * SECTOR, "APA")
                        with open(blob_part, "rb") as b:
                            shutil.copyfileobj(b, out, 8 * MIB)
                        out.flush()
                        os.fsync(out.fileno())
                    with open(img_part, "r+b") as out:
                        out.seek(0)
                        s0 = bytearray(out.read(SECTOR))
                        restore_mbr_partition3(s0, p3_start, pl["sectors"], p3_type)
                        out.seek(0)
                        out.write(s0)
                        out.flush()
                        os.fsync(out.fileno())
                    fix_note = _fix_apa(img_part, sec0, a.no_fix_checksum)
                    print(f"  APA checksum: {fix_note}")
                    os.rename(img_part, a.image)
                    _give_to_invoking_user(a.image)
                    print(f"[OK] image: {a.image} ({os.path.getsize(a.image) / MIB:.0f} MiB)")
                except BaseException:
                    if os.path.exists(img_part):
                        os.remove(img_part)
                    raise
            if blob_final:
                os.rename(blob_part, blob_final)
                _give_to_invoking_user(blob_final)
                print(f"[OK] trimmed exFAT: {blob_final} ({os.path.getsize(blob_final) / MIB:.1f} MiB)")
        finally:
            if os.path.exists(blob_part) and blob_final:
                os.remove(blob_part)
            if tmp_blob:
                shutil.rmtree(tmp_blob, ignore_errors=True)
    finally:
        fd.close()
    return 0


def _fix_apa(img: str, src_sec0: bytes, skip: bool) -> str:
    """The MBR lives in the APA sector 0: changing the size of partition 3 means redoing the APA checksum."""
    import iris  # lib/iris.py
    before = iris.baliza_analyze_sec0(src_sec0)
    if not before["has_apa"]:
        return "the source has no APA header; left untouched"
    if before["checksum_status"] != "valid":
        return "WARNING: the source checksum was not valid; it is not repaired"
    if skip:
        return "not recalculated (--no-fix-checksum)"
    res = iris.baliza_fix_checksum(img, before["profile"])
    after = iris.inspect_target(img, full_chain=False)
    return f"recalculated for profile {res['profile']} -> status {after['checksum_status']}, partition 3 {'with' if after['part3_has_data'] else 'without'} data"


if __name__ == "__main__":
    try:
        sys.exit(run())
    except RexError as e:
        print(f"[ERROR] {e}", file=sys.stderr)
        sys.exit(3)
