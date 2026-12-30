"""A damaged profile or template must stop a clean flash BEFORE the drive is touched (lib/goldendisk.py)."""
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))
import goldendisk as gd  # noqa: E402


class TestCheckInputsReadable(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.old = gd.PROFILES_DIR
        gd.PROFILES_DIR = self.dir

    def tearDown(self):
        gd.PROFILES_DIR = self.old
        self.tmp.cleanup()

    def _run(self, prof, tpl=""):
        buf = io.StringIO()
        with redirect_stdout(buf):
            try:
                gd._check_inputs_readable(prof, tpl, "json")
                return None, {}
            except SystemExit as e:
                return e.code, json.loads(buf.getvalue())

    def test_good_profile_and_template_pass(self):
        (self.dir / "nexus.json").write_text('{"repo": "x", "data_partition": {"label": "N", "folders": ["A"], "cluster_bytes": 32768}}', encoding="utf-8")
        (self.dir / "tpl.json").write_text('{"exfat": {"label": "T", "folders": ["B"]}}', encoding="utf-8")
        self.assertEqual(self._run("nexus", str(self.dir / "tpl.json"))[0], None)

    def test_missing_profile_is_allowed_without_template(self):
        self.assertEqual(self._run("custom")[0], None)

    def test_damaged_profiles_are_refused(self):
        bad = ("", "{oops", "[1, 2]", "null", '{"data_partition": 5}', '{"data_partition": {"folders": "A"}}',
               '{"data_partition": {"cluster_bytes": "big"}}', '{"data_partition": {"cluster_bytes": 100}}')
        for body in bad:
            (self.dir / "nexus.json").write_text(body, encoding="utf-8")
            code, j = self._run("nexus")
            self.assertEqual(code, 3, body)
            self.assertEqual(j["error_code"], "profile_unreadable:nexus", body)
            self.assertIn("Nothing was written", j["message"])

    def test_missing_template_is_refused(self):
        code, j = self._run("custom", str(self.dir / "nope.json"))
        self.assertEqual((code, j["error_code"]), (3, "template_not_found:nope.json"))

    def test_damaged_templates_are_refused(self):
        for name, body in (("t1.json", ""), ("t2.json", "{oops"), ("t3.json", '{"exfat": {"cluster_bytes": "x"}}')):
            (self.dir / name).write_text(body, encoding="utf-8")
            code, j = self._run("custom", str(self.dir / name))
            self.assertEqual((code, j["error_code"]), (3, f"template_unreadable:{name}"), name)
        (self.dir / "t4.bin").write_bytes(b"\x00" * 64)             # not an exFAT volume
        self.assertEqual(self._run("custom", str(self.dir / "t4.bin"))[0], 3)

    def test_effective_profile_rule(self):
        self.assertEqual(gd._effective_profile("custom", "nexus"), "nexus")
        self.assertEqual(gd._effective_profile("auto", "definitive"), "definitive")
        self.assertEqual(gd._effective_profile("custom", "renavi"), "custom")
        self.assertEqual(gd._effective_profile("renavi", "nexus"), "renavi")

    def test_check_runs_before_any_write_in_main(self):
        src = (ROOT / "lib" / "goldendisk.py").read_text(encoding="utf-8")
        main = src.split("def main", 1)[1]
        self.assertLess(main.index("_check_inputs_readable("), main.index("open_raw_device(dev, write=True)"))

    def test_the_gui_only_translates_the_engine_error(self):
        """The protection lives in the engine (CLI and integrators get it); the GUI must not duplicate it."""
        gui = (ROOT / "gui" / "tab_flash.py").read_text(encoding="utf-8")
        self.assertNotIn("_check_inputs_readable", gui)
        for lg in ("en", "es", "pt"):
            txt = (ROOT / "share/lang" / f"{lg}.lang").read_text(encoding="utf-8")
            for k in ("GUI_ERR_PROFILE_BAD", "GUI_ERR_TEMPLATE_BAD"):
                self.assertRegex(txt, rf'(?m)^{k}=".+"$')


@unittest.skipUnless(sys.platform.startswith("linux") and hasattr(os, "geteuid") and os.geteuid() == 0 and shutil.which("losetup"),
                     "needs Linux, root and losetup")
class TestEndToEndOnLoopDevice(unittest.TestCase):
    def test_custom_flash_with_broken_nexus_profile_leaves_the_drive_untouched(self):
        from test_engine import make_dummy_apa_image
        with tempfile.TemporaryDirectory() as d:
            d = Path(d)
            tree = d / "tree"                       # private copy of the program with a damaged profile
            shutil.copytree(ROOT / "lib", tree / "lib", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copytree(ROOT / "share", tree / "share")
            (tree / "share" / "profiles" / "nexus.json").write_text("", encoding="utf-8")
            img = d / "nexus.img"
            make_dummy_apa_image(img, 64)
            disk = d / "disk.img"
            with open(disk, "wb") as f:
                f.truncate(128 * 1024 * 1024)
                f.write(b"")
            with open(disk, "r+b") as f:
                f.write(os.urandom(1024 * 1024))
            before = hashlib.sha256(disk.read_bytes()).hexdigest()
            loop = subprocess.check_output(["losetup", "-f", "--show", str(disk)], text=True).strip()
            try:
                r = subprocess.run([sys.executable, str(tree / "lib" / "goldendisk.py"), "--flash-custom", "--profile", "custom",
                                    "--img", str(img), "--dev", loop, "--confirm", "--json"], capture_output=True, text=True)
            finally:
                subprocess.run(["losetup", "-d", loop], check=False)
            self.assertEqual(r.returncode, 3, r.stdout + r.stderr)
            self.assertEqual(json.loads(r.stdout)["error_code"], "profile_unreadable:nexus")
            self.assertEqual(hashlib.sha256(disk.read_bytes()).hexdigest(), before, "the drive was modified")


if __name__ == "__main__":
    unittest.main()
