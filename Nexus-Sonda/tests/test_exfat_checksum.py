#!/usr/bin/env python3
"""Regresion: los checksums de 16 bits de exFAT deben truncarse a UInt16 en cada paso.

Con el acarreo sin truncar, ~7 % de los formateos dejaban un registro de carpeta con
checksum erroneo (fsck.exfat: "the checksum of a file is wrong").
"""
import random
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))

from ssr import exfat  # noqa: E402

FOLDERS = ["DVD", "CD", "POPS", "VCD", "ART", "ART/PSBBN", "ART/SCROLL", "APPS", "CFG", "CHT", "THM", "VMC"]


def ref_entry_checksum(data: bytes) -> int:
    c = 0
    for i, b in enumerate(data):
        if i in (2, 3):
            continue
        c = (((c << 15) | (c >> 1)) + b) & 0xFFFF
    return c


def ref_name_hash(name: str) -> int:
    h = 0
    for b in name.upper().encode("utf-16le"):
        h = (((h << 15) | (h >> 1)) + b) & 0xFFFF
    return h


class _Rec:
    def __init__(self):
        self.w, self.pos = {}, 0

    def seek(self, o):
        self.pos = o

    def write_aligned(self, b):
        self.w[self.pos] = bytes(b)

    def flush(self):
        pass


class _FileDev:
    def __init__(self, f):
        self.f = f

    def seek(self, o):
        self.f.seek(o)

    def write_aligned(self, b):
        self.f.write(bytes(b))

    def flush(self):
        self.f.flush()


class TestExfatChecksum(unittest.TestCase):
    def test_entry_checksum_matches_spec_on_random_data(self):
        rnd = random.Random(2026)
        for _ in range(3000):
            data = bytes(rnd.randrange(256) for _ in range(rnd.choice((64, 96, 128))))
            self.assertEqual(exfat._exfat_entry_checksum(data), ref_entry_checksum(data))

    def test_entry_checksum_forces_the_carry_case(self):
        # caso concreto en el que el calculo antiguo daba 0x1989 y la especificacion 0x0989:
        # la suma desborda 16 bits en un paso intermedio y el acarreo se colaba en la rotacion
        data = bytes.fromhex("8502000069da1cf6ba66d3f8b6d4b100a9ea0e755a5c2e8210242a08e7078f7f")
        self.assertEqual(ref_entry_checksum(data), 0x0989)
        self.assertEqual(exfat._exfat_entry_checksum(data), 0x0989)

    def test_name_hash_matches_spec(self):
        rnd = random.Random(5)
        names = FOLDERS + ["".join(chr(rnd.randrange(0x20, 0x2FF)) for _ in range(rnd.randrange(1, 15))) for _ in range(500)]
        for n in names:
            self.assertEqual(exfat._exfat_name_hash(n), ref_name_hash(n), n)

    def test_every_directory_record_written_has_a_valid_checksum(self):
        rnd = random.Random(11)
        original = exfat._dos_timestamp
        try:
            for _ in range(300):
                ts = (46 << 25) | (12 << 21) | (20 << 16) | (rnd.randrange(24) << 11) | (rnd.randrange(60) << 5) | rnd.randrange(30)
                exfat._dos_timestamp = lambda ts=ts: ts
                dev = _Rec()
                exfat.format_exfat_partition(dev, 0, 4 * 1024 * 1024 * 2, folders=FOLDERS, cluster_bytes=32768)
                for buf in dev.w.values():
                    if len(buf) != 32768:
                        continue
                    i = 0
                    while i < len(buf):
                        if buf[i] == 0x85:
                            n = buf[i + 1]
                            rec = buf[i:i + 32 * (n + 1)]
                            self.assertEqual(struct.unpack_from("<H", rec, 2)[0], ref_entry_checksum(rec))
                            i += 32 * (n + 1)
                        elif buf[i] == 0:
                            break
                        else:
                            i += 32
        finally:
            exfat._dos_timestamp = original

    @unittest.skipUnless(shutil.which("fsck.exfat"), "fsck.exfat (exfatprogs) no esta instalado")
    def test_fsck_exfat_accepts_the_formatted_image(self):
        rnd = random.Random(3)
        original = exfat._dos_timestamp
        try:
            for _ in range(8):
                ts = (46 << 25) | (12 << 21) | (20 << 16) | (rnd.randrange(24) << 11) | (rnd.randrange(60) << 5) | rnd.randrange(30)
                exfat._dos_timestamp = lambda ts=ts: ts
                with tempfile.NamedTemporaryFile() as t:
                    t.truncate(452019376 * 512)   # geometria real de la particion 3 de un SSD de 240 GB
                    exfat.format_exfat_partition(_FileDev(t), 0, 452019376, folders=FOLDERS, cluster_bytes=32768)
                    r = subprocess.run(["fsck.exfat", "-n", t.name], capture_output=True, text=True)
                    self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        finally:
            exfat._dos_timestamp = original


if __name__ == "__main__":
    unittest.main()
