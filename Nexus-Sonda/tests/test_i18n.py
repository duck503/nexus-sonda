#!/usr/bin/env python3
"""Consistencia de traducciones: mismas claves en en/es/pt, sin multilinea rota,
placeholders identicos y toda clave usada con tr() definida en los tres idiomas."""
import ast
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "gui"))
from config import load_lang  # noqa: E402

LANGS = ("en", "es", "pt")
PH = re.compile(r"\{[^}]*\}|%[sd]")


def tr_keys():
    keys = set()
    for f in (ROOT / "gui").glob("*.py"):
        for n in ast.walk(ast.parse(f.read_text("utf-8"))):
            if (isinstance(n, ast.Call) and n.args and isinstance(n.args[0], ast.Constant)
                    and isinstance(n.args[0].value, str)
                    and re.fullmatch(r"(GUI|MSG)_[A-Z0-9_]+", n.args[0].value)
                    and getattr(n.func, "attr", getattr(n.func, "id", "")) in ("tr", "tr_fn")):
                keys.add(n.args[0].value)
    return keys


class TestLang(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.L = {c: load_lang(c) for c in LANGS}

    def test_same_keys(self):
        base = set(self.L["en"])
        for c in ("es", "pt"):
            self.assertEqual(base - set(self.L[c]), set(), f"{c}: faltan claves")
            self.assertEqual(set(self.L[c]) - base, set(), f"{c}: claves extra")

    def test_no_broken_multiline_values(self):
        for c in LANGS:
            for n, line in enumerate((ROOT / "share/lang" / f"{c}.lang").read_text("utf-8").splitlines(), 1):
                if line.strip() and not line.startswith("#"):
                    self.assertRegex(line, r'^[A-Z][A-Z0-9_]*=".*"$', f"{c}.lang:{n} (valor multilinea o sin comillas)")

    def test_placeholders_match(self):
        for c in ("es", "pt"):
            for k, v in self.L["en"].items():
                self.assertEqual(sorted(PH.findall(v)), sorted(PH.findall(self.L[c][k])), f"{c}:{k}")

    def test_every_used_key_is_defined(self):
        for c in LANGS:
            self.assertEqual(sorted(tr_keys() - set(self.L[c])), [], f"{c}: claves usadas sin definir")


if __name__ == "__main__":
    unittest.main()
