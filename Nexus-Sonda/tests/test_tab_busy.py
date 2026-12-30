"""Python 3.13+ anade a TODOS los widgets de Tk un metodo llamado "busy". Las pestañas reenvian a la app lo que no
tienen (__getattr__ solo actua si el atributo no existe), asi que "self.busy" devolvia ese metodo: siempre verdadero.
Resultado: los cajones de Flasheo y Extras dejaban de responder (se detecto con Python 3.14 en Mint 27)."""
import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TABS = {"tab_flash.py": "FlashTab", "tab_extras.py": "ExtrasTab"}


def _class_node(fname, cname):
    tree = ast.parse((ROOT / "gui" / fname).read_text(encoding="utf-8"))
    return next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cname)


def test_every_tab_defines_busy_as_a_property_reading_the_app():
    for fname, cname in TABS.items():
        cls = _class_node(fname, cname)
        fn = next((n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "busy"), None)
        assert fn is not None, f"{cname} must define busy (Tk 3.13+ already has a method named busy)"
        assert any(getattr(d, "id", "") == "property" for d in fn.decorator_list), cname
        assert "self.app.busy" in ast.unparse(fn), cname


def test_the_app_still_sets_its_own_busy_flag():
    src = (ROOT / "gui" / "app.py").read_text(encoding="utf-8")
    assert "self.busy = False" in src and "self.busy = flag" in src


def test_with_tk_available_the_tab_busy_is_a_bool_not_the_tk_method():
    try:
        import tkinter as tk
        root = tk.Tk()
    except Exception:
        return   # sin Tk o sin pantalla (CI): lo anterior ya protege el codigo
    try:
        sys.path.insert(0, str(ROOT / "gui"))
        for fname, cname in TABS.items():
            mod = __import__(fname[:-3])
            cls = getattr(mod, cname)

            class FakeApp:
                busy = False

            tab = cls.__new__(cls)
            object.__setattr__(tab, "app", FakeApp())
            assert cls.busy.fget(tab) is False
            FakeApp.busy = True
            assert cls.busy.fget(tab) is True
    finally:
        root.destroy()
