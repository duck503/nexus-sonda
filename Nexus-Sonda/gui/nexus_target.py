#!/usr/bin/env python3
"""Only act on a real Nexus drive (Fix Trash, PSXCore): never on the system drive or any folder the user picks.

A target is accepted only if ALL of this is true:
  1. it is not on the system volume (C: on Windows, the volume of "/" elsewhere);
  2. its volume is exFAT and its label is NEXUS;
  3. its root holds at least two of the PSBBN folders that a flash creates.
Everything that touches the OS is a parameter, so the rules can be tested without a disk."""
import ntpath
import os
import subprocess
from pathlib import Path

LABEL = "nexus"
EXFAT_NAMES = ("exfat", "fuseblk", "fuse.exfat")     # the Linux exFAT driver reports "exfat"; FUSE reports "fuseblk"
MARKERS = ("DVD", "CD", "POPS", "VCD", "ART", "APPS", "CFG", "CHT", "THM", "VMC")
MIN_MARKERS = 2


def _unescape(s):
    return s.replace("\\040", " ")


def volume_root(path):
    """Root of the volume that holds `path` (drive root on Windows, mount point elsewhere)."""
    if os.name == "nt":
        drive = ntpath.splitdrive(str(path))[0]
        return Path(drive + "\\") if drive else Path(path)
    p = Path(path).resolve()
    while not os.path.ismount(p) and p != p.parent:
        p = p.parent
    return p


def drive_is_system(path, sysdrive):
    """Windows rule on its own (testable anywhere): same drive letter as the system drive."""
    d = ntpath.splitdrive(str(path))[0].upper()
    return bool(d) and d == sysdrive.rstrip("\\/").upper()


def on_system_volume(path):
    if os.name == "nt":
        return drive_is_system(path, os.environ.get("SystemDrive") or "C:")
    try:
        return os.stat(path).st_dev == os.stat("/").st_dev
    except OSError:
        return True            # cannot tell: refuse


def volume_info(root):
    """(label, filesystem) in lower case; ("", "") when unknown."""
    root = Path(root)
    if os.name == "nt":
        import ctypes
        vol, fs = ctypes.create_unicode_buffer(261), ctypes.create_unicode_buffer(261)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(str(root), vol, 260, None, None, None, fs, 260)
        return (vol.value.strip().lower(), fs.value.strip().lower()) if ok else ("", "")
    try:
        for line in Path("/proc/mounts").read_text(encoding="utf-8", errors="ignore").splitlines():
            parts = line.split()
            if len(parts) >= 3 and Path(_unescape(parts[1])) == root:
                label = ""
                try:
                    r = subprocess.run(["lsblk", "-no", "LABEL", parts[0]], capture_output=True, text=True, timeout=5)
                    label = r.stdout.strip().lower()
                except Exception:
                    pass
                return (label or root.name.lower(), parts[2].lower())
    except OSError:
        pass
    return ("", "")


def check_target(path, info=volume_info, system=on_system_volume, root_of=volume_root):
    """(True, "") if `path` is on a Nexus drive, else (False, "system" | "notnexus")."""
    p = Path(path)
    if not p.exists():
        return False, "notnexus"
    if system(p):
        return False, "system"
    root = root_of(p)
    label, fs = info(root)
    if label != LABEL or fs not in EXFAT_NAMES:
        return False, "notnexus"
    try:
        names = {n.upper() for n in os.listdir(root)}
    except OSError:
        return False, "notnexus"
    if sum(1 for m in MARKERS if m in names) < MIN_MARKERS:
        return False, "notnexus"
    return True, ""


def find_nexus_volume():
    """The mounted Nexus drive, or None. Never returns something that fails check_target."""
    cands = []
    if os.name == "nt":
        cands = [Path(f"{c}:\\") for c in "DEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{c}:\\")]
    else:
        try:
            for line in Path("/proc/mounts").read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = line.split()
                if len(parts) >= 3 and parts[2].lower() in EXFAT_NAMES:
                    cands.append(Path(_unescape(parts[1])))
        except OSError:
            pass
    for c in cands:
        if check_target(c)[0]:
            return c
    return None
