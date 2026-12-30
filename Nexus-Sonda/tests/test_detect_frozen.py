"""--detect must write to the standard output of its own process when the executable is frozen
(on Windows, a child of a windowed exe does not inherit the redirected output and --detect came out empty)."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "bin" / "nexus-sonda.py"

_FROZEN = (
    "import sys, runpy\n"
    "sys.frozen = True\n"
    "sys.argv = ['nexus-sonda.py'] + sys.argv[1:]\n"
    "runpy.run_path(%r, run_name='__main__')\n" % str(CLI)
)


def _run(argv, frozen):
    cmd = [sys.executable, "-c", _FROZEN, *argv] if frozen else [sys.executable, str(CLI), *argv]
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60)


class TestDetectFrozen(unittest.TestCase):
    def test_detect_same_output_frozen_and_normal(self):
        with tempfile.TemporaryDirectory() as td:
            img = Path(td) / "t.img"
            img.write_bytes(b"\0" * (2 * 1024 * 1024))
            normal = _run(["--detect", str(img), "--json"], frozen=False)
            frozen = _run(["--detect", str(img), "--json"], frozen=True)
        self.assertEqual(normal.returncode, 0)
        self.assertEqual(frozen.returncode, 0)
        self.assertTrue(frozen.stdout.strip(), "la salida congelada esta vacia")
        self.assertEqual(frozen.stdout, normal.stdout.replace("\r\n", "\n"))

    def test_detect_frozen_missing_target_exit_code(self):
        r = _run(["--detect", "/no/existe/x.img"], frozen=True)
        self.assertEqual(r.returncode, 1)


if __name__ == "__main__":
    unittest.main()
