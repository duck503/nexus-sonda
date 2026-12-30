#!/usr/bin/env python3
import os
from pathlib import Path

import sys as _sys
if getattr(_sys, "frozen", False) and hasattr(_sys, "_MEIPASS"):
    ROOT_DIR = Path(_sys._MEIPASS).resolve()
    GUI_DIR = ROOT_DIR / "gui"
else:
    GUI_DIR = Path(__file__).resolve().parent
    ROOT_DIR = GUI_DIR.parent
SONDA_PY = ROOT_DIR / "bin" / "nexus-sonda.py"
FETCH_BIN = ROOT_DIR / "lib" / "fetch_release.py"
LANG_DIR = ROOT_DIR / "share" / "lang"
ICON_FILE = (ROOT_DIR / "share/icons/nexus-sonda-icon.png") if (ROOT_DIR / "share/icons/nexus-sonda-icon.png").exists() else (ROOT_DIR / "nexus-sonda.png")

EXEC_DIR = Path(os.environ["APPIMAGE"]).resolve().parent if os.environ.get("APPIMAGE") else ROOT_DIR
PORTABLE_DIR = EXEC_DIR / "sonda-portable-data"
IS_PORTABLE = False

THEMES = {
    "dark": {
        "bg": "#0f172a", "side": "#090d16", "card": "#1e293b", "card_hover": "#263349",
        "sel": "#1d4ed8", "border": "#334155", "fg": "#f8fafc", "muted": "#94a3b8",
        "btn": "#2563eb", "btn_hover": "#1d4ed8", "btn_fg": "#ffffff", "trough": "#0b1120"
    },
    "light": {
        "bg": "#f1f5f9", "side": "#e2e8f0", "card": "#ffffff", "card_hover": "#f8fafc",
        "sel": "#dbeafe", "border": "#94a3b8", "fg": "#0f172a", "muted": "#475569",
        "btn": "#0284c7", "btn_hover": "#0369a1", "btn_fg": "#ffffff", "trough": "#cbd5e1"
    },
}

# ── Compensation for Windows' native DPI ───────────────────────────────────
# Tk scales fonts (points) with the system DPI, but pixel dimensions (PillButton, padx/pady,
# widths) are not. On Windows with the screen at 125 %/150 % that throws the Small/Medium/Large
# profiles off compared with Linux. Every pixel dimension goes through px().
# If the process is NOT DPI-aware, Windows returns 96 -> factor 1.0 (nothing to compensate).

_DPI_CFG: dict = {}


def set_dpi_cfg(cfg: dict) -> None:
    """Register the app cfg so that px()/dpi_factor() honour DPI_FACTOR without passing it every time."""
    global _DPI_CFG
    _DPI_CFG = cfg if isinstance(cfg, dict) else {}


def _is_windows() -> bool:
    return os.name == "nt"


def _read_win_dpi(hwnd=None) -> int:
    """DPI that Windows reports to this process (0 if it cannot be read). Not cached: it can change."""
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    user32.GetDpiForWindow.argtypes = [wintypes.HWND]
    user32.GetDpiForWindow.restype = wintypes.UINT
    dpi = 0
    try:
        dpi = int(user32.GetDpiForWindow(hwnd)) if hwnd else 0   # Windows 10 1607+
    except (AttributeError, OSError):
        dpi = 0
    if dpi <= 0:
        try:
            dpi = int(user32.GetDpiForSystem())                  # Windows 10 1607+
        except (AttributeError, OSError):
            dpi = 0
    if dpi <= 0:                                                 # Windows 8.1 / 7
        hdc = user32.GetDC(0)
        try:
            dpi = int(ctypes.windll.gdi32.GetDeviceCaps(hdc, 88))  # LOGPIXELSX
        finally:
            user32.ReleaseDC(0, hdc)
    return dpi


def dpi_factor(cfg: dict | None = None, hwnd=None) -> float:
    """Native DPI factor (1.0 = 96 DPI). Linux/macOS always 1.0.
    cfg["DPI_FACTOR"]: "auto" (default), "off" or a number (e.g. "1.25") to force it."""
    cfg = _DPI_CFG if cfg is None else cfg
    mode = str(cfg.get("DPI_FACTOR", "auto")).strip().lower()
    if mode in ("off", "false", "no", "0"):
        return 1.0
    if mode not in ("auto", ""):
        try:
            return min(4.0, max(0.5, float(mode)))
        except ValueError:
            pass
    if not _is_windows():
        return 1.0
    try:
        dpi = _read_win_dpi(hwnd)
    except Exception:
        return 1.0
    return min(4.0, max(0.75, dpi / 96.0)) if dpi >= 48 else 1.0


def ui_adjust(cfg: dict | None = None) -> float:
    """Fine adjustment of font/widget size. UI_ADJUST=auto|<number> in settings.conf.
    Default 1.0 on every platform; the Windows/Linux difference is already in the tables of app.py."""
    cfg = _DPI_CFG if cfg is None else cfg
    v = str(cfg.get("UI_ADJUST", "auto")).strip().lower()
    if v in ("auto", ""):
        return 1.0
    try:
        return min(1.5, max(0.6, float(v)))
    except ValueError:
        return 1.0


def px(value, cfg: dict | None = None, hwnd=None) -> int:
    """Logical pixels (as on Linux at 96 DPI) -> physical pixels on this screen."""
    return max(1, int(round(float(value) * dpi_factor(cfg, hwnd))))


TAG_FREE = "[FREE]"            # marcador interno de unidad elegible
TAG_PROTECTED = "[OS PROTECTED]"  # internal marker for a system drive

