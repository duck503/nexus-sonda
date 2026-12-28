#!/usr/bin/env python3
"""Fix Trash and PSXCore only act on a Nexus drive: never on the system drive or on a folder the user picks."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "gui"))
import nexus_target as nt  # noqa: E402

NEXUS = lambda root: ("nexus", "exfat")                 # label, filesystem
NOT_SYSTEM = lambda p: False
SAME = lambda p: Path(p)                                # the folder under test is its own volume root


def _drive(tmp_path, dirs=("POPS", "APPS", "CFG")):
    for d in dirs:
        (tmp_path / d).mkdir()
    return tmp_path


def _check(p, info=NEXUS, system=NOT_SYSTEM):
    return nt.check_target(p, info=info, system=system, root_of=SAME)


def test_a_real_nexus_drive_is_accepted(tmp_path):
    assert _check(_drive(tmp_path)) == (True, "")


def test_the_system_drive_is_refused_even_if_it_looks_like_nexus(tmp_path):
    assert _check(_drive(tmp_path), system=lambda p: True) == (False, "system")


def test_wrong_label_or_filesystem_is_refused(tmp_path):
    d = _drive(tmp_path)
    assert _check(d, info=lambda r: ("backup", "exfat")) == (False, "notnexus")
    assert _check(d, info=lambda r: ("nexus", "ntfs")) == (False, "notnexus")
    assert _check(d, info=lambda r: ("", "")) == (False, "notnexus")      # unknown: refuse


def test_a_volume_without_the_psbbn_folders_is_refused(tmp_path):
    assert _check(_drive(tmp_path, dirs=())) == (False, "notnexus")
    assert _check(_drive(tmp_path, dirs=("POPS",))) == (False, "notnexus")   # one folder is not enough
    (tmp_path / "Documents").mkdir()
    assert _check(tmp_path) == (False, "notnexus")


def test_folder_names_are_compared_without_case(tmp_path):
    assert _check(_drive(tmp_path, dirs=("pops", "Apps"))) == (True, "")     # exFAT does not care about case


def test_a_missing_folder_is_refused(tmp_path):
    assert _check(tmp_path / "nope") == (False, "notnexus")


def test_windows_system_drive_rule():
    assert nt.drive_is_system("C:\\Sonda\\POPS", "C:")
    assert nt.drive_is_system("c:\\", "C:\\")
    assert not nt.drive_is_system("E:\\", "C:")
    assert not nt.drive_is_system("relative\\path", "C:")


def test_the_root_of_this_computer_is_the_system_volume():
    assert nt.on_system_volume("/") is True or sys.platform == "win32"


def test_the_extras_tab_never_acts_on_an_unchecked_folder():
    src = (ROOT / "gui" / "tab_extras.py").read_text(encoding="utf-8")
    body = src.split("def _find_nexus_mount")[1].split("def run_psxcore_setup")[0]
    assert "find_nexus_volume()" in body
    assert "check_target(" in body and body.index("askdirectory") < body.index("check_target(")
    assert "volume_root(" in body                                              # acts on the drive root, not a subfolder
    assert src.count("self._find_nexus_mount(") == 2                           # both tools go through it
