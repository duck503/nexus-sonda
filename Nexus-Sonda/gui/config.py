#!/usr/bin/env python3
import os
from pathlib import Path

GUI_DIR = Path(__file__).resolve().parent
ROOT_DIR = GUI_DIR.parent
SONDA_BIN = ROOT_DIR / "bin" / "nexus-sonda"
BALIZA_BIN = ROOT_DIR / "lib" / "iris.py"
OSDETECT_BIN = ROOT_DIR / "lib" / "osdetect.sh"
NOTRASH_BIN = ROOT_DIR / "lib" / "notrash.sh"
ART_BIN = ROOT_DIR / "lib" / "art.sh"
FETCH_BIN = ROOT_DIR / "lib" / "fetch_release.py"
LANG_DIR = ROOT_DIR / "share" / "lang"
ICON_FILE = (ROOT_DIR / "share/icons/nexus-sonda-icon.png") if (ROOT_DIR / "share/icons/nexus-sonda-icon.png").exists() else (ROOT_DIR / "nexus-sonda.png")

EXEC_DIR = Path(os.environ["APPIMAGE"]).resolve().parent if os.environ.get("APPIMAGE") else ROOT_DIR
PORTABLE_DIR = EXEC_DIR / "sonda-portable-data"
IS_PORTABLE = PORTABLE_DIR.is_dir()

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
        "cfg": home / ".config" / "nexus-sonda",
        "img": home / ".cache" / "nexus-sonda" / "images",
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
    sys_l = os.environ.get("LANG", "en").split("_")[0].split(".")[0].lower()
    cfg = {"THEME": "dark", "DEV_MODE": "false", "UI_SCALE": "medium",
        "AUTO_UPDATE_CHECK": "false", "LANG": sys_l if sys_l in ("en", "es", "pt") else "en"}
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

_p=get_paths()
CFG_DIR,CFG_FILE,CACHE_IMG_DIR,ORBIT_LIN_DIR,ORBIT_LUNA_DIR=_p["cfg"],_p["cfg"]/"settings.json",_p["img"],_p["lin"],_p["lun"]