def get_paths():
    if IS_PORTABLE:
        return {
            "cfg": PORTABLE_DIR / "config",
            "img": PORTABLE_DIR / "images",
            "lin": PORTABLE_DIR / "orbit-linux",
            "lun": PORTABLE_DIR / "orbit-luna",
        }
    home = Path.home()
    return {
        "cfg": (Path(os.environ.get("APPDATA", home)) / "nexus-sonda") if os.name == "nt" else (home / ".config" / "nexus-sonda"),
        "img": (Path(os.environ.get("LOCALAPPDATA", home)) / "nexus-sonda" / "images") if os.name == "nt" else (home / ".cache" / "nexus-sonda" / "images"),
        "lin": home / ".local" / "bin",
        "lun": home / ".local" / "share" / "nexus-sonda" / "orbit-luna",
    }

def set_portable_mode(enabled: bool):
    global IS_PORTABLE
    IS_PORTABLE = enabled
    if enabled:
        PORTABLE_DIR.mkdir(parents=True, exist_ok=True)
        for d in ("config", "images", "orbit-linux", "orbit-luna"):
            (PORTABLE_DIR / d).mkdir(exist_ok=True)

def load_lang(code: str) -> dict:
    d = {}
    f = LANG_DIR / f"{code}.lang"
    if not f.exists():
        f = LANG_DIR / "en.lang"
    if f.exists():
        for line in f.read_text("utf-8", errors="ignore").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                d[k.strip()] = v.strip().strip("\"'")
    return d

def load_cfg() -> dict:
    cfg_dir = get_paths()["cfg"]
    cfg_dir.mkdir(parents=True, exist_ok=True)
    cfg_file = cfg_dir / "settings.conf"
    sys_l = os.environ.get("LANG", "").split("_")[0].split(".")[0].lower()
    if not sys_l and os.name == "nt":
        try:
            import ctypes
            prim = ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF
            sys_l = {0x0A: "es", 0x16: "pt"}.get(prim, "en")
        except Exception:
            sys_l = "en"
    sys_l = sys_l or "en"
    cfg = {"THEME": "dark", "UI_SCALE": "medium",
        "AUTO_UPDATE_CHECK": "false", "DPI_FACTOR": "auto", "LANG": sys_l if sys_l in ("en", "es", "pt") else "en"}
    if cfg_file.exists():
        for line in cfg_file.read_text(encoding="utf-8", errors="ignore").splitlines():
            if "=" in line and not line.strip().startswith("#"):
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip().strip("\"'")
    return cfg

def save_cfg(cfg: dict):
    cfg_dir = get_paths()["cfg"]
    cfg_dir.mkdir(parents=True, exist_ok=True)
    (cfg_dir / "settings.conf").write_text("\n".join(f"{k}={v}" for k, v in cfg.items()) + "\n", encoding="utf-8")

def duck_say(msg: str) -> str:
    bar = "-" * (len(msg) + 4)
    Y, W, B, R = "\033[93m", "\033[97m", "\033[94m", "\033[0m"
    return (
        f" {bar}\n < {msg} >\n {bar}\n"
        f"{W}   .    .      *       .    _\n"
        f"          *      .        (   )   *\n"
        f"     * .  * {Y}__  {W}  *  . *   `-'  \n"
        f"{Y}        ___/ o)>\n"
        f"{Y}        \\ <_. )\n"
        f"{B} ~   ~  ~{Y}`---'{B}~ ~ ~ ~ ~ ~  ~{R}\n"
    )


def pick_self_update_asset(assets, tag, windows, appimage_path=""):
    """Release file offered by self-update. On Linux it follows the variant in use (System or Portable), taken from the
    name of the running AppImage; if unknown, System. On Windows, the first .exe or .zip of the release."""
    names = [str(a.get("name", "")) for a in (assets or [])]
    if windows:
        return next((n for n in names if n.lower().endswith((".exe", ".zip"))), "") or "nexus-sonda.exe"
    want = "Portable" if "-Portable-" in (Path(appimage_path).name if appimage_path else "") else "System"
    apps = [n for n in names if n.endswith(".AppImage")]
    return next((n for n in apps if f"-{want}-" in n), apps[0] if apps else "") or f"Nexus-Sonda-{tag}-{want}-x86_64.AppImage"


def ver_key(v_str):
    """Sort key of a version: stable ones rank above their pre-releases (0.5.0 > 0.5.0-rc3) and pre-releases are
    ordered by kind (alpha < beta < rc) and by number, also with two digits (rc.10 > rc.9)."""
    import re
    v = str(v_str).strip().lstrip("vV")
    base, _, pre = v.partition("-")
    nums = tuple(int(x) for x in re.findall(r"\d+", base)) or (0,)
    if not pre:
        return (nums, 1, ())
    return (nums, 0, (re.sub(r"[\d.]+", "", pre).lower(), tuple(int(x) for x in re.findall(r"\d+", pre))))


def best_self_update(rels, current_version):
    """Release offered by self-update, or None. A stable version only gets offers of stable versions; whoever runs a
    pre-release (alpha, beta, rc) also sees pre-releases. A release marked as pre-release on GitHub counts as one."""
    cur_pre = "-" in str(current_version).strip().lstrip("vV")

    def is_pre(r):
        return bool(r.get("prerelease")) or "-" in str(r.get("tag_name") or "").strip().lstrip("vV")

    offered = [r for r in (rels or []) if isinstance(r, dict) and r.get("tag_name") and (cur_pre or not is_pre(r))]
    best = max(offered, key=lambda r: ver_key(r["tag_name"]), default=None)
    return best if best and ver_key(best["tag_name"]) > ver_key(current_version) else None
