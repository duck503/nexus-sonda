#!/usr/bin/env python3
"""The three cover pages (English, Spanish, Portuguese) say the same thing.

English (PORTADA.md, published as README.md) is the reference. The translations may use other words, but they must keep the same
sections, links, commands, numbers and warnings, because a safety warning that differs in one language is a bug. tools/despegar.sh
publishes PORTADA.md as README.md, PORTADA.es.md as README.es.md and PORTADA.pt.md as README.pt.md.
"""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
EN = (ROOT / "PORTADA.md").read_text(encoding="utf-8")
TRANSLATIONS = {"es": "PORTADA.es.md", "pt": "PORTADA.pt.md"}
LANG_LINKS = {"README.md", "README.es.md", "README.pt.md"}


def _texts():
    return {code: (ROOT / name).read_text(encoding="utf-8") for code, name in TRANSLATIONS.items()}


def _links(t):
    found = re.findall(r'\]\(([^)\s]+)\)|(?:href|src)="([^"]+)"', t)
    return sorted(a or b for a, b in found if (a or b) not in LANG_LINKS)


def _headings(t):
    """Level and leading emoji of every heading (the words change with the language)."""
    out = []
    for m in re.finditer(r"(?m)^(#{1,4}) (\S+)", t):
        w = m.group(2)
        out.append((len(m.group(1)), "" if w[0].isalnum() else w))      # sub-headings have no emoji, only words
    return out


def _fences(t):
    blocks = re.findall(r"(?ms)^```(\w*)\n(.*?)^```", t)
    out = []
    for lang, body in blocks:
        if lang == "text":                       # the folder listing: keep only the paths (the descriptions are translated)
            out.append((lang, [ln.split()[0] for ln in body.splitlines() if ln.strip()]))
        else:                                    # commands: identical, except the trailing "# comment" that is translated
            out.append((lang, [re.sub(r"\s+#.*$", "", ln).rstrip() for ln in body.splitlines()]))
    return out


def _without_fences(t):
    return re.sub(r"(?ms)^```.*?^```", "", t)


def _numbers(t):
    t = _without_fences(t)
    t = re.sub(r'\]\([^)]*\)|(?:href|src)="[^"]*"|https?://\S+', "", t)       # links and urls carry their own digits
    t = "\n".join(ln for ln in t.splitlines() if not ln.startswith("> A ") and "README" not in ln)
    return sorted(re.findall(r"\d+(?:[.,]\d+)*", t))


def _inline_code(t):
    return sorted(re.findall(r"`([^`\n]+)`", _without_fences(t)))


@pytest.mark.parametrize("code", sorted(TRANSLATIONS))
class TestTranslationMatchesEnglish:
    def test_same_sections_in_the_same_order(self, code):
        assert _headings(_texts()[code]) == _headings(EN)

    def test_same_links(self, code):
        assert _links(_texts()[code]) == _links(EN)

    def test_same_commands(self, code):
        assert _fences(_texts()[code]) == _fences(EN)

    def test_same_code_terms(self, code):
        assert _inline_code(_texts()[code]) == _inline_code(EN)

    def test_same_numbers(self, code):
        assert _numbers(_texts()[code]) == _numbers(EN)

    def test_same_warnings(self, code):
        t = _texts()[code]
        for marker in ("> [!IMPORTANT]", "⚠️"):
            assert t.count(marker) == EN.count(marker), marker
        # the warnings must still point where the English ones point
        for needle in ("docs/WINDOWS.md", "../../issues/new/choose"):
            assert needle in t.split("[!IMPORTANT]", 1)[1][:900]

    def test_version_names_and_motto_are_not_translated(self, code):
        t = _texts()[code]
        for needle in ("*\"LOI Protocol\"*", "0.6.0-rc.1", "If I have learned anything today, it is because I have stood on the shoulders of Giants.",
                       "Copyright (C) 2026 duck503 and Nexus Sonda contributors", "MIT License", "Academic Free License v3.0", "ViZoR RetroGames"):
            assert needle in t, needle

    def test_language_line_and_reference_note(self, code):
        t = _texts()[code]
        others = {"es": ("README.md", "README.pt.md"), "pt": ("README.md", "README.es.md")}[code]
        head = t[: t.index("# 🚀")]
        for o in others:
            assert f'href="{o}"' in head, o
        assert "README.md" in head.split("</p>", 2)[2], "note that English is the reference"


def test_english_has_the_language_line():
    head = EN[: EN.index("# 🚀")]
    assert 'href="README.es.md"' in head and 'href="README.pt.md"' in head


def test_the_working_copies_match_the_cover_pages_when_present():
    for src, dst in (("PORTADA.md", "README.md"), ("PORTADA.es.md", "README.es.md"), ("PORTADA.pt.md", "README.pt.md")):
        if (ROOT / dst).exists():
            assert (ROOT / dst).read_text(encoding="utf-8") == (ROOT / src).read_text(encoding="utf-8"), dst
