#!/usr/bin/env python3
"""Pre-scaled icons for the window. Tk only scales images by dropping pixels, which looks jagged,
so the smooth sizes are made once (Lanczos) and shipped; the right one is chosen from the screen DPI."""
from pathlib import Path

SIDEBAR_SIZES = (56, 84, 112)    # 100 %, 150 %, 200 % of the 56 px design size
WINDOW_SIZES = (32, 64, 128)     # window / taskbar icon candidates
DESKTOP_SIZE = 256               # copy for the desktop menu / launcher (hicolor 256x256)


def pick_size(dpi, sizes=SIDEBAR_SIZES, base=56):
    """Size closest to base * dpi / 96 (the screen's scale)."""
    want = base * (dpi or 96) / 96.0
    return min(sizes, key=lambda s: (abs(s - want), -s))   # a tie takes the larger one


def icon_path(icon_dir, size):
    p = Path(icon_dir) / f"nexus-sonda-icon-{size}.png"
    return p if p.is_file() else None


def same_file(a, b):
    """True when both files exist and have identical bytes (not just a newer date)."""
    try:
        a, b = Path(a), Path(b)
        return a.stat().st_size == b.stat().st_size and a.read_bytes() == b.read_bytes()
    except OSError:
        return False
