#!/usr/bin/env python3
"""Avisos de licencias: el texto de la AFL-3.0 se distribuye, PSXCore esta atribuido y cada paquete del Portable esta listado."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIC = ROOT / "share" / "licenses"
# PORTADA.md is the cover page and it always travels with the project. README.md exists only in the working
# copy: tools/despegar.sh generates the published README.md from PORTADA.md, so CI does not have it.
FRONT_PAGES = [f for f in ("PORTADA.md", "README.md") if (ROOT / f).exists()]
NOTICES = (LIC / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")


def test_the_afl_text_referred_to_by_the_psxcore_license_is_shipped():
    assert "AFL-3.0" in (LIC / "PSXCore-LICENSE.txt").read_text(encoding="utf-8")
    t = (LIC / "AFL-3.0.txt").read_text(encoding="utf-8")
    assert t.lstrip().startswith("Academic Free License") and "Grant of Copyright License" in t and "3.0" in t[:80]


def test_psxcore_is_attributed_to_its_author_under_the_afl():
    for needle in ("PSXCore", "Danny Nunez", "dnunezx", "AFL-3.0", "PSXCore-LICENSE.txt", "AFL-3.0.txt"):
        assert needle in NOTICES, needle


def test_every_package_pinned_in_the_portable_lock_is_listed():
    names = []
    for ln in (ROOT / "packaging" / "linux" / "portable-python.lock").read_text(encoding="utf-8").splitlines():
        if ln.startswith("https://"):
            fname = ln.rsplit("/", 1)[-1].split("#")[0]
            names.append(re.sub(r"\.(conda|tar\.bz2)$", "", fname).rsplit("-", 2)[0])
    assert len(names) > 15
    missing = [n for n in names if n not in NOTICES]
    assert not missing, f"add them to share/licenses/THIRD_PARTY_NOTICES.md: {missing}"


def test_windows_runtime_components_are_listed():
    for needle in ("Python", "Tcl/Tk", "PyInstaller", "certifi", "MPL-2.0"):
        assert needle in NOTICES, needle


def test_the_licenses_folder_stays_flat_because_the_packaging_copies_it_with_a_plain_cp():
    assert [p.name for p in LIC.iterdir() if p.is_dir()] == []


def test_readme_and_portada_point_to_the_notices():
    for f in FRONT_PAGES:
        assert "share/licenses/THIRD_PARTY_NOTICES.md" in (ROOT / f).read_text(encoding="utf-8"), f


def test_the_copyright_holder_of_nexus_sonda_is_the_same_everywhere():
    holder = "duck503 and Nexus Sonda contributors"
    assert holder in (ROOT / "LICENSE").read_text(encoding="utf-8")
    for f in FRONT_PAGES:
        t = (ROOT / f).read_text(encoding="utf-8")
        assert f"Copyright (C) 2026 {holder}" in t, f
        assert "Nexus Sonda Contributors" not in t, f


def test_readme_says_psxcore_is_afl_and_nexus_sonda_is_mit():
    t = (ROOT / FRONT_PAGES[0]).read_text(encoding="utf-8")
    assert "MIT License" in t and "Academic Free License v3.0" in t
    assert "share/licenses/AFL-3.0.txt" in t and "share/licenses/PSXCore-LICENSE.txt" in t


def test_the_readme_does_not_claim_an_official_endorsement_by_the_author_of_psbbn_nexus():
    for f in FRONT_PAGES:
        t = (ROOT / f).read_text(encoding="utf-8")
        assert "official project endorsement" not in t, f
        assert "only as pre-releases" not in t, f


def test_vizor_retrogames_is_credited_for_the_cross_platform_inspiration():
    for f in FRONT_PAGES:
        t = (ROOT / f).read_text(encoding="utf-8")
        assert "ViZoR RetroGames" in t and "cross-platform" in t.split("ViZoR RetroGames", 1)[1][:400], f
