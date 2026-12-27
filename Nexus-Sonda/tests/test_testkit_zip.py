"""The Windows tester kit (testkit/windows/Nexus-Sonda-windows-testkit.zip) must match its sources.

It carries no executables, only files that live in the repository, so a stale zip is just a forgotten rebuild.
If this fails: run lanzadera.sh (it rebuilds the zip every time) or packaging/windows/make-testkit-zip.sh.
"""
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ZIP = ROOT / "testkit" / "windows" / "Nexus-Sonda-windows-testkit.zip"
# name inside the zip -> source in the repository (same table as packaging/windows/make-testkit-zip.sh)
MEMBERS = {
    "LICENSE": ROOT / "LICENSE",
    "PROBAR_TESTER.bat": ROOT / "testkit" / "windows" / "PROBAR_TESTER.bat",
    "TESTERS_WINDOWS.md": ROOT / "testkit" / "windows" / "TESTERS_WINDOWS.md",
    "VERSION": ROOT / "VERSION",
    "probar_windows.ps1": ROOT / "testkit" / "windows" / "probar_windows.ps1",
    "summarize.py": ROOT / "testkit" / "summarize.py",
}
HINT = "rebuild it with lanzadera.sh (or packaging/windows/make-testkit-zip.sh)"


def test_the_zip_exists():
    assert ZIP.is_file(), f"{ZIP.relative_to(ROOT)} is missing: {HINT}"


def test_the_zip_has_exactly_the_expected_files_and_no_executables():
    with zipfile.ZipFile(ZIP) as z:
        names = z.namelist()
    assert sorted(names) == sorted(MEMBERS), f"unexpected contents {sorted(names)}: {HINT}"
    assert not [n for n in names if n.lower().endswith((".exe", ".dll"))]


def _lf(data):
    # Windows checkouts may turn LF into CRLF (git autocrlf); the zip is built from the LF files. Content must match.
    return data.replace(b"\r\n", b"\n")


def test_every_file_in_the_zip_is_identical_to_its_source():
    with zipfile.ZipFile(ZIP) as z:
        stale = [name for name, src in MEMBERS.items() if _lf(z.read(name)) != _lf(src.read_bytes())]
    assert not stale, f"out of date: {stale}: {HINT}"
