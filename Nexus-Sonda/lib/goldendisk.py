#!/usr/bin/env python3
# [EASTER EGG - goldendisk.py] "If I have learned anything today, it is because I have stood on the shoulders of Giants." — Nexus Sonda SSR Engine
import errno
import hashlib
import json
import lzma
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tarfile
import tempfile
import zipfile
SCRIPT_DIR = Path(__file__).resolve().parent
ROOT_DIR = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))
from ssr import (
    IS_WINDOWS,
    expand_mbr_partition3,
    format_exfat_partition,
    is_os_protected_disk,
    lower_io_priority,
    open_raw_device,
    read_mbr_partition3,
    restore_mbr_partition3,
)
import dryrun
from ssr.rawdev import CHUNK_BYTES
from ssr.audit import audit_final_state
IRIS_BIN = SCRIPT_DIR / "iris.py"
def _iris_cmd(extra: list[str]) -> list[str]:
    if getattr(sys, "frozen", False):
        return [sys.executable, "--internal-run", "iris", *extra]
    return [sys.executable, str(IRIS_BIN), *extra]
PROFILES_DIR = ROOT_DIR / "share" / "profiles"
HUMAN_ERRORS = {
    "unknown_arg": "Unknown argument: {v}.",
    "missing_action": "No action specified (--flash-clean, --update-sys, or --fix-checksum).",
    "invalid_verify_mode": "Invalid verification mode: {v} (use strict or fast).",
    "confirmation_required_use_--confirm": "Safety confirmation required: add --confirm to execute.",
    "device_not_found": "Target block device not found: {v}.",
    "not_a_whole_disk": "Target must be a whole disk, not a partition ({v}).",
    "device_read_only": "Target device is write-protected / read-only ({v}).",
    "image_not_found": "Source image file not found: {v}.",
    "iris_detect_failed": "Iris failed to inspect the source image.",
    "image_shorter_than_system_region": "Source image is smaller than the system region to update ({v}).",
    "unknown_or_non_apa_image": "Image does not contain a valid PlayStation 2 APA structure.",
    "profile_mismatch": "Image profile does not match selected profile ({v}).",
    "profile_unreadable": "The profile file share/profiles/{v}.json is damaged or unreadable. Nothing was written to the drive. Reinstall Nexus Sonda or restore that file.",
    "template_not_found": "The exFAT template file was not found ({v}). Nothing was written to the drive.",
    "template_unreadable": "The exFAT template file is damaged or unreadable ({v}). Nothing was written to the drive.",
    "cannot_read_target_size": "Unable to determine capacity of target drive {v}.",
    "target_too_small": "Target drive is smaller than the source image ({v}).",
    "target_too_small_for_part3": "Target drive is too small: the image fits, but there is not enough room left for the exFAT Partition 3 ({v} bytes). Use a larger drive. Nothing was written to the drive.",
    "unsupported_sector_size": "Unsupported logical sector size ({v} bytes; 512 bytes required).",
    "umount_busy": "Cannot unmount busy volume on target drive ({v}). Close open files and retry.",
    "update_requires_hybrid_apa_exfat": "Non-destructive update requires a Hybrid APA+exFAT layout (found: {v}).",
    "part3_missing": "Partition 3 not found on target drive ({v}). Run a clean flash first.",
    "part3_not_exfat": "Partition 3 is not formatted as exFAT (found: {v}).",
    "geom_mismatch": "Partition geometry differs from the source image. Run a clean flash instead.",
    "dd_update_or_verify_failed": "System region write or SHA-256 verification failed.",
    "sfdisk_p3_failed": "Failed to restore Partition 3 entry in MBR.",
    "dd_write_failed": "Raw disk write failed or was interrupted.",
    "verify_read_failed": "The drive could not be read back while verifying it ({v}). It may have been disconnected, or its adapter stopped answering. Do not trust it: write it again, or try another USB port, cable or adapter.",
    "device_busy": "Target drive is in use by another process or mounted ({v}). Close it and retry.",
    "insufficient_temp_space": "Not enough free space to extract the compressed image ({v}).",
    "final_audit_failed": "Final read-back audit failed ({v}). Do not trust this drive: flash again or try another adapter/card.",
    "verification_failed": "SHA-256 verification failed after writing.",
    "sfdisk_expand_failed": "Failed to expand Partition 3 to full disk capacity.",
    "mkfs_exfat_failed": "Failed to format Partition 3 as exFAT.",
    "invalid_hook_path": "Blocked unsafe post-flash hook path: {v}.",
}
def emit_json_ok(**kwargs) -> None:
    d = {"schema_version": 2, "status": "ok"}
    d.update(kwargs)
    print(json.dumps(d), flush=True)
def _effective_profile(profile: str, det_prof: str) -> str:
    """The profile whose file a clean flash reads for the exFAT label (same rule as the formatting step)."""
    return det_prof if profile in ("custom", "auto") and det_prof in ("nexus", "definitive") else profile


