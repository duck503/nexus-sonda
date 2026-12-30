#!/usr/bin/env python3
"""Double click on a card = press its button, only once and skipping nothing."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "gui"))
from card_actions import OnceGuard, card_action  # noqa: E402


def test_each_card_maps_to_the_button_it_already_has():
    for cid in ("universal", "definitive", "renavi"):
        assert card_action(cid) == "download", cid
    assert card_action("custom") == "local"


def test_a_second_trigger_inside_the_window_is_dropped_and_one_after_it_passes():
    t = [100.0]
    g = OnceGuard(window=1.5, clock=lambda: t[0])
    assert g.allow() is True
    t[0] += 0.2
    assert g.allow() is False            # a triple click arrives as another double click
    t[0] += 0.5
    assert g.allow() is False
    t[0] += 1.0                          # the window has already passed since the first trigger
    assert g.allow() is True


def _handler():
    t = (ROOT / "gui" / "tab_flash.py").read_text(encoding="utf-8")
    i = t.index("def _on_card_double(self, cid):")
    return t, t[i:t.index("    def _hover_flash_card", i)]


def test_the_cards_are_bound_to_the_double_click():
    t, _ = _handler()
    assert re.search(r'w\.bind\("<Double-Button-1>", lambda e, c=cid: self\._on_card_double\(c\)\)', t)
    assert "self._dbl_guard = OnceGuard()" in t


def test_the_double_click_only_presses_the_existing_button_after_the_safety_checks():
    _, h = _handler()
    assert h.index('getattr(self, "busy", False)') < h.index("self._dbl_guard.allow()") < h.index("btn.cmd()")
    assert "btn.state[\"enabled\"]" in h
    # It opens no flow of its own: it does not write, does not format and does not call the engine
    for forbidden in ("popen_elevated", "_run_flash_worker", "subprocess", "--flash", "--update", "ask_inline"):
        assert forbidden not in h, forbidden


def _extras():
    return (ROOT / "gui" / "tab_extras.py").read_text(encoding="utf-8")


def test_each_extras_card_double_click_runs_the_function_of_its_own_button():
    t = _extras()
    # the button and the card's double click call the same function
    assert 'self.run_notrash, bg="#059669"' in t and "(card, row, left, t_lbl, d_lbl), self.run_notrash)" in t
    assert 'self.run_psxcore_setup, bg="#2563eb"' in t and "(card2, row2, left2, t_lbl2, d_lbl2), self.run_psxcore_setup)" in t
    assert "self._dbl_guard = OnceGuard()" in t


def test_the_extras_double_click_checks_busy_and_the_guard_before_acting_and_does_nothing_else():
    t = _extras()
    i = t.index("def _on_extra_double(self, action):")
    h = t[i:t.index("    def _paint_extra_card", i)]
    assert h.index('getattr(self, "busy", False)') < h.index("self._dbl_guard.allow()") < h.index("action()")
    for forbidden in ("subprocess", "write_bytes", "unlink", "rmtree", "popen_elevated"):
        assert forbidden not in h, forbidden
