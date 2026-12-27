"""The Windows version resource is generated from VERSION; keep that logic correct.

Code-signing programmes require a fixed product name and a product version that is identical in every
binary of a release, so these values must follow the VERSION file exactly.
"""
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "packaging" / "windows"))

import make_version_info as mvi  # noqa: E402


class ParseVersion(unittest.TestCase):
    def test_codename_is_ignored(self):
        self.assertEqual(mvi.parse_version("0.5.0-rc3 | Iris Tribute"), ("0.5.0-rc3", (0, 5, 0, 0)))

    def test_missing_space_before_pipe(self):
        self.assertEqual(mvi.parse_version("0.5.0-rc2| Iris Tribute")[0], "0.5.0-rc2")

    def test_plain_and_prefixed(self):
        self.assertEqual(mvi.parse_version("1.2.3"), ("1.2.3", (1, 2, 3, 0)))
        self.assertEqual(mvi.parse_version("v0.6.0-alpha.3 | X"), ("0.6.0-alpha.3", (0, 6, 0, 0)))

    def test_garbage_is_rejected(self):
        with self.assertRaises(ValueError):
            mvi.parse_version("not a version")


class WriteFiles(unittest.TestCase):
    def test_both_files_carry_the_same_product_data(self):
        with tempfile.TemporaryDirectory() as d:
            vf = Path(d) / "VERSION"
            vf.write_text("0.5.0-rc3 | Iris Tribute\n", encoding="utf-8")
            gui, cli = mvi.write_version_files(vf, Path(d) / "out")
            for f, original in ((gui, "nexus-sonda.exe"), (cli, "nexus-sonda-cli.exe")):
                text = f.read_text(encoding="utf-8")
                self.assertIn("StringStruct('ProductName', 'nexus-sonda')", text)
                self.assertIn("StringStruct('ProductVersion', '0.5.0-rc3')", text)
                self.assertIn(f"StringStruct('OriginalFilename', '{original}')", text)
                # the file must be a valid Python expression tree for PyInstaller's loader
                compile(text.split("\n", 1)[1], str(f), "eval")

    def test_the_real_version_file_is_understood(self):
        shown, nums = mvi.parse_version((ROOT / "VERSION").read_text(encoding="utf-8"))
        self.assertTrue(shown)
        self.assertEqual(len(nums), 4)


if __name__ == "__main__":
    unittest.main()
