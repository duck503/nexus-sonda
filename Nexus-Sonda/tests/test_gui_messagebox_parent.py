#!/usr/bin/env python3
"""Every message box of the GUI is attached to the main window (parent=), so it opens over it, is modal to it and cannot
end up hidden behind it or on another screen. Checked on the source, so it also covers dialogs that are hard to trigger."""
import ast
from pathlib import Path

GUI = Path(__file__).resolve().parent.parent / "gui"


def _calls():
    for f in sorted(GUI.glob("*.py")):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for n in ast.walk(tree):
            if (isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name)
                    and n.func.value.id == "messagebox" and n.func.attr.startswith(("show", "ask"))):
                yield f.name, n


def test_there_are_message_boxes_to_check():
    assert sum(1 for _ in _calls()) > 40


def test_every_message_box_has_a_parent():
    missing = [f"{name}:{n.lineno}" for name, n in _calls() if not any(k.arg == "parent" for k in n.keywords)]
    assert not missing, f"message boxes without parent=: {missing}"


def test_the_helpers_that_show_boxes_accept_the_parent():
    t = (GUI / "workers.py").read_text(encoding="utf-8")
    assert "def open_terminal(cmd_list, env=None, dev_mode=False, log_fn=None, parent=None)" in t
    assert "def check_disk_fit(img: str, dev: str, parent=None) -> bool:" in t
    f = (GUI / "tab_flash.py").read_text(encoding="utf-8")
    assert f.count("_check_fit(img, dev, parent=self.app)") == 2
