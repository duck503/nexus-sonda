# -*- mode: python ; coding: utf-8 -*-
import os
import sys
from pathlib import Path
try:
    import certifi
    _CERT_DATAS = [(certifi.where(), "certifi")]
except Exception:
    _CERT_DATAS = []

ROOT = Path(SPECPATH).resolve().parent.parent

# Windows version resource (ProductName / ProductVersion), generated from VERSION so the
# metadata always matches the release. Required by code-signing policies.
sys.path.insert(0, str(Path(SPECPATH).resolve()))
from make_version_info import write_version_files
VERSION_GUI, VERSION_CLI = write_version_files(ROOT / "VERSION", ROOT / "build")
ico_path = ROOT / "share" / "icons" / "nexus-sonda.ico"
png_path = ROOT / "share" / "icons" / "nexus-sonda-icon.png"

if not ico_path.is_file() and png_path.is_file():
    try:
        from PIL import Image
        Image.open(png_path).save(ico_path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (32, 32), (16, 16)])
    except Exception:
        pass

def _tree(src, dst):
    """Data files of a folder, WITHOUT __pycache__/*.pyc: those embed the build machine's
    absolute paths (including the user name) and the modules are already inside the executable."""
    src = Path(src)
    out = []
    for p in sorted(src.rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and p.suffix not in (".pyc", ".pyo"):
            out.append((str(p), str(Path(dst) / p.parent.relative_to(src))))
    return out


datas = [(str(ROOT / "VERSION"), ".")]
datas += _tree(ROOT / "share", "share")
datas += _tree(ROOT / "lib", "lib")
datas += _tree(ROOT / "gui", "gui")
datas += _CERT_DATAS

hiddenimports = [
    "ssr",
    "ssr.rawdev",
    "ssr.mbr",
    "ssr.exfat",
    "ssr.disks",
    "ssr.platform_win",
    "ssr.platform_posix",
    "iris",
    "lorri",
    "worker_safety",
    "lorri_runner",
    "lorri_panel",
    "goldendisk",
    "dtr",
    "dryrun",
    "icon_sizes",
    "nexus_target",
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
    "flash_errors",
    "card_actions",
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
    version=str(VERSION_GUI),
)

# Console build for terminals (PowerShell/cmd): same code, but its output is
# attached to the console. nexus-sonda.exe (windowed) prints nothing unless its
# output is piped, so scripts and humans should use nexus-sonda-cli.exe.
exe_cli = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="nexus-sonda-cli",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    uac_admin=True,
    icon=str(ico_path) if ico_path.is_file() else None,
    version=str(VERSION_CLI),
)
