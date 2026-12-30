"""The flashing tab passes the same verification mode to a flash and to an update."""
import re
from pathlib import Path

SRC = (Path(__file__).resolve().parent.parent / "gui" / "tab_flash.py").read_text(encoding="utf-8")


def test_update_follows_the_fast_verify_box():
    m = re.search(r"v_args = \((.*?)\) \+ \(extra_args or \[\]\)", SRC)
    assert m, "v_args line not found"
    cond = m.group(1)
    assert "fast_verify_var" in cond
    assert "--update" not in cond, "the update must not be excluded from fast verification"


def test_progress_message_matches_the_mode_for_updates():
    m = re.search(r"is_fast = (.*)\n", SRC)
    assert m and "--update" not in m.group(1)
