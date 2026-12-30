"""`--lorri` is reachable from the command line (normal and frozen executable) and forwards to lib/lorri.py unchanged.
Only regular files are used here: a disk target would ask for privileges."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "bin" / "nexus-sonda.py"
sys.path.insert(0, str(ROOT / "bin"))

_FROZEN = (
    "import sys, runpy\n"
    "sys.frozen = True\n"
    "sys.argv = ['nexus-sonda.py'] + sys.argv[1:]\n"
    "runpy.run_path(%r, run_name='__main__')\n" % str(CLI)
)


def _run(argv, frozen=False):
    cmd = [sys.executable, "-c", _FROZEN, *argv] if frozen else [sys.executable, str(CLI), *argv]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60)


class TestLorriCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.img = Path(self.tmp.name) / "zero.img"
        self.img.write_bytes(b"\0" * (2 * 1024 * 1024))

    def test_help_lists_lorri(self):
        r = _run(["--help"])
        self.assertEqual(r.returncode, 0)
        self.assertIn("--lorri", r.stdout)

    def test_image_is_looked_at_and_nothing_is_written(self):
        before = self.img.read_bytes()
        r = _run(["--lorri", str(self.img), "--json"])
        self.assertEqual(r.returncode, 0, r.stderr)
        rep = json.loads(r.stdout)
        self.assertEqual(rep["state"], "unrepairable")
        self.assertFalse(rep["written"])
        self.assertEqual(self.img.read_bytes(), before)

    def test_frozen_gives_the_same_output_as_normal(self):
        normal = _run(["--lorri", str(self.img), "--json"])
        frozen = _run(["--lorri", str(self.img), "--json"], frozen=True)
        self.assertEqual(frozen.returncode, normal.returncode)
        self.assertTrue(frozen.stdout.strip(), "frozen output is empty")
        self.assertEqual(json.loads(frozen.stdout), json.loads(normal.stdout))

    def test_option_order_does_not_matter(self):
        a = _run(["--lorri", str(self.img), "--json"])
        b = _run(["--json", "--lorri", str(self.img)])
        self.assertEqual(json.loads(a.stdout), json.loads(b.stdout))

    def test_images_cannot_be_repaired_from_the_cli(self):
        r = _run(["--lorri", str(self.img), "--confirm-name", str(self.img), "--json"])
        self.assertEqual(r.returncode, 6)
        self.assertEqual(json.loads(r.stdout)["reason"], "images_are_read_only_for_lorri")

    def test_frozen_keeps_the_exit_code(self):
        r = _run(["--lorri", str(self.img), "--confirm-name", str(self.img), "--json"], frozen=True)
        self.assertEqual(r.returncode, 6)
        self.assertEqual(json.loads(r.stdout)["reason"], "images_are_read_only_for_lorri")

    def test_internal_run_reaches_lorri_and_keeps_its_exit_code(self):
        r = _run(["--internal-run", "lorri", str(self.img), "--confirm-name", "x"])
        self.assertEqual(r.returncode, 6)

    def _load_cli(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("nexus_sonda_cli2", CLI)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def _main_with(self, mod, argv):
        from unittest import mock
        calls = []
        with mock.patch.object(sys, "argv", ["nexus-sonda.py", *argv]), \
             mock.patch.object(mod, "_elevate_if_needed", lambda: calls.append("elevate")), \
             mock.patch.object(mod, "_run_child", lambda cmd, **kw: 0):
            with self.assertRaises(SystemExit):
                mod.main()
        return calls

    def test_privileges_are_requested_for_a_disk_but_not_for_an_image(self):
        mod = self._load_cli()
        self.assertEqual(self._main_with(mod, ["--lorri", str(self.img)]), [])
        self.assertEqual(self._main_with(mod, ["--lorri", "/dev/does-not-exist-sdz"]), ["elevate"])

    def test_target_is_found_after_options_with_values(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("nexus_sonda_cli", CLI)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        t = mod._lorri_target
        self.assertEqual(t(["--reference", "ref.img", "/dev/sdb", "--json"]), "/dev/sdb")
        self.assertEqual(t(["/dev/sdb", "--confirm-name", "/dev/sdb"]), "/dev/sdb")
        self.assertEqual(t(["--json", "--backup-dir", "/x"]), "")


if __name__ == "__main__":
    unittest.main()
