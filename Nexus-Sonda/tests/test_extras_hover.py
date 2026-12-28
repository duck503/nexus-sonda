#!/usr/bin/env python3
"""Extras cards highlight under the pointer like the flashing tab; the Nexus card text stays short."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = (ROOT / "gui" / "tab_extras.py").read_text(encoding="utf-8")


def test_both_extras_cards_get_the_hover_highlight():
    for key in ("notrash", "psxcore"):   # an active line, not a commented-out one
        assert re.search(r'^\s+self\._bind_card_hover\("%s"' % key, SRC, re.M), key
    assert '"<Enter>"' in SRC and '"<Leave>"' in SRC


def test_leaving_a_child_widget_does_not_switch_the_highlight_off():
    body = SRC.split("def _refresh_hover")[1].split("def _on_extra_double")[0]
    assert "winfo_containing" in body and 'str(card) + "."' in body   # '.!frame2' must not count as inside '.!frame'


def test_only_one_card_is_highlighted_and_a_dialog_does_not_leave_it_stuck():
    body = SRC.split("def _set_hover")[1].split("def _refresh_hover")[0]
    assert "k == key" in body                                            # every card is repainted: one on, the rest off
    assert '"<Enter>", lambda e, k=key: self._set_hover(k)' in SRC       # entering a card switches the others off
    assert '"<FocusIn>"' in SRC and "_refresh_hover" in SRC.split('"<FocusIn>"')[1].split("\n")[0]   # dialog closed: look again


def test_nexus_card_description_is_short_and_has_no_apa_seal():
    for lang in ("en", "es", "pt"):
        txt = (ROOT / "share" / "lang" / f"{lang}.lang").read_text(encoding="utf-8")
        desc = re.search(r'^GUI_CARD_UNIV_DESC="(.*)"$', txt, re.M).group(1)
        assert "APA" not in desc and "GitHub" not in desc and len(desc) < 70, (lang, desc)
