"""--diag no debe publicar el nombre de usuario (puntos de montaje y rutas de entorno)."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "lib")]

from ssr.diag import collect_diag, _redact_path   # noqa: E402


class TestDiagPrivacy(unittest.TestCase):
    def test_redact_path_cases(self):
        self.assertEqual(_redact_path("/media/ldamo/nexus"), "/media/<user>/nexus")
        self.assertEqual(_redact_path("/run/media/ana/SD CARD"), "/run/media/<user>/SD CARD")
        self.assertEqual(_redact_path("/home/pepe/Sonda/tmp"), "/home/<user>/Sonda/tmp")
        self.assertEqual(_redact_path("/Users/maria/x"), "/Users/<user>/x")
        self.assertEqual(_redact_path("/mnt/c/Users/luis/Desktop"), "/mnt/c/Users/<user>/Desktop")

    def test_redact_path_leaves_other_values_alone(self):
        self.assertEqual(_redact_path("E:\\"), "E:\\")
        self.assertEqual(_redact_path("/mnt/data"), "/mnt/data")
        self.assertEqual(_redact_path("/tmp/x"), "/tmp/x")
        self.assertEqual(_redact_path(""), "")
        self.assertIsNone(_redact_path(None))

    def test_collect_diag_redacts_mountpoints_and_tmpdir(self):
        with tempfile.TemporaryDirectory() as td:
            dev = Path(td) / "dev.img"
            dev.write_bytes(b"\0" * (4 * 1024 * 1024))
            fake = [{"path": str(dev), "model": "X", "serial": "SECRET123",
                     "mountpoints": ["/media/ldamo/nexus", "E:\\"]}]
            with mock.patch.dict(os.environ, {"SONDA_TMPDIR": "/home/ldamo/Sonda/tmp"}), \
                 mock.patch("ssr.diag.list_physical_disks", lambda include_system=False: fake):
                r = collect_diag(str(dev), 1, "t")
        text = str(r)
        self.assertNotIn("ldamo", text)
        self.assertNotIn("SECRET123", text)
        self.assertEqual(r["drive"]["mountpoints"], ["/media/<user>/nexus", "E:\\"])
        self.assertEqual(r["env"]["SONDA_TMPDIR"], "/home/<user>/Sonda/tmp")


if __name__ == "__main__":
    unittest.main()
