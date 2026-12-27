"""Generate the Windows version-resource files used by PyInstaller.

The version is read from the project's VERSION file, so the .exe metadata can never drift from
the release tag. Code-signing programmes (SignPath Foundation) require a fixed ProductName and a
ProductVersion that is identical in every binary of a release; both come from here.

Usage from nexus-sonda.spec:
    from make_version_info import write_version_files
    GUI_VER, CLI_VER = write_version_files(ROOT / "VERSION", ROOT / "build")
"""
from __future__ import annotations

import re
from pathlib import Path

PRODUCT_NAME = "nexus-sonda"  # the project name; SignPath requires ProductName == project name
COPYRIGHT = "Copyright (c) 2026 duck503 (Nexus Sonda) - MIT License"


def parse_version(text: str) -> tuple[str, tuple[int, int, int, int]]:
    """'0.5.0-rc3 | Iris Tribute' -> ('0.5.0-rc3', (0, 5, 0, 0)).

    Only the part before the first '|' is the version; the codename is ignored."""
    raw = text.split("|", 1)[0].strip()
    m = re.match(r"^v?(\d+)\.(\d+)\.(\d+)(?:[-+.]?([0-9A-Za-z.\-]+))?$", raw)
    if not m:
        raise ValueError(f"VERSION not understood: {text!r}")
    major, minor, patch = (int(m.group(i)) for i in (1, 2, 3))
    shown = raw[1:] if raw.startswith("v") else raw
    return shown, (major, minor, patch, 0)


def _render(shown: str, nums: tuple[int, int, int, int], description: str, original: str) -> str:
    dotted = ".".join(str(n) for n in nums)
    t = lambda k, v: f"        StringStruct({k!r}, {v!r}),"  # noqa: E731
    return "\n".join([
        "# UTF-8",
        "VSVersionInfo(",
        "  ffi=FixedFileInfo(",
        f"    filevers={nums!r},",
        f"    prodvers={nums!r},",
        "    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),",
        "  kids=[",
        "    StringFileInfo([StringTable('040904B0', [",
        t("FileDescription", description),
        t("FileVersion", dotted),
        t("InternalName", Path(original).stem),
        t("LegalCopyright", COPYRIGHT),
        t("OriginalFilename", original),
        t("ProductName", PRODUCT_NAME),
        f"        StringStruct('ProductVersion', {shown!r})])]),",
        "    VarFileInfo([VarStruct('Translation', [1033, 1200])])",
        "  ])",
        "",
    ])


def write_version_files(version_file: Path, out_dir: Path) -> tuple[Path, Path]:
    """Write version_gui.txt and version_cli.txt into out_dir and return their paths."""
    shown, nums = parse_version(Path(version_file).read_text(encoding="utf-8"))
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    gui = out_dir / "version_gui.txt"
    cli = out_dir / "version_cli.txt"
    gui.write_text(_render(shown, nums, PRODUCT_NAME, "nexus-sonda.exe"), encoding="utf-8", newline="\n")
    cli.write_text(_render(shown, nums, PRODUCT_NAME + " (command line)", "nexus-sonda-cli.exe"),
                   encoding="utf-8", newline="\n")
    return gui, cli


if __name__ == "__main__":  # quick manual check: python make_version_info.py ../../VERSION /tmp/out
    import sys
    g, c = write_version_files(Path(sys.argv[1]), Path(sys.argv[2]))
    print(g)
    print(c)
