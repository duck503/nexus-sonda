"""The GUI, the CLI and the libraries must run on the minimum Python we declare (3.10).

Python 3.12 allows using inside an f-string the same quotes that close it (f"a{"b"}"); 3.10 and 3.11 do not, and the
program does not even start (SyntaxError). It was found in gui/app.py. This test looks for that case with the 3.12+ tokenizer."""
import io
import sys
import tokenize
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
DIRS = ("gui", "lib", "bin", "devkit")


def _quote(tok_string: str) -> str:
    s = tok_string.lstrip("rRbBuUfF")
    return s[:3] if s[:3] in ('"""', "'''") else s[:1]


def nested_same_quote(source: str):
    """Lines where text inside an f-string uses the same quotes as the f-string (only valid in 3.12+)."""
    bad, stack = [], []
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.FSTRING_START:
            q = _quote(tok.string)
            if stack and stack[-1] == q and len(q) == 1:
                bad.append(tok.start[0])
            stack.append(q)
        elif tok.type == tokenize.FSTRING_END:
            stack.pop()
        elif tok.type == tokenize.STRING and stack:
            q = _quote(tok.string)
            if q == stack[-1] and len(q) == 1:
                bad.append(tok.start[0])
    return bad


@pytest.mark.skipif(sys.version_info < (3, 12), reason="el tokenizador antiguo no separa los f-strings")
def test_no_python_312_only_fstrings_in_the_sources():
    found = {}
    for d in DIRS:
        for p in sorted((ROOT / d).rglob("*.py")):
            bad = nested_same_quote(p.read_text(encoding="utf-8"))
            if bad:
                found[str(p.relative_to(ROOT))] = bad
    assert not found, f"f-strings that need Python 3.12 (same quote nested): {found}"


@pytest.mark.skipif(sys.version_info < (3, 12), reason="el tokenizador antiguo no separa los f-strings")
def test_the_detector_catches_the_case_and_accepts_the_valid_ones():
    assert nested_same_quote('x = f"a{"b"}c"\n') == [1]
    assert nested_same_quote("x = f\"a{'b'}c\"\n") == []
    assert nested_same_quote('x = f"""a{"b"}c"""\n') == []
