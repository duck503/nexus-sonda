#!/usr/bin/env python3
"""POSIX (Linux) platform safety & I/O scheduling helpers for SSR."""
import os
import shutil
import subprocess
from pathlib import Path

__all__ = ["is_os_protected_disk", "lower_io_priority"]


def lower_io_priority() -> None:
    """Lower CPU (nice 19) and I/O (ionice idle class 3) priority on Linux."""
    try:
        os.nice(19)
    except Exception:
        pass
    if shutil.which("ionice"):
        try:
            subprocess.run(
                ["ionice", "-c", "3", "-p", str(os.getpid())],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
        except Exception:
            pass


def is_os_protected_disk(dev_path: str) -> tuple[bool, str]:
    """Verify via osdetect.sh (primary) or /sys/block fallback if target holds an active OS."""
    real_dev = os.path.realpath(dev_path)
    osdetect = Path(__file__).resolve().parent.parent / "osdetect.sh"
    if osdetect.is_file():
        res = subprocess.run(
            ["bash", str(osdetect), "--plain", real_dev],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0:
            reason = (res.stderr or res.stdout or "os_protected").strip()
            reason = reason.replace("[BLOCKED] ", "")
            return True, reason
        return False, ""

    # Fallback check if osdetect.sh is unavailable
    try:
        out = subprocess.check_output(
            ["lsblk", "-ln", "-o", "MOUNTPOINT", real_dev],
            text=True,
        )
        for line in out.splitlines():
            mp = line.strip()
            if mp in ("/", "/boot", "/boot/efi", "/home", "/usr", "/var", "[SWAP]"):
                return True, f"os_mountpoint:{mp}"
    except Exception:
        return True, "probe_failed"
    return False, ""
