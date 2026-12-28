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
NOTRASH_BIN = ROOT_DIR / "lib" / "notrash.sh"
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

# ── Compensación del DPI nativo de Windows ───────────────────────────────────
# Tk escala las fuentes (puntos) con el DPI del sistema, pero las dimensiones en píxeles
# (PillButton, padx/pady, anchos) no. En Windows con pantalla al 125 %/150 % eso descuadra los
# perfiles Pequeño/Mediano/Grande respecto a Linux. Pasa por px() toda dimensión en píxeles.
# Si el proceso NO es consciente del DPI, Windows devuelve 96 -> factor 1.0 (nada que compensar).

_DPI_CFG: dict = {}


def set_dpi_cfg(cfg: dict) -> None:
    """Registra la cfg de la app para que px()/dpi_factor() respeten DPI_FACTOR sin pasarla siempre."""
    global _DPI_CFG
    _DPI_CFG = cfg if isinstance(cfg, dict) else {}


def _is_windows() -> bool:
    return os.name == "nt"


def _read_win_dpi(hwnd=None) -> int:
    """DPI que Windows reporta a este proceso (0 si no se puede leer). Sin caché: puede cambiar."""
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
    """Factor DPI nativo (1.0 = 96 DPI). Linux/macOS siempre 1.0.
    cfg["DPI_FACTOR"]: "auto" (por defecto), "off" o un número (p. ej. "1.25") para forzarlo."""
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
    """Ajuste fino del tamano de fuentes/widgets. UI_ADJUST=auto|<numero> en settings.conf.
    Por defecto 1.0 en todas las plataformas; la diferencia Windows/Linux ya esta en las tablas de app.py."""
    cfg = _DPI_CFG if cfg is None else cfg
    v = str(cfg.get("UI_ADJUST", "auto")).strip().lower()
    if v in ("auto", ""):
        return 1.0
    try:
        return min(1.5, max(0.6, float(v)))
    except ValueError:
        return 1.0


def px(value, cfg: dict | None = None, hwnd=None) -> int:
    """Píxeles lógicos (como en Linux a 96 DPI) -> píxeles físicos en esta pantalla."""
    return max(1, int(round(float(value) * dpi_factor(cfg, hwnd))))


TAG_FREE = "[FREE]"            # marcador interno de unidad elegible
TAG_PROTECTED = "[OS PROTECTED]"  # marcador interno de unidad del sistema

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
    """Fichero de la release que ofrece la autoactualizacion. En Linux respeta la variante en uso (System o Portable), que sale del
    nombre del AppImage en ejecucion; si no se sabe, System. En Windows, el primer .exe o .zip de la release."""
    names = [str(a.get("name", "")) for a in (assets or [])]
    if windows:
        return next((n for n in names if n.lower().endswith((".exe", ".zip"))), "") or "nexus-sonda.exe"
    want = "Portable" if "-Portable-" in (Path(appimage_path).name if appimage_path else "") else "System"
    apps = [n for n in names if n.endswith(".AppImage")]
    return next((n for n in apps if f"-{want}-" in n), apps[0] if apps else "") or f"Nexus-Sonda-{tag}-{want}-x86_64.AppImage"


def ver_key(v_str):
    """Clave de orden de una version: las estables van por encima de sus preliminares (0.5.0 > 0.5.0-rc3) y las preliminares se
    ordenan por tipo (alpha < beta < rc) y por numero, tambien de dos cifras (rc.10 > rc.9)."""
    import re
    v = str(v_str).strip().lstrip("vV")
    base, _, pre = v.partition("-")
    nums = tuple(int(x) for x in re.findall(r"\d+", base)) or (0,)
    if not pre:
        return (nums, 1, ())
    return (nums, 0, (re.sub(r"[\d.]+", "", pre).lower(), tuple(int(x) for x in re.findall(r"\d+", pre))))


def best_self_update(rels, current_version):
    """Release que ofrece la autoactualizacion, o None. Una version estable solo recibe ofertas de versiones estables; quien usa una
    preliminar (alpha, beta, rc) ve tambien las preliminares. Una release marcada como preliminar en GitHub cuenta como tal."""
    cur_pre = "-" in str(current_version).strip().lstrip("vV")

    def is_pre(r):
        return bool(r.get("prerelease")) or "-" in str(r.get("tag_name") or "").strip().lstrip("vV")

    offered = [r for r in (rels or []) if isinstance(r, dict) and r.get("tag_name") and (cur_pre or not is_pre(r))]
    best = max(offered, key=lambda r: ver_key(r["tag_name"]), default=None)
    return best if best and ver_key(best["tag_name"]) > ver_key(current_version) else None
