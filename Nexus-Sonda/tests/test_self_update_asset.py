#!/usr/bin/env python3
"""La autoactualizacion ofrece el fichero de SU variante: quien usa el AppImage System no debe recibir el Portable (y al reves)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "gui"))
from config import pick_self_update_asset as pick  # noqa: E402

TAG = "v0.5.0"
PORT, SYS = f"Nexus-Sonda-{TAG}-Portable-x86_64.AppImage", f"Nexus-Sonda-{TAG}-System-x86_64.AppImage"
ZIP = f"Nexus-Sonda-{TAG}-windows-x86_64.zip"
ASSETS = [{"name": n} for n in (ZIP, PORT, SYS, "SHA256SUMS.txt")]


def test_system_user_gets_system_whatever_the_order_of_the_release():
    for assets in (ASSETS, list(reversed(ASSETS)), [a for a in ASSETS if a["name"] != ZIP]):
        assert pick(assets, TAG, False, f"/home/u/Downloads/Nexus-Sonda-v0.5.0-rc3-System-x86_64.AppImage") == SYS


def test_portable_user_gets_portable_whatever_the_order_of_the_release():
    for assets in (ASSETS, list(reversed(ASSETS))):
        assert pick(assets, TAG, False, "/opt/Nexus-Sonda-v0.5.0-rc3-Portable-x86_64.AppImage") == PORT


def test_unknown_variant_falls_back_to_system():
    for path in ("", "/home/u/nexus.AppImage"):
        assert pick(ASSETS, TAG, False, path) == SYS
        assert pick(list(reversed(ASSETS)), TAG, False, path) == SYS


def test_release_with_only_one_variant_offers_it_and_missing_assets_give_a_sensible_name():
    assert pick([{"name": PORT}], TAG, False, "/x/Nexus-Sonda-v0.5.0-rc3-System-x86_64.AppImage") == PORT
    assert pick([], TAG, False, "/x/Nexus-Sonda-v0.5.0-rc3-Portable-x86_64.AppImage") == f"Nexus-Sonda-{TAG}-Portable-x86_64.AppImage"
    assert pick(None, TAG, False, "") == SYS


def test_windows_keeps_finding_the_exe_or_the_zip_and_ignores_the_appimages():
    assert pick(ASSETS, TAG, True, "") == ZIP
    assert pick([{"name": PORT}, {"name": "nexus-sonda.exe"}], TAG, True, "") == "nexus-sonda.exe"
    assert pick([{"name": PORT}], TAG, True, "") == "nexus-sonda.exe"
