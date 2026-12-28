#!/usr/bin/env python3
"""The window icons are shipped pre-scaled (Tk's own subsample looks jagged) and picked by screen DPI."""
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "gui"))
import icon_sizes  # noqa: E402

ICONS = ROOT / "share" / "icons"


def _png_size(p):
    with open(p, "rb") as f:
        head = f.read(26)
    assert head[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", head[16:24]), head[25]


def test_every_size_is_shipped_with_its_exact_pixels():
    for n in set(icon_sizes.SIDEBAR_SIZES) | set(icon_sizes.WINDOW_SIZES) | {icon_sizes.DESKTOP_SIZE}:
        p = icon_sizes.icon_path(ICONS, n)
        assert p, f"missing nexus-sonda-icon-{n}.png"
        (w, h), color_type = _png_size(p)
        assert (w, h) == (n, n) and color_type == 6   # square, RGBA


def test_size_follows_the_screen_scale():
    assert icon_sizes.pick_size(96) == 56
    assert icon_sizes.pick_size(120) == 84     # 125 %
    assert icon_sizes.pick_size(144) == 84     # 150 %
    assert icon_sizes.pick_size(192) == 112    # 200 %
    assert icon_sizes.pick_size(None) == 56


def test_window_uses_the_helper_and_it_is_in_the_windows_build():
    assert "import icon_sizes" in (ROOT / "gui" / "app.py").read_text(encoding="utf-8")
    assert '"icon_sizes"' in (ROOT / "packaging" / "windows" / "nexus-sonda.spec").read_text(encoding="utf-8")


def test_same_file_compares_content_not_dates(tmp_path):
    a, b, c = tmp_path / "a", tmp_path / "b", tmp_path / "c"
    a.write_bytes(b"old logo"); b.write_bytes(b"new logo"); c.write_bytes(b"old logo")
    assert icon_sizes.same_file(a, c)
    assert not icon_sizes.same_file(a, b)           # same size, different bytes
    assert not icon_sizes.same_file(a, tmp_path / "missing")


def test_desktop_icon_is_refreshed_by_content():
    src = (ROOT / "gui" / "app.py").read_text(encoding="utf-8")
    assert "icon_sizes.same_file(" in src and "st_mtime" not in src.split("def _sync_desktop_icon")[1].split("def _build_ui")[0]
