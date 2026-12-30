#!/usr/bin/env python3
# [EASTER EGG - lorri.py] lorri counts the APA chain, spots a partition smaller than 128 MiB and pulls the fire alarm: "Somebody shrank it!"
"""LORRI - looks at a disk from a distance and, only when needed and with permission, repairs a lost header.

Like the LORRI camera on New Horizons, it only looks by default. Scope:

  * Hybrid disks (APA + exFAT) with the Nexus layout only.
  * Only the case "the first 4096 bytes are EXACTLY zero" (a disk that vanishes in the middle of an update on Windows
    leaves its header zeroed). Any other state: nothing is touched.

How it works:
  1. Guard: never opens a system disk, a partition or a read-only disk. It runs BEFORE anything is read.
  2. Look: Iris says whether sector 0 is healthy. If it is, lorri does nothing.
  3. If it is zero: the exFAT must be where the Nexus layout puts it, validate (signature and boot checksum) and have
     exactly "total sectors - start" sectors. If anything does not fit: "I cannot repair it safely".
  4. Repair: sector 0 is built in memory from a reference image that is only ever READ, with partition 3 measured on the
     disk and the checksum recomputed. Before writing: a dated copy of the 4096 bytes and the device name typed again.
     Only sector 0 changes (on Windows the device layer writes the whole 4096-byte head; sectors 1-7 are zero anyway).
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import iris
from ssr import IS_WINDOWS, is_os_protected_disk, open_raw_device
from ssr.exfat import _exfat_vbr_checksum
from ssr.mbr import MAX_MBR_SECTORS, expand_mbr_partition3

HEAD_BYTES = 4096
SECTOR = 512
# Measured on test.img, two VHDs and a real microSD: identical on every Nexus disk.
LAYOUT = {1: (2048, 16775168), 2: (16777216, 65536)}
P3_START = 16842752
MIN_P3_SECTORS = 40960          # same minimum as expand_mbr_partition3
EXFAT_BOOT_SECTORS = 12         # 0-10 content, 11 checksum

EXIT_OK, EXIT_REFUSED, EXIT_GUARD = 0, 3, 6

# APA chain. Measured on 8 disks: __mbr takes 0x40000 sectors (128 MiB) and its "next" is always 0x40000;
# its "prev" is the START OF THE LAST partition of the chain and changes when a game is installed (0xe00000 -> 0x1100000).
APA_HEADER_BYTES = 1024
MBR_NEXT = 0x40000


class LorriError(Exception):
    """A refusal with a stable code (no jargon) and the exit code that goes with it."""

    def __init__(self, code: str, exit_code: int = EXIT_REFUSED):
        super().__init__(code)
        self.code = code
        self.exit_code = exit_code


# ---------------------------------------------------------------- cadena APA
def _apa_words_sum(hdr: bytes) -> int:
    return sum(struct.unpack("<255I", hdr[4:APA_HEADER_BYTES])) & 0xFFFFFFFF


def walk_chain(read_at, total_sectors: int, first: int = 0, expected_prev: int = None, max_parts: int = 4096):
    """Walks the APA chain from sector `first`. Read-only. Returns (partitions, problems).

    A problem is hard (the chain cannot be trusted) or a warning (starts with 'warn:'). Checked: signature, checksum of
    each header (words 1-255 of 1024 bytes), that 'start' is its own sector, that 'prev' links to the previous one,
    no loops or backward jumps, and that it ends with next = 0 inside the disk."""
    parts, problems, seen = [], [], set()
    sec, prev_start = first, expected_prev
    while True:
        if sec in seen:
            problems.append(f"loop@{sec}")
            break
        if len(parts) >= max_parts:
            problems.append("too_many_partitions")
            break
        seen.add(sec)
        try:
            hdr = read_at(sec * SECTOR, APA_HEADER_BYTES)
        except Exception:
            problems.append(f"unreadable@{sec}")
            break
        if len(hdr) < APA_HEADER_BYTES or hdr[4:8] != b"APA\x00":
            problems.append(f"bad_magic@{sec}")
            break
        stored = struct.unpack_from("<I", hdr, 0)[0]
        nxt, prv = struct.unpack_from("<II", hdr, 8)
        start, length = struct.unpack_from("<II", hdr, 64)
        typ, flags, nsub = struct.unpack_from("<HHI", hdr, 72)
        main, number = struct.unpack_from("<II", hdr, 88)
        part = {"sector": sec, "next": nxt, "prev": prv, "id": hdr[16:48].split(b"\0")[0].decode("ascii", "ignore"),
                "start": start, "length": length, "type": typ, "flags": flags, "nsub": nsub, "main": main,
                "number": number, "checksum_ok": stored == _apa_words_sum(hdr),
                "subs": [struct.unpack_from("<II", hdr, 512 + 8 * k) for k in range(min(nsub, 64))]}
        parts.append(part)
        if not part["checksum_ok"]:
            problems.append(f"bad_checksum@{sec}")
        if start != sec:
            problems.append(f"start_field_differs@{sec}:{start}")
        if prev_start is not None and prv != prev_start:
            problems.append(f"prev_mismatch@{sec}:{prv}!={prev_start}")
        if length == 0 or sec + length > total_sectors:
            problems.append(f"warn:length_outside_disk@{sec}:{length}")
        if nxt == 0:
            break
        if nxt <= sec:
            problems.append(f"next_goes_back@{sec}:{nxt}")
            break
        if nxt != sec + length:
            problems.append(f"warn:gap_after@{sec}")
        prev_start, sec = sec, nxt
    else:
        pass
    return parts, problems


def strict_rules(parts, total_sectors: int):
    """Strict rules that other PS2 tools apply when validating an APA table. Informational only: lorri does not depend on them
    to repair header 0, but apa_chain.py shows them to tell WHICH rule a disk breaks. Own implementation; see
    share/licenses/THIRD_PARTY_NOTICES.md (section 4)."""
    total = (total_sectors * SECTOR // 1048576) * 2048           # the disk is counted in whole MiB
    out = []
    for a in parts:
        at = a["sector"]
        if not a["checksum_ok"]:
            out.append(f"bad_checksum@{at}")
        if not (a["start"] < total and a["start"] + a["length"] <= total):
            out.append(f"data_behind_end_of_disk@{at}")
        if a["length"] == 0 or a["length"] % (128 * 1048576 // SECTOR) != 0:
            out.append(f"size_not_multiple_of_128MiB@{at}:{a['length']}")
        elif a["start"] % a["length"] != 0:
            out.append(f"start_not_multiple_of_its_size@{at}")
        if a["main"] == 0 and a["flags"] == 0 and a["start"] != 0:
            count = 0
            for b in parts:
                if b["main"] == a["start"]:
                    if b["flags"] != 1:
                        out.append(f"sub_without_sub_flag@{b['sector']}")
                    hit = [x for x in a["subs"] if x[0] == b["start"]]
                    if not hit:
                        out.append(f"sub_not_listed_in_main@{b['sector']}")
                    elif hit[0][1] != b["length"]:
                        out.append(f"sub_length_differs_from_main_list@{b['sector']}")
                    count += 1
            if count != a["nsub"]:
                out.append(f"wrong_number_of_sub_partitions@{at}:{count}!={a['nsub']}")
    for i, a in enumerate(parts):
        prev = parts[i - 1] if i > 0 else parts[-1]
        nxt = parts[i + 1] if i + 1 < len(parts) else parts[0]
        if a["prev"] != prev["start"] or a["next"] != nxt["start"]:
            out.append(f"bad_links@{a['sector']}")
    return out


def hard_problems(problems):
    return [p for p in problems if not p.startswith("warn:")]


# ---------------------------------------------------------------- 1. guard
def _is_physical_win_path(path: str) -> bool:
    return IS_WINDOWS and path.lower().startswith("\\\\.\\physicaldrive")


def guard_target(path: str, *, allow_file: bool = False, protected=None, safe_bus=None) -> str:
    """Returns the real path if it is safe to open. Raises LorriError (exit 6) if not. Reads nothing from the disk."""
    protected = protected or is_os_protected_disk
    if IS_WINDOWS:
        if not _is_physical_win_path(path):
            if allow_file and os.path.isfile(path):
                return path
            raise LorriError(f"not_a_whole_disk:{path}", EXIT_GUARD)
        prot, reason = protected(path)
        if prot:
            raise LorriError(reason or f"os_protected:{path}", EXIT_GUARD)
        if safe_bus is None:
            from ssr.platform_win import is_safe_win32_bus as safe_bus
        ok, why = safe_bus(path)
        if not ok:
            raise LorriError(why or f"unsafe_bus:{path}", EXIT_GUARD)
        return path
    if not os.path.exists(path):
        raise LorriError(f"device_not_found:{path}", EXIT_REFUSED)
    real = os.path.realpath(path)
    if os.path.isfile(real):
        if allow_file:
            return real
        raise LorriError(f"not_a_whole_disk:{real}:file", EXIT_GUARD)
    try:
        out = subprocess.check_output(["lsblk", "-dn", "-o", "TYPE,RO", real], text=True).split()
        dtype, dro = (out + ["", "0"])[:2]
    except Exception:
        raise LorriError(f"probe_failed:{real}", EXIT_GUARD)
    if dtype not in ("disk", "loop"):
        raise LorriError(f"not_a_whole_disk:{real}:{dtype or 'unknown'}", EXIT_GUARD)
    if dro != "0":
        raise LorriError(f"device_read_only:{real}", EXIT_GUARD)
    prot, reason = protected(real)
    if prot:
        raise LorriError(reason or f"os_protected:{real}", EXIT_GUARD)
    return real


# ---------------------------------------------------------------- 2. look
class _FileReader:
    """Read-only view of an image FILE with the two members lorri needs from a raw device (read_at, size_bytes).
    open_raw_device() on Windows only understands \\\\.\\PhysicalDriveN, so image files are read with this instead."""

    def __init__(self, path: str):
        self._f = open(path, "rb")
        self.size_bytes = os.path.getsize(path)

    def read_at(self, offset: int, size: int) -> bytes:
        self._f.seek(offset)
        return self._f.read(size)

    def close(self) -> None:
        self._f.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


def open_reader(path: str):
    """Read-only access to a whole disk (raw device) or to an image file, on Linux and Windows."""
    if os.path.isfile(path) and not _is_physical_win_path(path):
        return _FileReader(path)
    return open_raw_device(path, write=False)


def check_exfat(read_at, start_sector: int) -> dict:
    """Validates the exFAT that starts at start_sector (signature, sector size and boot checksum)."""
    base = start_sector * SECTOR
    try:
        raw = read_at(base, EXFAT_BOOT_SECTORS * SECTOR)
    except Exception:
        return {"ok": False, "why": "unreadable", "length": 0}
    if len(raw) < EXFAT_BOOT_SECTORS * SECTOR or raw[3:11] != b"EXFAT   ":
        return {"ok": False, "why": "no_exfat_signature", "length": 0}
    if raw[108] != 9:
        return {"ok": False, "why": "unexpected_sector_size", "length": 0}
    want = _exfat_vbr_checksum(raw[: 11 * SECTOR])
    words = struct.unpack("<128I", raw[11 * SECTOR : 12 * SECTOR])
    if any(w != want for w in words):
        return {"ok": False, "why": "boot_checksum_mismatch", "length": 0}
    length = struct.unpack_from("<Q", raw, 72)[0]
    return {"ok": True, "why": "", "length": length, "boot_sha256": hashlib.sha256(raw).hexdigest()}


def _mbr_entries(sec0: bytes) -> dict:
    out = {}
    for i in range(4):
        ptype, start, size = sec0[446 + i * 16 + 4], *struct.unpack_from("<II", sec0, 446 + i * 16 + 8)
        out[i + 1] = (ptype, start, size)
    return out


def diagnose(read_at, total_sectors: int) -> dict:
    """Read-only. state: ok | zero_head_repairable | not_for_lorri | unrepairable."""
    head = read_at(0, HEAD_BYTES)
    rep = {"total_sectors": total_sectors, "head_all_zero": len(head) == HEAD_BYTES and not any(head), "edition": "not_found"}
    if len(head) < HEAD_BYTES:
        return {**rep, "state": "unrepairable", "reason": "head_unreadable"}
    info = iris.baliza_analyze_sec0(head[:SECTOR])
    ex = check_exfat(read_at, P3_START)
    # "profile" of Iris only says which checksum formula fits (Definitive and Renavi also fit "nexus"): it is not the edition.
    rep.update(checksum_formula=info["profile"], checksum_status=info["checksum_status"], exfat=ex)

    if info["has_apa"]:
        ent = _mbr_entries(head[:SECTOR])
        layout_ok = all(ent[n][1:] == LAYOUT[n] for n in (1, 2)) and ent[3][1] == P3_START
        rep["layout_is_nexus"] = layout_ok
        if info["checksum_status"] == "valid" and info["profile"] == "nexus" and layout_ok:
            return {**rep, "edition": "nexus", "state": "ok", "message": "Nexus disk: header is healthy; nothing to do."}
        rep["edition"] = "custom"                # we only name an edition when we are sure; anything else is "custom"
        if info["checksum_status"] == "valid":
            return {**rep, "state": "not_for_lorri", "reason": "healthy_header_custom_profile",
                    "message": "Header is healthy (profile: custom). Nothing to do here; nothing was touched."}
        return {**rep, "state": "not_for_lorri", "reason": "header_checksum_invalid",
                "message": "The header is there but its checksum does not match. Lorri only repairs a header that is "
                           "entirely zero; a wrong checksum alone is Iris's --fix-checksum."}
    if not rep["head_all_zero"]:
        return {**rep, "state": "unrepairable", "reason": "head_not_zero_and_not_apa"}
    # Head exactly zero: the disk must confirm everything that is going to be built.
    if not ex["ok"]:
        return {**rep, "state": "unrepairable", "reason": f"exfat_not_validated:{ex['why']}"}
    expected = min(total_sectors, MAX_MBR_SECTORS) - P3_START
    if total_sectors < P3_START + MIN_P3_SECTORS:
        return {**rep, "state": "unrepairable", "reason": "disk_too_small"}
    if ex["length"] != expected:
        return {**rep, "state": "unrepairable", "reason": f"exfat_length_mismatch:{ex['length']}!={expected}"}
    # Header 0 keeps the start of the last partition in "prev": it is measured on the disk, not copied from the image.
    parts, problems = walk_chain(read_at, total_sectors, first=MBR_NEXT, expected_prev=0)
    rep["apa_partitions"] = len(parts)
    if not parts:
        return {**rep, "state": "unrepairable", "reason": "apa_chain_missing"}
    hard = hard_problems(problems)
    if hard:
        return {**rep, "state": "unrepairable", "reason": f"apa_chain_invalid:{hard[0]}"}
    if parts[-1]["sector"] + parts[-1]["length"] > P3_START:
        return {**rep, "state": "unrepairable", "reason": "apa_chain_overlaps_exfat"}
    return {**rep, "state": "zero_head_repairable", "p3_start": P3_START, "p3_sectors": expected,
            "apa_last_start": parts[-1]["sector"], "apa_warnings": [p for p in problems if p.startswith("warn:")]}


# ---------------------------------------------------------------- 3. build sector 0
def build_sector0(reference_sec0: bytes, total_sectors: int, last_start: int) -> bytes:
    """New sector 0, in memory. The reference is only read: it is checked and copied into a buffer of our own."""
    if len(reference_sec0) < SECTOR:
        raise LorriError("reference_truncated")
    info = iris.baliza_analyze_sec0(bytes(reference_sec0[:SECTOR]))
    if not (info["has_apa"] and info["profile"] == "nexus" and info["checksum_status"] == "valid"):
        raise LorriError("reference_is_not_a_valid_nexus_image")
    if reference_sec0[510:512] != b"\x55\xAA":
        raise LorriError("reference_has_no_mbr_signature")
    ent = _mbr_entries(bytes(reference_sec0))
    if any(ent[n][1:] != LAYOUT[n] for n in (1, 2)) or ent[3][1] != P3_START:
        raise LorriError("reference_layout_differs_from_nexus")
    sec0 = bytearray(reference_sec0[:SECTOR])
    expand_mbr_partition3(sec0, total_sectors, 0x07, 0)          # same as the flash does with entry 3
    struct.pack_into("<I", sec0, 12, last_start)                 # "prev": start of the last partition OF THIS DISK
    csum = sum(struct.unpack("<127I", sec0[4:512])) & 0xFFFFFFFF
    sec0[:4] = struct.pack("<I", csum)
    chk = iris.baliza_analyze_sec0(bytes(sec0))
    if chk["checksum_status"] != "valid":
        raise LorriError("internal_checksum_failure")
    return bytes(sec0)


# ---------------------------------------------------------------- 4. repair
def parts_last_start(dev, total) -> int:
    """Start of the last partition according to the chain that follows __mbr (to check the 'prev' of header 0)."""
    parts, _ = walk_chain(dev.read_at, total, first=MBR_NEXT, expected_prev=0)
    return parts[-1]["sector"] if parts else -1

def _read_state(path: str):
    with open_reader(path) as dev:
        total = dev.size_bytes // SECTOR
        return diagnose(dev.read_at, total), total


def _safe_name(real: str) -> str:
    """Device path as a file-name part: \\\\.\\PhysicalDrive1 -> PhysicalDrive1, /dev/sdb -> dev_sdb."""
    return re.sub(r"[^A-Za-z0-9._-]", "_", real).strip("._") or "disk"


def plan_or_repair(path: str, reference: str, *, confirm_name: str = "", backup_dir: str = "",
                   allow_file: bool = False, guard=None) -> dict:
    """Without confirm_name: only reports, writes nothing. With the exact device name: repairs."""
    real = (guard or guard_target)(path, allow_file=allow_file)
    rep, total = _read_state(real)
    rep["target"] = real
    rep["written"] = False
    if rep["state"] != "zero_head_repairable":
        return rep
    if not reference:
        rep["state"] = "needs_reference"
        rep["message"] = "The head is zero and the disk matches a Nexus layout. Pass --reference with the image you flashed."
        return rep
    ref_sec0, _compressed = iris._read_sec0_stream(reference)
    new0 = build_sector0(ref_sec0, total, rep["apa_last_start"])
    rep["prev_written"] = rep["apa_last_start"]
    rep["prev_in_reference"] = struct.unpack_from("<I", ref_sec0, 12)[0]
    rep["new_sector0_sha256"] = hashlib.sha256(new0).hexdigest()
    rep["new_checksum"] = f"{struct.unpack_from('<I', new0)[0]:#010x}"
    if not confirm_name:
        rep["state"] = "needs_confirmation"
        rep["message"] = ("EXPERIMENTAL - not guaranteed. To repair, run again with --confirm-name "
                          f"{path} (the exact device name). Only the first sector of the header changes; the rest of the header area is already zero.")
        return rep
    same = (confirm_name.lower() == path.lower()) if IS_WINDOWS else (confirm_name == path)
    if not same:
        raise LorriError("confirmation_does_not_match_device")

    # dated copy of the 4096 bytes BEFORE writing; if it cannot be saved, nothing is written
    bdir = Path(backup_dir) if backup_dir else Path.home() / "nexus-sonda-lorri"
    bdir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    safe = _safe_name(real)
    bfile = bdir / f"lorri-backup-{safe}-{stamp}.bin"
    with open_reader(real) as dev:
        head = dev.read_at(0, HEAD_BYTES)
        boot_before = dev.read_at(P3_START * SECTOR, EXFAT_BOOT_SECTORS * SECTOR)
    if any(head):
        raise LorriError("head_changed_since_inspection")
    with open(bfile, "wb") as fh:
        fh.write(head)
        fh.flush()
        os.fsync(fh.fileno())
    if bfile.stat().st_size != HEAD_BYTES:
        raise LorriError("backup_failed")
    rep["backup"] = str(bfile)

    # the only write: sector 0 (sectors 1-7 are already zero and stay that way; Windows writes the 4096-byte head as a whole)
    with open_raw_device(real, write=True, clean=False) as dev:
        dev.seek(0)
        dev.write_aligned(new0)
        dev.flush()
    rep["written"] = True

    after, _ = _read_state(real)
    with open_reader(real) as dev:
        boot_after = dev.read_at(P3_START * SECTOR, EXFAT_BOOT_SECTORS * SECTOR)
        got = dev.read_at(0, HEAD_BYTES)
    with open_reader(real) as dev:
        parts, problems = walk_chain(dev.read_at, total, first=0, expected_prev=parts_last_start(dev, total))
    if got[:SECTOR] != new0 or any(got[SECTOR:]) or boot_before != boot_after or after["state"] != "ok" or hard_problems(problems):
        rep["state"] = "verification_failed"
        rep["message"] = f"Written, but verification failed. Your original head is saved in {bfile}."
        return rep
    rep["state"] = "repaired"
    rep["message"] = "Header rebuilt and verified. Now repeat the update (--update-sys) to complete the system region."
    return rep


# ---------------------------------------------------------------- CLI
def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Lorri - looks at a hybrid Nexus disk and, only with your permission, repairs a zeroed header")
    ap.add_argument("target", help="whole disk (/dev/sdX, \\\\.\\PhysicalDriveN) or an image file (read-only)")
    ap.add_argument("--reference", default="", help="the image you flashed (read only; .img, .zip, .xz)")
    ap.add_argument("--confirm-name", default="", help="type the device name again to allow the repair")
    ap.add_argument("--backup-dir", default="", help="where the dated copy of the first 4096 bytes goes")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    try:
        is_file = os.path.isfile(a.target) and not _is_physical_win_path(a.target)
        if is_file and (a.confirm_name or a.reference):
            raise LorriError("images_are_read_only_for_lorri", EXIT_GUARD)
        rep = plan_or_repair(a.target, a.reference, confirm_name=a.confirm_name, backup_dir=a.backup_dir, allow_file=is_file)
        rc = EXIT_OK
    except LorriError as e:
        rep, rc = {"state": "refused", "reason": e.code, "written": False,
                   "message": "I cannot repair it safely. I have not touched anything."}, e.exit_code
    except PermissionError:
        rep, rc = {"state": "refused", "reason": "root_required", "written": False,
                   "message": "Administrator privileges are required to read a disk."}, EXIT_GUARD
    if a.json:
        print(json.dumps(rep))
    else:
        print(f"State: {rep['state']}" + (f" ({rep.get('reason')})" if rep.get("reason") else ""))
        if rep.get("message"):
            print(rep["message"])
        if rep.get("backup"):
            print(f"Backup of the original head: {rep['backup']}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