def _data_partition_of(data) -> dict:
    """The exFAT description of a profile or template (same lookup the formatting step does)."""
    dp = data.get("data_partition") or data.get("exfat") or {}
    if not isinstance(dp, dict):
        raise ValueError("data_partition_not_an_object")
    folders = dp.get("folders")
    if folders is not None and not isinstance(folders, list):
        raise ValueError("folders_not_a_list")
    if int(dp.get("cluster_bytes") or 32768) < 512:
        raise ValueError("cluster_bytes_too_small")
    return dp


def _check_inputs_readable(eff_prof: str, tpl_file: str, out_mode: str) -> None:
    """Refuse BEFORE touching the drive when a file the clean flash will read later cannot be used:
    the profile (share/profiles/<name>.json) and the exFAT template given with --tpl (.json or .bin).
    A missing profile is allowed (the formatting step then uses its defaults); a missing or damaged template is not,
    because the user asked for it. The checks parse the files exactly as the formatting step does."""
    prof_file = PROFILES_DIR / f"{eff_prof}.json"
    if prof_file.is_file():
        try:
            data = json.loads(prof_file.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("profile_not_an_object")
            _data_partition_of(data)
        except (OSError, ValueError, TypeError):
            emit_err(3, f"profile_unreadable:{eff_prof}", out_mode)
    if tpl_file:
        if not os.path.isfile(tpl_file):
            emit_err(3, f"template_not_found:{os.path.basename(tpl_file)}", out_mode)
        try:
            t_label, t_dirs, _ = _load_template(tpl_file)
            if tpl_file.lower().endswith(".bin") and not (t_label or t_dirs):
                raise ValueError("not_an_exfat_template")      # the reader is tolerant: garbage would silently be ignored
        except Exception:
            emit_err(3, f"template_unreadable:{os.path.basename(tpl_file)}", out_mode)


def emit_err(code: int, raw: str, out_mode: str = "human") -> None:
    k, _, v = raw.partition(":")
    tmpl = HUMAN_ERRORS.get(k)
    human = tmpl.format(v=v.replace("_", " ")) if tmpl else raw
    if out_mode == "json":
        print(
            json.dumps(
                {
                    "schema_version": 2,
                    "status": "error",
                    "code": int(code),
                    "error_code": raw,
                    "message": human,
                }
            ),
            flush=True,
        )
    else:
        sys.stderr.write(f"[ERROR {code}] {human}\n")
        sys.stderr.flush()
    sys.exit(int(code))
def _unmount_linux_partitions(dev: str, out_mode: str) -> None:
    if IS_WINDOWS:
        return
    try:
        raw = subprocess.check_output(["lsblk", "-ln", "-o", "PATH,MOUNTPOINT", dev], text=True)
    except Exception:
        return
    for line in raw.splitlines()[1:]:
        parts = line.split(None, 1)
        if len(parts) == 2 and parts[1].strip():
            mp = parts[0].strip()
            r = subprocess.run(["umount", mp], capture_output=True)
            if r.returncode != 0:
                emit_err(6, f"umount_busy:{mp}:{parts[1].strip()}", out_mode)
    subprocess.run(["udevadm", "settle"], stderr=subprocess.DEVNULL)
def _refresh_linux_kernel_table(dev: str) -> None:
    if IS_WINDOWS:
        return
    if shutil.which("partprobe"):
        subprocess.run(["partprobe", dev], stderr=subprocess.DEVNULL)
    if shutil.which("udevadm"):
        subprocess.run(["udevadm", "settle"], stderr=subprocess.DEVNULL)
def _validate_target(dev: str, out_mode: str) -> str:
    if not dev:
        emit_err(3, "device_not_found:none", out_mode)
    if IS_WINDOWS:
        if not dev.lower().startswith(r"\\.\physicaldrive"):
            emit_err(3, f"not_a_whole_disk:{dev}", out_mode)
        prot, reason = is_os_protected_disk(dev)
        if prot:
            emit_err(6, reason or f"os_protected:{dev}", out_mode)
        from ssr.platform_win import is_safe_win32_bus
        safe_bus, bus_reason = is_safe_win32_bus(dev)
        if not safe_bus:
            emit_err(6, bus_reason or f"unsafe_bus:{dev}", out_mode)
        return dev
    if not os.path.exists(dev):
        emit_err(3, f"device_not_found:{dev}", out_mode)
    real_dev = os.path.realpath(dev)
    try:
        info = subprocess.check_output(["lsblk", "-dn", "-o", "TYPE,RO", real_dev], text=True).strip()
        parts = info.split()
        dtype = parts[0] if parts else ""
        dro = parts[1] if len(parts) > 1 else "0"
    except Exception:
        dtype, dro = "", "0"
    if dtype not in ("disk", "loop"):
        emit_err(3, f"not_a_whole_disk:{real_dev}:{dtype or 'unknown'}", out_mode)
    if dro != "0":
        emit_err(6, f"device_read_only:{real_dev}", out_mode)
    prot, reason = is_os_protected_disk(real_dev)
    if prot:
        emit_err(6, reason or f"os_protected:{real_dev}", out_mode)
    return real_dev
from dtr import _first_diff, ImgStreamReader as _ImgStreamReader, extract_compressed_image as _dtr_extract, inspect_single_zip_member as _dtr_zip, stream_write_and_hash as _stream_write_and_hash, verify_disk_raw as _dtr_verify
from ssr.exfat import load_exfat_template as _load_template, read_exfat_tree as _read_exfat_tree
def _inspect_single_zip_member(src_path: str, out_mode: str):
    try:
        return _dtr_zip(src_path)
    except RuntimeError as e:
        emit_err(3, str(e), out_mode)
def _extract_compressed_image(src_path: str, tmp_dir: str, out_mode: str, extract_zip: bool = False) -> str:
    try:
        return _dtr_extract(src_path, tmp_dir, out_mode, extract_zip)
    except RuntimeError as e:
        emit_err(3, str(e), out_mode)
def _has_residual_apa_signatures(raw_dev) -> bool:
    sz = raw_dev.size_bytes
    if sz < 512:
        return False
    if raw_dev.read_at(0, 512)[4:8] == b"APA\x00":
        return True
    step = 128 * 1024 * 1024
    for off in range(step, min(sz - 512, 4 * 1024**3), step):
        if raw_dev.read_at(off, 512)[4:8] == b"APA\x00":
            return True
    return False
def _purge_residual_apa_signatures(raw_dev) -> None:
    if not _has_residual_apa_signatures(raw_dev):
        return
    sz = raw_dev.size_bytes
    zero_1m = b"\x00" * (1024 * 1024)
    for m in range(min(16, sz // (1024 * 1024))):
        raw_dev.seek(m * 1024 * 1024)
        raw_dev.write_aligned(zero_1m)
    zero_64k = b"\x00" * 65536
    step = 128 * 1024 * 1024
    for off in range(step, min(sz - 65536, 4 * 1024**3), step):
        raw_dev.seek(off)
        raw_dev.write_aligned(zero_64k)
    raw_dev.flush()
class _HeldHead:
    """Only for --update-sys on Linux: keeps the first 4 KiB (MBR + APA header) in memory and does not write them until the end.
    So, if the update is interrupted (Ctrl+C, power cut, I/O error), the disk's partition table stays intact and
    partition 3 does not change size; repeating the update completes it. Windows already does the same inside its device."""
    HEAD = 4096

    def __init__(self, dev):
        self._d = dev
        self._head = bytearray(dev.read_at(0, self.HEAD))
        self._pos = 0

    def __getattr__(self, name):
        return getattr(self._d, name)

    def seek(self, offset):
        self._pos = offset
        self._d.seek(offset)

    def write_aligned(self, data):
        mv = memoryview(data)
        n = len(mv)
        if self._pos < self.HEAD:
            take = min(self.HEAD - self._pos, n)
            self._head[self._pos:self._pos + take] = mv[:take]
            self._pos += take
            mv = mv[take:]
        if len(mv):
            self._d.seek(self._pos)
            self._d.write_aligned(mv)
            self._pos += len(mv)
        return n

    def read_at(self, offset, size):
        out = self._d.read_at(offset, size)
        if offset < self.HEAD and out:
            out = bytearray(out)
            take = min(self.HEAD - offset, len(out))
            out[:take] = self._head[offset:offset + take]
            out = bytes(out)
        return out

    def seal(self):
        self._d.seek(0)
        self._d.write_aligned(bytes(self._head))
        self._d.flush()


def _verify_disk(img_path: str, raw_dev, total_bytes: int, mode: str, img_sha: str, out_mode: str) -> str:
    try:
        return _dtr_verify(img_path, raw_dev, total_bytes, mode, img_sha, out_mode)
    except RuntimeError as e:
        sys.stderr.write(f"[VERIFY-ERR] {e}\n"); sys.stderr.flush()
        emit_err(4, str(e) or "verification_failed", out_mode)
def _verify_reopen(img: str, dev: str, total_bytes: int, out_mode: str) -> None:
    """Second verification with a NEW handle (no cache): compares the image with the medium.
    It skips the first 4 KiB (sealing/MBR; the final audit covers them). Enable with SONDA_VERIFY_REOPEN=1."""
    if os.environ.get("SONDA_VERIFY_REOPEN", "0") != "1":
        return
    sys.stderr.write("[3.5/4] Re-verifying from the medium (fresh handle)...\n" if out_mode == "human" else "STEP:VERIFY_REOPEN\n")
    sys.stderr.flush()
    skip, step = 4096, 4 * 1024 * 1024
    last_err = ""
    for direct in (True, False):   # if NO_BUFFERING is not supported by the bridge, retry with a normal read
        try:
            with open_raw_device(dev, write=False, direct=direct) as rd, _ImgStreamReader(img) as fin:
                rd.drop_cache()
                off = 0
                while off < total_bytes:
                    n = min(step, total_bytes - off)
                    ib, db = fin.read_exact(n), rd.read_at(off, n)
                    if off == 0:
                        ib, db = ib[skip:], db[skip:]
                    if ib != db:
                        k = _first_diff(ib, db)
                        emit_err(4, f"verification_failed:reopen_off_{off + (skip if off == 0 else 0) + max(k, 0)}_of_{total_bytes}", out_mode)
                    off += n
            return
        except SystemExit:
            raise
        except Exception as ex:
            last_err = f"{type(ex).__name__}"
    emit_err(4, f"verification_failed:reopen_read_error:{last_err}", out_mode)


def _part3_shortfall(img: str, img_bytes: int, dev_bytes: int):
    """Clean flash of a hybrid image: does Partition 3 fit on the target? Same function, same numbers as the real expansion,
    but BEFORE writing anything. Returns None when it fits (or cannot be judged), else the minimum disk size in bytes."""
    try:
        with _ImgStreamReader(img) as fin:
            sec0 = fin.read_exact(512)
    except Exception:
        return None          # only a pre-check: the expansion itself still refuses at write time
    try:
        expand_mbr_partition3(bytearray(sec0), dev_bytes // 512, 0x07, min_start_lba=(img_bytes // 512))
        return None
    except ValueError:
        pass
    try:
        start, _ = expand_mbr_partition3(bytearray(sec0), 0xFFFFFFFF, 0x07, min_start_lba=(img_bytes // 512))
    except ValueError:
        return None
    return (start + 40961) * 512      # the expansion needs usable_end > start + 40960 sectors (20 MiB for the exFAT)


def _check_target_fits(img: str, img_bytes: int, dev_bytes: int, action: str, arch_type: str, out_mode: str) -> None:
    """The two size checks that must pass before anything is written: the image fits, and (clean flash of a hybrid) so does Partition 3.
    Called before extracting a hybrid .zip (its size and sector 0 are known without extracting) and again once the image is a plain file."""
    if dev_bytes < img_bytes:
        emit_err(3, f"target_too_small:img_{img_bytes}_dev_{dev_bytes}", out_mode)
    if action == "flash-clean" and not arch_type.startswith("PURE_APA_NATIVE") \
            and not img.lower().endswith((".xz", ".tar.gz", ".tgz", ".7z")):    # a dry-run does not extract those: not judged
        need_p3 = _part3_shortfall(img, img_bytes, dev_bytes)
        if need_p3:
            emit_err(3, f"target_too_small_for_part3:need_{need_p3}_dev_{dev_bytes}", out_mode)


def _tmp_base(img: str):
    """Temporaries directory: SONDA_TMPDIR or next to the image (never /tmp, which can be RAM)."""
    d = os.environ.get("SONDA_TMPDIR") or os.path.dirname(os.path.abspath(img))
    return d if os.path.isdir(d) and os.access(d, os.W_OK) else None


def _final_audit(dev: str, hybrid: bool, dev_bytes: int, min_p3_start: int, out_mode: str, fresh_format: bool = True) -> None:
    """Read-only audit of the final state, with a new handle and without block cache."""
    if os.environ.get("SONDA_FINAL_CHECK", "1") == "0":
        return
    sys.stderr.write("[4/4] Final read-back audit...\n" if out_mode == "human" else "STEP:FINAL_AUDIT\n")
    sys.stderr.flush()
    probs: list[str] = []
    for direct in (True, False):   # direct read if the bridge supports it; otherwise a normal read
        try:
            with open_raw_device(dev, write=False, direct=direct) as rd:
                rd.drop_cache()
                probs = audit_final_state(rd, hybrid, dev_bytes // 512, min_p3_start, compare_backup=fresh_format)
            break
        except Exception as ex:
            probs = [f"audit_read_error:{type(ex).__name__}"]
    if not probs:
        det = subprocess.run(_iris_cmd(["--detect", "--plain", dev]), capture_output=True, text=True)
        status = next((l.split("=", 1)[1].strip() for l in det.stdout.splitlines() if l.startswith("CHECKSUM_STATUS=")), "")
        if status != "valid":
            probs = [f"apa_checksum_{status or 'unknown'}"]
    if probs:
        emit_err(4, "final_audit_failed:" + ",".join(probs), out_mode)


def _fix_apa_checksum(dev: str, eff_prof: str, out_mode: str) -> str:
    cmd = _iris_cmd(["--fix-checksum", "--plain", dev])
    if eff_prof in ("nexus", "definitive"):
        cmd[3:3] = ["--profile", eff_prof]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode == 0:
        for line in r.stdout.splitlines():
            if line.startswith("CHECKSUM="):
                return line.split("=", 1)[1].strip()
    det = subprocess.run(_iris_cmd(["--detect", "--plain", dev]), capture_output=True, text=True)
    for line in det.stdout.splitlines():
        if line.startswith("STORED="):
            return line.split("=", 1)[1].strip()
    return "0x00000000"
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
def main() -> None:
    lower_io_priority()
    action = ""
    img = ""
    dev = ""
    profile = "auto"
    tpl_file = ""
    confirm = False
    out_mode = "human"
    verify_mode = "strict"
    dry_run = False
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("--flash-clean", "--flash", "--flash-nexus", "--flash-custom"):
            action = "flash-clean"
            i += 1
        elif a in ("--update-sys", "--update", "--update-nexus", "--update-custom"):
            action = "update-sys"
            i += 1
        elif a in ("--fix-checksum", "--fix-nexus", "--fix-definitive"):
            action = "fix-checksum"
            i += 1
        elif a == "--img" and i + 1 < len(args):
            img = args[i + 1]
            i += 2
        elif a == "--dev" and i + 1 < len(args):
            dev = args[i + 1]
            i += 2
        elif a == "--profile" and i + 1 < len(args):
            profile = args[i + 1]
            i += 2
        elif a == "--tpl" and i + 1 < len(args):
            tpl_file = args[i + 1]
            i += 2
        elif a == "--verify" and i + 1 < len(args):
            verify_mode = args[i + 1]
            i += 2
        elif a == "--dry-run":
            dry_run = True
            i += 1
        elif a == "--confirm":
            confirm = True
            i += 1
        elif a == "--human":
            out_mode = "human"
            i += 1
        elif a == "--json":
            out_mode = "json"
            i += 1
        elif a in ("--plain", "-q", "--quiet"):
            out_mode = "plain"
            i += 1
        else:
            emit_err(2, f"unknown_arg:{a}", out_mode)
    if verify_mode not in ("strict", "fast"):
        emit_err(2, f"invalid_verify_mode:{verify_mode}", out_mode)
    if not action:
        emit_err(2, "missing_action", out_mode)
    if not dry_run and not confirm:
        emit_err(2, "confirmation_required_use_--confirm", out_mode)
    dev = _validate_target(dev, out_mode)
    if action == "fix-checksum":
        if dry_run:
            if out_mode == "json":
                emit_json_ok(action="fix-checksum", dry_run=True, profile=profile, device=dev)
            else:
                print(f"[DRY-RUN OK] Ready to fix checksum on {dev} ({profile})")
            sys.exit(0)
        r = subprocess.run(_iris_cmd(["--fix-checksum", "--profile", profile, f"--{out_mode}", dev]))
        sys.exit(r.returncode)
    if not img or not os.path.isfile(img):
        emit_err(3, f"image_not_found:{img}", out_mode)
    det_res = subprocess.run(_iris_cmd(["--detect", "--json", img]), capture_output=True, text=True)
    if det_res.returncode != 0:
        emit_err(3, "iris_detect_failed", out_mode)
    det = json.loads(det_res.stdout)
    det_prof = det.get("profile", "unknown")
    arch_type = det.get("architecture", "UNKNOWN_OR_NON_APA")
    if arch_type == "UNKNOWN_OR_NON_APA":
        emit_err(3, "unknown_or_non_apa_image", out_mode)
    if profile not in ("custom", "auto") and det_prof != profile:
        emit_err(3, f"profile_mismatch:expected_{profile}_got_{det_prof}", out_mode)
    if action == "flash-clean" and not arch_type.startswith("PURE_APA_NATIVE"):
        _check_inputs_readable(_effective_profile(profile, det_prof), tpl_file, out_mode)
    tmp_ext = tempfile.mkdtemp(prefix=".gd_ext_", dir=_tmp_base(img))
    # A hybrid .zip is extracted like .xz/.tar.gz/.7z (the same rule as the GUI); a pure APA .zip is still streamed.
    zip_extract = zipfile.is_zipfile(img) and not arch_type.startswith("PURE_APA_NATIVE") and not dry_run
    if zip_extract:
        z_meta = _inspect_single_zip_member(img, out_mode)    # an invalid zip stops here, before any extraction
        need_free = z_meta[1] + (64 << 20)
        try:                                                  # refuse a drive that is too small BEFORE extracting gigabytes
            with open_raw_device(dev, write=False) as early_dev:
                if early_dev.size_bytes > 0:
                    _check_target_fits(img, z_meta[1], early_dev.size_bytes, action, arch_type, out_mode)
        except SystemExit:
            shutil.rmtree(tmp_ext, ignore_errors=True)
            raise
    elif img.lower().endswith((".xz", ".tar.gz", ".tgz", ".7z")) and not zipfile.is_zipfile(img):
        need_free = 2 * os.path.getsize(img)
    else:
        need_free = 0
    if need_free:
        try:
            if shutil.disk_usage(tmp_ext).free < need_free:
                shutil.rmtree(tmp_ext, ignore_errors=True)
                emit_err(3, f"insufficient_temp_space:{os.path.dirname(os.path.abspath(img))}", out_mode)
        except OSError:
            pass
    try:
        if not dry_run:
            img = _extract_compressed_image(img, tmp_ext, out_mode, zip_extract)
            if not os.path.isfile(img):
                emit_err(3, f"image_not_found:{img}", out_mode)
        zip_meta = _inspect_single_zip_member(img, out_mode)
        img_bytes = zip_meta[1] if zip_meta else os.path.getsize(img)
        with open_raw_device(dev, write=False) as probe_dev:
            dev_bytes = probe_dev.size_bytes
            if dev_bytes <= 0:
                emit_err(3, f"cannot_read_target_size:{dev}", out_mode)
            _check_target_fits(img, img_bytes, dev_bytes, action, arch_type, out_mode)
            if action == "update-sys":
                if arch_type != "HYBRID_APA_EXFAT":
                    emit_err(3, f"update_requires_hybrid_apa_exfat:{arch_type}", out_mode)
                tgt_det = subprocess.run(_iris_cmd(["--detect", "--json", dev]), capture_output=True, text=True)
                if tgt_det.returncode != 0:
                    emit_err(3, "iris_detect_failed", out_mode)
                td = json.loads(tgt_det.stdout)
                tgt_arch = td.get("architecture", "UNKNOWN_OR_NON_APA")
                tgt_prof = td.get("profile", "unknown")
                if tgt_arch != "HYBRID_APA_EXFAT":
                    emit_err(3, f"update_requires_hybrid_apa_exfat:target_{tgt_arch}", out_mode)
                if det_prof in ("nexus", "definitive") and tgt_prof in ("nexus", "definitive") and det_prof != tgt_prof:
                    emit_err(3, f"profile_mismatch:disk_{tgt_prof}_vs_img_{det_prof}", out_mode)
                with _ImgStreamReader(img) as fimg:
                    img_sec0 = fimg.read_exact(512)
                dev_sec0 = probe_dev.read_at(0, 512)
                try:
                    i_p3_s, _, _ = read_mbr_partition3(img_sec0)
                    d_p3_s, d_p3_sz, d_p3_tp = read_mbr_partition3(dev_sec0)
                except ValueError:
                    emit_err(3, "geom_mismatch", out_mode)
                if d_p3_s <= 0:
                    emit_err(3, f"part3_missing:{dev}", out_mode)
                vbr_p3 = probe_dev.read_at(d_p3_s * 512, 512)
                if vbr_p3[3:11] != b"EXFAT   ":
                    emit_err(3, f"part3_not_exfat:{dev}", out_mode)
                if i_p3_s != d_p3_s:
                    emit_err(3, "geom_mismatch", out_mode)
                if img_bytes < 16 * 1024 * 1024:
                    emit_err(3, f"image_shorter_than_system_region:img_{img_bytes}_need_16777216", out_mode)
                upd_bytes = (min(img_bytes, d_p3_s * 512) // 512) * 512
        if dry_run:
            if out_mode == "json":
                if action == "update-sys":
                    emit_json_ok(action="update-sys", dry_run=True, profile=det_prof, device=dev, verify_mode=verify_mode, **dryrun.update_summary(upd_bytes, d_p3_s, d_p3_sz))
                else:
                    emit_json_ok(action="flash-clean", dry_run=True, profile=det_prof, architecture=arch_type, device=dev, verify_mode=verify_mode, **dryrun.flash_summary(img_bytes))
            else:
                print(f"[DRY-RUN OK] Ready for {action} on {dev} ({det_prof} | verify={verify_mode})")
                if out_mode == "human":
                    for _ln in (dryrun.update_text(dev, upd_bytes, d_p3_s, d_p3_sz) if action == "update-sys" else dryrun.flash_text(dev, img_bytes)):
                        print(_ln)
            sys.exit(0)
        with open_raw_device(dev, write=False) as recheck_dev:
            if recheck_dev.size_bytes != dev_bytes:
                emit_err(3, f"device_changed_before_write:{dev}", out_mode)
        _unmount_linux_partitions(dev, out_mode)
        if action == "update-sys":
            try:
                with open_raw_device(dev, write=True, clean=False, keep_head=True) as wraw:
                    wdev = _HeldHead(wraw) if os.name == "posix" else wraw
                    wrote_ok = False
                    try:
                        img_sha = _stream_write_and_hash(img, wdev, upd_bytes, out_mode)
                        wrote_ok = True
                        disk_sha = _verify_disk(img, wdev, upd_bytes, verify_mode, img_sha, out_mode)
                    finally:
                        if wrote_ok:
                            sec0 = bytearray(wdev.read_at(0, 512))
                            restore_mbr_partition3(sec0, d_p3_s, d_p3_sz, d_p3_tp)
                            wdev.seek(0)
                            wdev.write_aligned(sec0)
                            wdev.flush()
                            if isinstance(wdev, _HeldHead):
                                wdev.seal()
                            if hasattr(wdev, "mark_complete"):
                                wdev.mark_complete()      # Windows: seal the new header; without this the original is put back
            except SystemExit:
                raise
            except Exception as ex:
                sys.stderr.write(f"[UPDATE-ERR] {type(ex).__name__}: {ex}\n")
                sys.stderr.flush()
                if getattr(ex, "errno", None) == errno.EBUSY:
                    emit_err(6, f"device_busy:{dev}", out_mode)
                if "verification_failed" in str(ex):
                    emit_err(4, "verification_failed", out_mode)
                emit_err(4, f"dd_update_or_verify_failed:{type(ex).__name__}:{ex}", out_mode)
            _verify_reopen(img, dev, upd_bytes, out_mode)
            _refresh_linux_kernel_table(dev)
            eff_prof = det_prof if profile in ("custom", "auto") and det_prof in ("nexus", "definitive") else profile
            csum = _fix_apa_checksum(dev, eff_prof, out_mode)
            _final_audit(dev, True, dev_bytes, 0, out_mode, fresh_format=False)
            if out_mode == "json":
                emit_json_ok(
                    action="update-sys",
                    profile=profile,
                    device=dev,
                    checksum=csum,
                    verify_mode=verify_mode,
                    image_sha256=img_sha,
                    disk_sha256=disk_sha,
                )
            elif out_mode == "plain":
                print(f"STATUS=ok\nACTION=update-sys\nPROFILE={profile}\nDEVICE={dev}\nCHECKSUM={csum}\nVERIFY_MODE={verify_mode}\nIMAGE_SHA256={img_sha}")
            else:
                print(f"[OK] Updated {dev} ({profile}) | Checksum: {csum} | Verify: {verify_mode}")
            sys.exit(0)
        # Full clean flash
        sys_end = img_bytes // 512      # end of the system region (sectors); an integrated image carries its own partition 3 inside
        folders_source = "profile"
        phase = "write"      # lets the generic handler below tell a failed read-back from a failed write
        try:
            with open_raw_device(dev, write=True) as wdev:
                _purge_residual_apa_signatures(wdev)
                img_sha = _stream_write_and_hash(img, wdev, img_bytes, out_mode)
                phase = "verify"
                disk_sha = _verify_disk(img, wdev, img_bytes, verify_mode, img_sha, out_mode)
                phase = "format"
                img_lbl, img_dirs = "", []
                if not arch_type.startswith("PURE_APA_NATIVE"):
                    # Integrated image: if its MBR puts partition 3 INSIDE the image and that exFAT has folders, the
                    # developer's structure is the template (like a .json/.bin). It is read from the medium already written and
                    # verified, before reformatting, and only within the bytes of the image (never old data of the target).
                    try:
                        _ip3 = read_mbr_partition3(wdev.read_at(0, 512))[0]
                    except ValueError:
                        _ip3 = 0
                    if 0 < _ip3 < img_bytes // 512:
                        sys_end = _ip3
                        _lim = img_bytes
                        _tree_info = {}
                        _rd = lambda off, n: wdev.read_at(off, min(n, (_lim - off) // 512 * 512)) if off + 512 <= _lim else b""
                        _l, _d, _ = _read_exfat_tree(_rd, _ip3 * 512, _tree_info)
                        if _d:
                            img_lbl, img_dirs = _l, _d
                            if _tree_info.get("truncated"):
                                sys.stderr.write("[WARN] image folder layout is larger than the safety limits; the extra folders were ignored\n")
                if not arch_type.startswith("PURE_APA_NATIVE"):
                    if out_mode == "human":
                        sys.stderr.write("[2/4] Expanding partition 3 and formatting exFAT (32K)...\n")
                    else:
                        sys.stderr.write("STEP:EXPAND_FORMAT\n")
                    sys.stderr.flush()
                    sec0 = bytearray(wdev.read_at(0, 512))
                    try:
                        p3_start, p3_new_sz = expand_mbr_partition3(sec0, dev_bytes // 512, 0x07, min_start_lba=(img_bytes // 512))
                        wdev.seek(0)
                        wdev.write_aligned(sec0)
                        wdev.flush()
                    except Exception as ex:
                        sys.stderr.write(f"[ERR-P3] {ex}\n"); sys.stderr.flush()
                        emit_err(5, f"sfdisk_expand_failed:{ex}", out_mode)
                    eff_prof = det_prof if profile in ("custom", "auto") and det_prof in ("nexus", "definitive") else profile
                    prof_file = PROFILES_DIR / f"{eff_prof}.json"
                    prof_data = json.loads(prof_file.read_text(encoding="utf-8")) if prof_file.is_file() else {}
                    dp = prof_data.get("data_partition") or prof_data.get("exfat") or {}
                    tpl_lbl, tpl_dirs, tpl_clus = _load_template(tpl_file)
                    fs_label = tpl_lbl or img_lbl or dp.get("label", "nexus")   # nothing is inherited from the old volume of the target drive
                    if tpl_dirs:
                        base_dirs, folders_source = tpl_dirs, "template"
                    elif img_dirs:
                        base_dirs, folders_source = img_dirs, "image"
                        sys.stderr.write(f"STEP:IMAGE_LAYOUT:{len(img_dirs)}\n")
                        sys.stderr.flush()
                    else:
                        base_dirs = dp.get("folders") or ["DVD", "CD", "POPS", "VCD", "ART", "APPS", "CFG", "CHT", "THM", "VMC"]
                    merged_dirs = list(dict.fromkeys(base_dirs))
                    clus_bytes = tpl_clus if tpl_file else int(dp.get("cluster_bytes") or 32768)
                    if out_mode == "human":
                        sys.stderr.write("[3/4] Creating PSBBN folders and verifying APA checksum...\n")
                    else:
                        sys.stderr.write("STEP:FOLDERS_APA\n")
                    sys.stderr.flush()
                    try:
                        format_exfat_partition(
                            wdev,
                            part_start_sector=p3_start,
                            part_sectors=p3_new_sz,
                            label=fs_label,
                            folders=merged_dirs,
                            cluster_bytes=clus_bytes,
                        )
                        wdev.flush()
                    except Exception as ex:
                        sys.stderr.write(f"[ERR-EXFAT] {ex}\n"); sys.stderr.flush()
                        emit_err(5, f"mkfs_exfat_failed:{ex}", out_mode)
        except SystemExit:
            raise
        except Exception as ex:
            if getattr(ex, "errno", None) == errno.EBUSY:
                emit_err(6, f"device_busy:{dev}", out_mode)
            # The generic message hides the cause; keep it in the log (e.g. [WinError 1167] = device lost).
            sys.stderr.write(f"[WRITE-ERR] {type(ex).__name__}: {ex}\n"); sys.stderr.flush()
            if phase == "verify" and isinstance(ex, OSError):
                emit_err(4, f"verify_read_failed:{ex}", out_mode)      # the drive stopped answering while it was read back
            emit_err(4, f"dd_write_failed:{ex}", out_mode)
        _verify_reopen(img, dev, min(img_bytes, sys_end * 512), out_mode)
        _refresh_linux_kernel_table(dev)
        eff_prof = det_prof if profile in ("custom", "auto") and det_prof in ("nexus", "definitive") else profile
        csum = _fix_apa_checksum(dev, eff_prof, out_mode)
        _final_audit(dev, not arch_type.startswith("PURE_APA_NATIVE"), dev_bytes, sys_end, out_mode)
        if arch_type.startswith("PURE_APA_NATIVE"):
            if out_mode == "json":
                emit_json_ok(
                    action="flash-clean",
                    profile=profile,
                    layout="pure_apa",
                    device=dev,
                    checksum=csum,
                    verify_mode=verify_mode,
                    image_sha256=img_sha,
                    disk_sha256=disk_sha,
                )
            elif out_mode == "plain":
                print(f"STATUS=ok\nPROFILE={profile}\nLAYOUT=pure_apa\nDEVICE={dev}\nCHECKSUM={csum}\nVERIFY_MODE={verify_mode}\nIMAGE_SHA256={img_sha}")
            else:
                print(f"[OK] Flashed {dev} ({profile} | Pure APA Native) | Checksum: {csum} | Image SHA256: {img_sha}")
        else:
            part3_node = dev if IS_WINDOWS else (f"{dev}p3" if dev[-1].isdigit() else f"{dev}3")
            if out_mode == "json":
                emit_json_ok(
                    action="flash-clean",
                    profile=profile,
                    device=dev,
                    part3=part3_node,
                    checksum=csum,
                    verify_mode=verify_mode,
                    image_sha256=img_sha,
                    disk_sha256=disk_sha,
                    folders_source=folders_source,
                )
            elif out_mode == "plain":
                print(f"STATUS=ok\nPROFILE={profile}\nDEVICE={dev}\nPART3={part3_node}\nCHECKSUM={csum}\nVERIFY_MODE={verify_mode}\nIMAGE_SHA256={img_sha}")
            else:
                print(f"[OK] Flashed {dev} ({profile}) | Checksum: {csum} | Image SHA256: {img_sha}")
    finally:
        shutil.rmtree(tmp_ext, ignore_errors=True)
INTERRUPTED_RC = 130   # conventional for Ctrl+C (128 + SIGINT)


def interrupted_message(argv) -> str:
    """Short message after an interruption; there is no technical data the user has to read."""
    if "--update-sys" in argv:
        return ("Interrupted. The data on your drive (Partition 3) was not touched, but the PSBBN system area is "
                "only partly updated and the drive must NOT be used until you run the update again. "
                "If the update cannot be completed, flash the drive again.")
    return ("Interrupted. The drive is left incomplete: run the same operation again before using it.")


def run_cli() -> None:
    """Command-line entry point: an interruption (Ctrl+C / SIGINT) is a normal exit, not a failure."""
    try:
        main()
    except KeyboardInterrupt:
        print("\n" + interrupted_message(sys.argv[1:]), file=sys.stderr)
        sys.exit(INTERRUPTED_RC)


if __name__ == "__main__":
    run_cli()
