# -*- mode: python ; coding: utf-8 -*-
import os
from pathlib import Path
try:
    import certifi
    _CERT_DATAS = [(certifi.where(), "certifi")]
except Exception:
    _CERT_DATAS = []

ROOT = Path(SPECPATH).resolve().parent.parent
ico_path = ROOT / "share" / "icons" / "nexus-sonda.ico"
png_path = ROOT / "share" / "icons" / "nexus-sonda-icon.png"

if not ico_path.is_file() and png_path.is_file():
    try:
        from PIL import Image
        Image.open(png_path).save(ico_path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (32, 32), (16, 16)])
    except Exception:
        pass

datas = [
    (str(ROOT / "VERSION"), "."),
    (str(ROOT / "share"), "share"),
    (str(ROOT / "lib"), "lib"),
    (str(ROOT / "gui"), "gui"),
] + _CERT_DATAS

hiddenimports = [
    "ssr",
    "ssr.rawdev",
    "ssr.mbr",
    "ssr.exfat",
    "ssr.disks",
    "ssr.platform_win",
    "ssr.platform_posix",
    "iris",
    "goldendisk",
    "dtr",
    "fetch_release",
    "uuid",
    "runpy",
    "config",
    "app",
    "widgets",
    "workers",
    "tab_flash",
    "tab_extras",
    "tab_settings",
]

a = Analysis(
    [str(ROOT / "bin" / "nexus-sonda.py")],
    pathex=[str(ROOT), str(ROOT / "lib"), str(ROOT / "gui")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="nexus-sonda",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    uac_admin=True,
    icon=str(ico_path) if ico_path.is_file() else None,
)
