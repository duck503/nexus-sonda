#!/usr/bin/env python3
"""The part of the lorri card that is not drawing: which command is run, what the answer means, and when the repair button may
be pressed. No Tk here, so it is tested without a screen. The GUI never decides anything about the disk: it only calls
`nexus-sonda --lorri` (the same code as the CLI) and shows what it says."""
import json
import os
import subprocess
import sys
from pathlib import Path

IS_WINDOWS = (os.name == "nt")
LIB = Path(__file__).resolve().parent.parent / "lib"

# state (and, for refusals, reason) -> language key. Anything unknown falls back to the generic key, never to a guess.
STATE_KEYS = {
    "ok": "GUI_LORRI_S_OK",
    "not_for_lorri": "GUI_LORRI_S_NOT_FOR",
    "unrepairable": "GUI_LORRI_S_UNREPAIRABLE",
    "needs_reference": "GUI_LORRI_S_NEEDS_REF",
    "needs_confirmation": "GUI_LORRI_S_NEEDS_CONF",
    "repaired": "GUI_LORRI_S_REPAIRED",
    "verification_failed": "GUI_LORRI_S_VERIFY_FAILED",
    "refused": "GUI_LORRI_S_REFUSED",
}
REASON_KEYS = {
    "root_required": "GUI_LORRI_R_ROOT",
    "confirmation_does_not_match_device": "GUI_LORRI_R_CONFIRM",
    "head_changed_since_inspection": "GUI_LORRI_R_CHANGED",
    "backup_failed": "GUI_LORRI_R_BACKUP",
}
# indicative texts shown while lorri works, in the order it really goes (one process: not a measurement)
PHASE_KEYS = ("GUI_LORRI_PH1", "GUI_LORRI_PH2", "GUI_LORRI_PH3", "GUI_LORRI_PH4")

# states in which the repair section opens (the disk is a zero-head Nexus disk and a reference is the only thing missing)
REPAIR_STATES = ("needs_reference", "needs_confirmation")


def build_cmd(target, reference="", confirm_name="", backup_dir="", frozen=None):
    """Command line for lorri. Always --json. A repair is asked for only when a confirmation name is passed."""
    frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    base = [sys.executable, "--internal-run", "lorri"] if frozen else [sys.executable, str(LIB / "lorri.py")]
    cmd = base + [target, "--json"]
    if reference:
        cmd += ["--reference", reference]
    if confirm_name:
        cmd += ["--confirm-name", confirm_name]
    if backup_dir:
        cmd += ["--backup-dir", backup_dir]
    return cmd


def device_of(label):
    """The device path at the start of a drive-list entry ('/dev/sdb  (58.0G)  Model  [FREE]')."""
    return (label or "").split("  ")[0].strip()


def is_protected(label, tag_protected):
    return tag_protected in (label or "")


def confirm_matches(typed, device):
    """The device name typed again. Exact on Linux; Windows paths are not case sensitive (same rule as lorri itself)."""
    typed, device = (typed or "").strip(), (device or "").strip()
    if not typed or not device:
        return False
    return typed.lower() == device.lower() if IS_WINDOWS else typed == device


def repair_allowed(rep, typed, device, reference):
    """True only if the examination found a repairable disk, a reference image was chosen and the name was typed again."""
    return bool(rep) and rep.get("state") in REPAIR_STATES and bool(reference) and confirm_matches(typed, device)


def run(cmd, password=None):
    """Runs lorri (with sudo on Linux when needed) and returns (exit code, report dict). Never raises for a bad answer."""
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    kw = dict(capture_output=True, text=True, env=env)
    if IS_WINDOWS:
        kw["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        res = subprocess.run(cmd, stdin=subprocess.DEVNULL, **kw)
    elif hasattr(os, "geteuid") and os.geteuid() == 0:
        res = subprocess.run(cmd, stdin=subprocess.DEVNULL, **kw)
    elif password:
        res = subprocess.run(["sudo", "--preserve-env=PYTHONUNBUFFERED", "-S", "-p", ""] + cmd, input=password + "\n", **kw)
    else:
        res = subprocess.run(["sudo", "--preserve-env=PYTHONUNBUFFERED", "-n"] + cmd, stdin=subprocess.DEVNULL, **kw)
    try:
        rep = json.loads((res.stdout or "").strip().splitlines()[-1])
        if not isinstance(rep, dict):
            raise ValueError
    except Exception:
        rep = {"state": "refused", "reason": "no_answer", "written": False}
    return res.returncode, rep


def describe(rep, tr):
    """(text for the user, key used). tr(key, default) is the GUI translator."""
    st = rep.get("state", "refused")
    reason = rep.get("reason", "")
    key = REASON_KEYS.get(reason) if st == "refused" else None
    key = key or STATE_KEYS.get(st, "GUI_LORRI_S_REFUSED")
    text = tr(key, "")
    if "{" in text:
        text = text.format(backup=rep.get("backup", ""), reason=reason)
    if st in ("unrepairable", "refused") and reason:
        text += f"\n[{reason}]"          # the technical reason stays visible so a report from a user can be understood
    return text, key
