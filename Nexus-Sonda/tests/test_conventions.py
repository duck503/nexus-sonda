#!/usr/bin/env python3
"""Project conventions that must not drift: English in code comments and docstrings, one place for the motto, one Fix Trash path."""
import ast
import io
import re
import tempfile
import tokenize
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CODE_DIRS = ("bin", "gui", "lib", "tests", "devkit", "packaging")
ACCENTED = re.compile(r"[áéíóúñ¿¡]")
EGG_FILES = ("bin/nexus-sonda", "gui/launcher.py", "lib/goldendisk.py", "lib/iris.py", "lib/lorri.py")
NO_EGG_FILES = ("bin/nexus-sonda.py", "lib/ssr/__init__.py")
MOTTO = "If I have learned anything today, it is because I have stood on the shoulders of Giants."


def _py_files():
    for d in CODE_DIRS:
        for p in sorted((ROOT / d).rglob("*.py")):
            if "__pycache__" not in p.parts:
                yield p


def test_comments_and_docstrings_are_in_english():
    """Spanish and Portuguese live in share/lang and in the translated cover pages, not in the code."""
    bad = []
    for p in _py_files():
        src = p.read_text(encoding="utf-8")
        for t in tokenize.generate_tokens(io.StringIO(src).readline):
            if t.type == tokenize.COMMENT and ACCENTED.search(t.string):
                bad.append(f"{p.relative_to(ROOT)}:{t.start[0]}")
        for n in ast.walk(ast.parse(src)):
            if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body \
                    and isinstance(n.body[0], ast.Expr) and isinstance(getattr(n.body[0], "value", None), ast.Constant) \
                    and isinstance(n.body[0].value.value, str) and ACCENTED.search(n.body[0].value.value):
                bad.append(f"{p.relative_to(ROOT)}:{n.body[0].lineno} (docstring)")
    assert not bad, f"translate to English: {bad}"


def test_every_script_header_keeps_its_easter_egg_and_only_goldendisk_has_the_motto():
    for rel in EGG_FILES:
        line2 = (ROOT / rel).read_text(encoding="utf-8").splitlines()[1]
        assert line2.startswith("# [EASTER EGG - "), rel
        assert (MOTTO in line2) == (rel == "lib/goldendisk.py"), rel
    for rel in NO_EGG_FILES:                       # decided without one
        assert "EASTER EGG" not in (ROOT / rel).read_text(encoding="utf-8"), rel


def test_the_gui_cleans_trash_with_the_one_checked_path_on_every_system():
    """Fix Trash goes through the translated, Nexus-drive-checked Python code on Linux and Windows (not through lib/notrash.sh)."""
    src = (ROOT / "gui" / "tab_extras.py").read_text(encoding="utf-8")
    assert "NOTRASH_BIN" not in src and "notrash.sh" not in src
    assert "NOTRASH_BIN" not in (ROOT / "gui" / "config.py").read_text(encoding="utf-8")
    body = src.split("def run_notrash", 1)[1].split("def _find_nexus_mount", 1)[0]
    assert "_find_nexus_mount(" in body and "_clean_trash_tree(" in body and "self.tr(" in body


def _clean_trash_tree():
    tree = ast.parse((ROOT / "gui" / "tab_extras.py").read_text(encoding="utf-8"))
    ns = {"os": __import__("os"), "shutil": __import__("shutil"), "Path": Path}
    for n in tree.body:
        if isinstance(n, ast.Assign) and getattr(n.targets[0], "id", "") == "TRASH_NAMES":
            exec(compile(ast.Module([n], []), "tab_extras", "exec"), ns)
        if isinstance(n, ast.FunctionDef) and n.name == "_clean_trash_tree":
            exec(compile(ast.Module([n], []), "tab_extras", "exec"), ns)
    return ns["_clean_trash_tree"]


def test_clean_trash_tree_removes_only_junk_and_counts_it():
    clean = _clean_trash_tree()
    with tempfile.TemporaryDirectory() as d:
        d = Path(d)
        (d / "DVD").mkdir()
        (d / "DVD" / "game.iso").write_bytes(b"x")
        (d / "DVD" / "._game.iso").write_bytes(b"x")
        (d / ".Trash-1000" / "files").mkdir(parents=True)
        (d / "System Volume Information").mkdir()
        (d / "Thumbs.db").write_bytes(b"x")
        (d / "CFG").mkdir()
        (d / "CFG" / "keep.cfg").write_bytes(b"x")
        assert clean(d) == 4
        left = sorted(p.relative_to(d).as_posix() for p in d.rglob("*"))
        assert left == ["CFG", "CFG/keep.cfg", "DVD", "DVD/game.iso"]


def test_cli_self_elevation_keeps_sonda_variables_by_name():
    """sudo-rs ignores `sudo -E`; the wrapper must name the SONDA_* variables it needs."""
    src = (ROOT / "bin" / "nexus-sonda.py").read_text(encoding="utf-8")
    assert '"-E"' not in src
    for var in ("SONDA_TMPDIR", "SONDA_FLUSH_MIB", "SONDA_FINAL_CHECK", "SONDA_VERIFY_REOPEN"):
        assert var in src.split("def _elevate_if_needed")[1].split("def interactive_menu")[0]


def test_flash_failure_logs_the_real_exception():
    """The generic exit-4 message must be preceded by a [WRITE-ERR] line with the underlying error."""
    src = (ROOT / "lib" / "goldendisk.py").read_text(encoding="utf-8")
    assert src.index("[WRITE-ERR]") < src.index('emit_err(4, f"dd_write_failed:{ex}"')
