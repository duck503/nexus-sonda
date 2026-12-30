"""La GUI, la CLI y las bibliotecas deben poder ejecutarse con el Python minimo que declaramos (3.10).

Python 3.12 permite usar dentro de un f-string las mismas comillas que lo cierran (f"a{"b"}"); 3.10 y 3.11 no, y el
programa ni arranca (SyntaxError). Se detecto en gui/app.py. Este test busca ese caso con el tokenizador de 3.12+."""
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
    """Lineas donde un texto dentro de un f-string usa las mismas comillas que el f-string (solo valido en 3.12+)."""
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
