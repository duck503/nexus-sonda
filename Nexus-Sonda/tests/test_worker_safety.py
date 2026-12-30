"""gui/worker_safety.py: background threads must never leave the window stuck. No Tk needed."""
import os
import re
import sys
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "gui"))
import worker_safety as ws  # noqa: E402


class FakeWindow:
    """Runs `after` callbacks immediately (or refuses them, like a destroyed window)."""
    def __init__(self, broken=False):
        self.broken = broken
    def after(self, ms, fn):
        if self.broken:
            raise RuntimeError("application has been destroyed")
        fn()


class TestRunSafely(unittest.TestCase):
    def test_result_is_returned(self):
        self.assertEqual(ws.run_safely(FakeWindow(), lambda a, b=0: a + b, 1, b=2), 3)

    def test_failure_is_reported_once_and_does_not_escape(self):
        seen, logs = [], []
        def boom(): raise ValueError("bad json")
        self.assertIsNone(ws.run_safely(FakeWindow(), boom, log=logs.append, on_error=seen.append))
        self.assertEqual(seen, ["bad json"])
        self.assertTrue(any("bad json" in l for l in logs))

    def test_system_exit_is_also_caught(self):
        seen = []
        ws.run_safely(FakeWindow(), lambda: sys.exit(3), on_error=seen.append)
        self.assertEqual(len(seen), 1)

    def test_destroyed_window_does_not_raise(self):
        def boom(): raise OSError("x")
        ws.run_safely(FakeWindow(broken=True), boom, on_error=lambda m: self.fail("window is gone"))

    def test_error_in_the_error_handler_is_not_fatal_to_log(self):
        def boom(): raise OSError("x")
        ws.run_safely(FakeWindow(), boom, log=lambda m: 1 / 0, on_error=lambda m: None)


class TestReadJsonOr(unittest.TestCase):
    def test_empty_damaged_and_missing_files_give_the_default(self):
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            for name, body in (("empty.json", ""), ("bad.json", "{oops")):
                p = os.path.join(d, name); open(p, "w").write(body)
                self.assertEqual(ws.read_json_or(p, {"x": 1}), {"x": 1})
            self.assertEqual(ws.read_json_or(os.path.join(d, "none.json"), []), [])
            p = os.path.join(d, "ok.json"); open(p, "w").write('{"a": 2}')
            self.assertEqual(ws.read_json_or(p, {}), {"a": 2})

    def test_the_flash_page_uses_it_for_profiles(self):
        src = (ROOT / "gui" / "tab_flash.py").read_text(encoding="utf-8")
        self.assertIn("read_json_or(pf", src)
        self.assertNotIn("json.loads(pf.read_text())", src)


class TestAskInMain(unittest.TestCase):
    def _worker(self, win, fn, **kw):
        out = {}
        t = threading.Thread(target=lambda: out.setdefault("v", ws.ask_in_main(win, fn, **kw)))
        t.start(); t.join(5)
        self.assertFalse(t.is_alive(), "the worker is stuck waiting")
        return out["v"]

    def test_answer_comes_back(self):
        self.assertEqual(self._worker(FakeWindow(), lambda: "yes"), "yes")

    def test_dialog_that_raises_releases_the_worker(self):
        self.assertEqual(self._worker(FakeWindow(), lambda: 1 / 0, default="dflt"), "dflt")

    def test_window_that_refuses_releases_the_worker(self):
        self.assertEqual(self._worker(FakeWindow(broken=True), lambda: "x", default="dflt"), "dflt")

    def test_callback_never_run_is_bounded_by_timeout(self):
        class Silent:
            def after(self, ms, fn): pass
        self.assertEqual(self._worker(Silent(), lambda: "x", default="dflt", timeout=0.2), "dflt")

    def test_from_the_main_thread_it_just_calls(self):
        self.assertEqual(ws.ask_in_main(FakeWindow(), lambda: 7), 7)


class TestCrashLog(unittest.TestCase):
    def test_log_is_created_and_receives_worker_failures(self):
        import tempfile, faulthandler
        old_hook = threading.excepthook
        with tempfile.TemporaryDirectory() as d:
            try:
                path = ws.enable_crash_log(d)
                self.assertTrue(path and os.path.isfile(path))
                ws.run_safely(FakeWindow(), lambda: 1 / 0)
                ws._crash_file.flush()
                self.assertIn("ZeroDivisionError", Path(path).read_text(encoding="utf-8"))
            finally:
                faulthandler.disable(); ws._crash_file.close(); ws._crash_file = None
                threading.excepthook = old_hook

    def test_unusable_directory_is_not_fatal(self):
        self.assertIsNone(ws.enable_crash_log(os.path.join(__file__, "nope")))


class TestWiring(unittest.TestCase):
    """Source-level guards: the unbounded waits must not come back."""
    def test_no_unbounded_event_waits_in_gui(self):
        for f in ("workers.py", "tab_flash.py"):
            src = (ROOT / "gui" / f).read_text(encoding="utf-8")
            self.assertNotRegex(src, r"\bev\.wait\(\)", f)

    def test_module_is_in_the_windows_spec(self):
        self.assertIn('"worker_safety"', (ROOT / "packaging/windows/nexus-sonda.spec").read_text(encoding="utf-8"))

    def test_new_language_keys_exist_in_all_languages(self):
        keys = ["GUI_CLOSE_WRITING_T", "GUI_CLOSE_WRITING", "GUI_WORKER_ERR_T", "GUI_WORKER_ERR_STATUS", "GUI_WORKER_ERR_WROTE", "GUI_WORKER_ERR_SAFE", "GUI_CLOSE_BUSY_T", "GUI_CLOSE_BUSY"]
        for lg in ("en", "es", "pt"):
            txt = (ROOT / "share/lang" / f"{lg}.lang").read_text(encoding="utf-8")
            for k in keys:
                self.assertRegex(txt, rf'(?m)^{k}=".+"$', f"{lg}:{k}")
        self.assertIn("{err}", (ROOT / "share/lang/en.lang").read_text(encoding="utf-8"))

    def test_writing_blocks_close_and_busy_asks(self):
        src = (ROOT / "gui/app.py").read_text(encoding="utf-8")
        body = src.split("def _request_close", 1)[1].split("def _check_sys_deps", 1)[0]
        self.assertRegex(body, r"if self\.writing:\s+messagebox\.showinfo\(.*\n\s+return")
        self.assertIn("askyesno", body)


if __name__ == "__main__":
    unittest.main()
