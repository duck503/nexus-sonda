#!/usr/bin/env python3
"""--dry-run: explica que escribiria; y los modulos nuevos van en la lista del ejecutable de Windows."""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import dryrun  # noqa: E402


def test_sizes_are_readable():
    assert dryrun.fmt_size(16842752 * 512) == "8.03 GiB"
    assert dryrun.fmt_size(5 * 1024 ** 2) == "5.0 MiB"


def test_an_update_summary_says_the_data_is_untouched():
    j = dryrun.update_summary(8_624_000_000, 16842752, 1936682416)
    assert j["destroys_existing_data"] is False and j["partition3_untouched"] is True
    assert j["will_write_bytes"] == 8_624_000_000 and j["partition3_start_sector"] == 16842752
    text = "\n".join(dryrun.update_text("/dev/sdX", 8_624_000_000, 16842752, 1936682416))
    assert "NOT touched" in text and "Do not use the drive until the update has finished" in text
    assert "/dev/sdX" in text and "16842752" in text


def test_a_flash_summary_says_it_destroys_the_data():
    assert dryrun.flash_summary(7 * 1024 ** 3) == {"destroys_existing_data": True, "image_bytes": 7 * 1024 ** 3}
    text = "\n".join(dryrun.flash_text("/dev/sdX", 7 * 1024 ** 3))
    assert "ERASE" in text and "All existing data" in text


def test_no_internal_checksum_offsets_or_ranges_are_exposed():
    # regla del proyecto: nada de offsets o rangos internos del checksum en textos ni en salidas
    blob = "\n".join(dryrun.update_text("/dev/sdX", 1, 2, 3) + dryrun.flash_text("/dev/sdX", 1)) + str(dryrun.update_summary(1, 2, 3))
    assert not re.search(r"offset|0x[0-9a-f]{3,}", blob, re.I)


def test_goldendisk_uses_the_summaries_in_its_dry_run():
    t = (ROOT / "lib" / "goldendisk.py").read_text(encoding="utf-8")
    assert "**dryrun.update_summary(upd_bytes, d_p3_s, d_p3_sz)" in t
    assert "**dryrun.flash_summary(img_bytes)" in t


def test_every_local_module_that_others_import_is_listed_for_the_windows_executable():
    spec = (ROOT / "packaging" / "windows" / "nexus-sonda.spec").read_text(encoding="utf-8")
    hidden = set(re.findall(r'"([^"]+)"', re.search(r"hiddenimports = \[(.*?)\]", spec, re.S).group(1)))
    files = list((ROOT / "gui").glob("*.py")) + list((ROOT / "lib").glob("*.py"))
    local = {p.stem for p in files}
    used = set()
    for f in files + list((ROOT / "bin").glob("*.py")):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Import):
                used |= {a.name.split(".")[0] for a in n.names}
            elif isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                used.add(n.module.split(".")[0])
    missing = sorted((used & local) - hidden)
    assert not missing, f"missing in hiddenimports of nexus-sonda.spec: {missing}"
