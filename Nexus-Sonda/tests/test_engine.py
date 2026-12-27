#!/usr/bin/env python3
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LIB = ROOT / "lib"
sys.path.insert(0, str(LIB))

import dtr
import iris

def make_dummy_apa_image(path: Path, size_mb: int = 4, corrupt_csum: bool = False) -> None:
    total = size_mb * 1024 * 1024
    with open(path, "wb") as f:
        f.truncate(total)
        mbr = bytearray(512)
        mbr[510:512] = b"\x55\xaa"
        struct.pack_into("<B3sB3sII", mbr, 446, 0x00, b"\x00\x00\x00", 0x83, b"\x00\x00\x00", 2048, 2048)
        struct.pack_into("<B3sB3sII", mbr, 462, 0x00, b"\x00\x00\x00", 0x83, b"\x00\x00\x00", 4096, 2048)
        struct.pack_into("<B3sB3sII", mbr, 478, 0x00, b"\x00\x00\x00", 0x07, b"\x00\x00\x00", 6144, (total // 512) - 6144)
        f.seek(0)
        f.write(mbr)
        f.seek(4)
        f.write(b"APA\x00")

    iris.baliza_fix_checksum(str(path), "nexus")
    if corrupt_csum:
        with open(path, "r+b") as f:
            f.seek(0)
            f.write(b"\xff\xff\xff\xff")

class TestNexusSondaEngine(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="sonda_test_")
        self.tdir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_01_dtr_write_and_verify_strict_and_fast(self):
        src = self.tdir / "src.img"
        dst = self.tdir / "dst.img"
        size_bytes = 85 * 1024 * 1024
        src.write_bytes(os.urandom(size_bytes))
        with open(dst, "wb") as f:
            f.truncate(size_bytes)

        w_res = dtr.write_stream(str(src), str(dst), report_progress=False)
        self.assertEqual(w_res["written_bytes"], size_bytes)
        self.assertEqual(len(w_res["image_sha256"]), 64)

        v_fast = dtr.verify_written(str(src), str(dst), size_bytes, mode="fast", precomputed_img_sha=w_res["image_sha256"])
        self.assertTrue(v_fast["ok"])
        self.assertEqual(v_fast["disk_sha256"], "fast_verified")

        v_strict = dtr.verify_written(str(src), str(dst), size_bytes, mode="strict", precomputed_img_sha=w_res["image_sha256"])
        self.assertTrue(v_strict["ok"])
        self.assertEqual(v_strict["disk_sha256"], w_res["image_sha256"])

        with open(dst, "r+b") as f:
            f.seek(size_bytes - 1024)
            f.write(b"\x00" * 16)
        v_bad = dtr.verify_written(str(src), str(dst), size_bytes, mode="fast", precomputed_img_sha=w_res["image_sha256"])
        self.assertFalse(v_bad["ok"])

    def test_02_iris_inspect_and_checksum_repair_v2(self):
        img = self.tdir / "apa_dummy.img"
        make_dummy_apa_image(img, size_mb=4, corrupt_csum=True)

        bad_info = iris.inspect_target(str(img))
        self.assertEqual(bad_info.get("schema_version"), 2)
        self.assertEqual(bad_info.get("checksum_status"), "invalid")

        fix_res = iris.baliza_fix_checksum(str(img), "nexus")
        self.assertEqual(fix_res.get("schema_version"), 2)
        self.assertEqual(fix_res.get("status"), "ok")

        ok_info = iris.inspect_target(str(img))
        self.assertEqual(ok_info.get("checksum_status"), "valid")

        zpath = self.tdir / "apa_dummy.zip"
        with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.write(img, arcname="apa_dummy.img")
        z_info = iris.inspect_target(str(zpath))
        self.assertEqual(z_info.get("schema_version"), 2)
        self.assertEqual(z_info.get("profile"), "nexus")

    def test_03_goldendisk_cli_safety_and_json_v2(self):
        gd = LIB / "goldendisk.py"
        r_noconf = subprocess.run([sys.executable, str(gd), "--flash-clean", "--img", "/tmp/none.img", "--dev", "/dev/null", "--json"], capture_output=True, text=True)
        self.assertEqual(r_noconf.returncode, 2)
        j1 = json.loads(r_noconf.stdout)
        self.assertEqual(j1.get("schema_version"), 2)
        self.assertEqual(j1.get("status"), "error")

        r_badv = subprocess.run([sys.executable, str(gd), "--flash-clean", "--img", "/tmp/none.img", "--dev", "/dev/null", "--verify", "turbo", "--dry-run", "--json"], capture_output=True, text=True)
        self.assertEqual(r_badv.returncode, 2)
        self.assertEqual(json.loads(r_badv.stdout).get("schema_version"), 2)

        r_nodev = subprocess.run([sys.executable, str(gd), "--flash-clean", "--img", "/tmp/none.img", "--dev", "/dev/nonexistent_sonda_dev", "--dry-run", "--json"], capture_output=True, text=True)
        self.assertEqual(r_nodev.returncode, 3)
        j3 = json.loads(r_nodev.stdout)
        self.assertEqual(j3.get("schema_version"), 2)
        # On Windows a "/dev/..." path is not a device name at all, so it is rejected earlier (same exit code 3)
        expected = ("device_not_found", "not_a_whole_disk") if os.name == "nt" else ("device_not_found",)
        self.assertTrue(any(e in j3.get("error_code", "") for e in expected), j3.get("error_code"))

if __name__ == "__main__":
    unittest.main(verbosity=2)
