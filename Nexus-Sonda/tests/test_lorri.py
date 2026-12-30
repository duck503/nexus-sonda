"""lorri: guarda de discos del sistema, solo lectura por defecto y reparacion de la cabecera a cero.

Los discos son ficheros dispersos (sparse) con la forma medida el 29 de diciembre: MBR 1 y 2 fijos, particion 3 en
16842752 con una exFAT cuya longitud es "sectores totales - inicio".
"""
import hashlib
import os
import struct
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

import lorri  # noqa: E402
from ssr.exfat import _exfat_vbr_checksum  # noqa: E402

TOTAL = 16842752 + 400000            # ~8.6 GB, sparse

# These tests build multi-GB sparse images. NTFS does not make them sparse: each one is really filled with zeros (minutes and
# GBs per test on a Windows runner). Windows is covered by the lab tests on virtual disks and by the simulated tests below.
skip_win = unittest.skipIf(os.name == "nt", "multi-GB sparse images are not sparse on NTFS; covered by the lab tests on VHDs")


def apa_header(sector, nxt, prv, ident, length, nsub=0):
    h = bytearray(1024)
    h[4:8] = b"APA\x00"
    struct.pack_into("<II", h, 8, nxt, prv)
    h[16:16 + len(ident)] = ident.encode()
    struct.pack_into("<II", h, 64, sector, length)
    struct.pack_into("<HHI", h, 72, 1 if ident == "__mbr" else 0x100, 0, nsub)
    h[0:4] = struct.pack("<I", sum(struct.unpack("<255I", h[4:1024])) & 0xFFFFFFFF)
    return bytes(h)


CHAIN = (0x40000, 0x80000, 0x100000)       # inicio de las particiones que siguen a __mbr


def chain_headers(starts=CHAIN, last_len=0x40000):
    out = {}
    for i, st in enumerate(starts):
        nxt = starts[i + 1] if i + 1 < len(starts) else 0
        length = (nxt - st) if nxt else last_len
        out[st] = apa_header(st, nxt, starts[i - 1] if i else 0, "PART%d" % i, length)
    return out


def make_reference_sector0(total=33554432, prev=0xD80000):
    s = bytearray(512)
    s[4:8] = b"APA\x00"
    struct.pack_into("<II", s, 8, 0x40000, prev)
    s[16:23] = b"__mbr\x00\x00"
    struct.pack_into("<II", s, 64, 0, 0x40000)
    struct.pack_into("<HHI", s, 72, 1, 0, 0)
    s[48:60] = b"PS2 TEST HDR"
    s[440:444] = b"\xde\xad\xbe\xef"
    for n, (st, sz) in lorri.LAYOUT.items():
        struct.pack_into("<B3sB3sII", s, 446 + (n - 1) * 16, 0, b"\xfe\xff\xff", 0x17, b"\xfe\xff\xff", st, sz)
    struct.pack_into("<B3sB3sII", s, 446 + 32, 0, b"\xfe\xff\xff", 0x07, b"\xfe\xff\xff", lorri.P3_START, total - lorri.P3_START)
    s[510:512] = b"\x55\xaa"
    s[:4] = struct.pack("<I", sum(struct.unpack("<127I", s[4:512])) & 0xFFFFFFFF)
    return bytes(s)


def exfat_boot(length):
    b = bytearray(12 * 512)
    b[3:11] = b"EXFAT   "
    struct.pack_into("<Q", b, 72, length)
    b[108] = 9
    b[109] = 6
    c = _exfat_vbr_checksum(bytes(b[: 11 * 512]))
    b[11 * 512:] = struct.pack("<I", c) * 128
    return bytes(b)


def make_disk(path, total=TOTAL, zero_head=True, boot=True, length=None, chain=CHAIN, headers=None):
    with open(path, "wb") as f:
        f.truncate(total * 512)
        if not zero_head:
            f.write(make_reference_sector0(total, prev=chain[-1] if chain else 0))
        for st, h in (headers if headers is not None else chain_headers(chain) if chain else {}).items():
            f.seek(st * 512)
            f.write(h)
        if boot:
            f.seek(lorri.P3_START * 512)
            f.write(exfat_boot(total - lorri.P3_START if length is None else length))


def head4k(path):
    with open(path, "rb") as f:
        return f.read(4096)


def sha_all_but_sector0(path):
    """Hash de todo lo que puede importar fuera del sector 0: hasta 1 MiB y desde la particion 3 hasta el final."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        f.seek(512)
        h.update(f.read(1024 * 1024 - 512))
        f.seek(lorri.P3_START * 512)
        while True:
            c = f.read(1 << 24)
            if not c:
                break
            h.update(c)
    return h.hexdigest()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.disk = str(self.dir / "disk.img")
        self.ref = self.dir / "ref.img"
        self.ref.write_bytes(make_reference_sector0() + b"\0" * 512)
        self.addCleanup(self.tmp.cleanup)

    def run_lorri(self, **kw):
        kw.setdefault("allow_file", True)
        kw.setdefault("backup_dir", str(self.dir / "bk"))
        return lorri.plan_or_repair(self.disk, str(self.ref), **kw)


class TestGuard(Base):
    def test_os_disk_is_refused_before_reading_anything(self):
        opened = []
        with mock.patch.object(lorri, "open_raw_device", side_effect=lambda *a, **k: opened.append(a)), \
             mock.patch.object(lorri.subprocess, "check_output", return_value="disk 0\n"), \
             mock.patch.object(lorri.os.path, "isfile", return_value=False), \
             mock.patch.object(lorri.os.path, "realpath", return_value="/dev/fake"), \
             mock.patch.object(lorri.os.path, "exists", return_value=True):
            with self.assertRaises(lorri.LorriError) as cm:
                lorri.plan_or_repair("/dev/fake", str(self.ref), confirm_name="/dev/fake",
                                     guard=lambda p, **k: lorri.guard_target(p, protected=lambda d: (True, "os_protected:/dev/fake")))
        self.assertEqual(cm.exception.exit_code, lorri.EXIT_GUARD)
        self.assertEqual(opened, [], "no debe abrir el disco")

    @unittest.skipIf(os.name == "nt", "Linux branch of the guard (lsblk); the Windows branch is tested below")
    def test_guard_refuses_protected_even_if_everything_else_is_fine(self):
        with mock.patch.object(lorri.subprocess, "check_output", return_value="disk 0\n"), \
             mock.patch.object(lorri.os.path, "exists", return_value=True), \
             mock.patch.object(lorri.os.path, "isfile", return_value=False), \
             mock.patch.object(lorri.os.path, "realpath", return_value="/dev/sdz"):
            with self.assertRaises(lorri.LorriError):
                lorri.guard_target("/dev/sdz", protected=lambda d: (True, "os_mountpoint:/"))
            self.assertEqual(lorri.guard_target("/dev/sdz", protected=lambda d: (False, "")), "/dev/sdz")

    @unittest.skipIf(os.name == "nt", "Linux branch of the guard (lsblk); the Windows branch is tested below")
    def test_partition_and_read_only_are_refused(self):
        for out, frag in (("part 0\n", "not_a_whole_disk"), ("disk 1\n", "device_read_only")):
            with mock.patch.object(lorri.subprocess, "check_output", return_value=out), \
                 mock.patch.object(lorri.os.path, "exists", return_value=True), \
                 mock.patch.object(lorri.os.path, "isfile", return_value=False), \
                 mock.patch.object(lorri.os.path, "realpath", return_value="/dev/x"):
                with self.assertRaises(lorri.LorriError) as cm:
                    lorri.guard_target("/dev/x", protected=lambda d: (False, ""))
                self.assertIn(frag, cm.exception.code)

    def test_a_plain_file_is_not_a_disk_unless_allowed(self):
        Path(self.disk).write_bytes(bytes(4096))
        with self.assertRaises(lorri.LorriError):
            lorri.guard_target(self.disk)


@skip_win
class TestDiagnose(Base):
    def test_healthy_header_does_nothing(self):
        make_disk(self.disk, zero_head=False)
        before = head4k(self.disk)
        rep = self.run_lorri(confirm_name=self.disk)
        self.assertEqual(rep["state"], "ok")
        self.assertEqual(rep["edition"], "nexus")
        self.assertFalse(rep["written"])
        self.assertEqual(head4k(self.disk), before)

    def test_zero_head_is_repairable_but_only_looks_without_confirmation(self):
        make_disk(self.disk)
        rep = self.run_lorri()
        self.assertEqual(rep["state"], "needs_confirmation")
        self.assertFalse(rep["written"])
        self.assertFalse(any(head4k(self.disk)))
        self.assertFalse((self.dir / "bk").exists())

    def test_refusals_touch_nothing(self):
        cases = {
            "no exfat": dict(boot=False),
            "length differs": dict(length=1000),
        }
        for name, kw in cases.items():
            with self.subTest(name):
                make_disk(self.disk, **kw)
                rep = self.run_lorri(confirm_name=self.disk)
                self.assertEqual(rep["state"], "unrepairable")
                self.assertFalse(rep["written"])
                self.assertFalse(any(head4k(self.disk)))

    def test_head_with_garbage_is_not_touched(self):
        make_disk(self.disk)
        with open(self.disk, "r+b") as f:
            f.seek(100)
            f.write(b"\x01")
        rep = self.run_lorri(confirm_name=self.disk)
        self.assertEqual(rep["state"], "unrepairable")
        self.assertFalse(rep["written"])

    def test_valid_apa_with_bad_checksum_is_not_lorris_job(self):
        make_disk(self.disk, zero_head=False)
        with open(self.disk, "r+b") as f:
            f.write(b"\x00\x00\x00\x00")
        rep = self.run_lorri(confirm_name=self.disk)
        self.assertEqual(rep["state"], "not_for_lorri")
        self.assertFalse(rep["written"])

    def test_healthy_header_of_another_layout_says_so_and_is_not_touched(self):
        """Real case (29 Dec): Definitive and Renavi disks have a valid checksum but not the Nexus layout. The message must
        not say the header is bad, and nothing is written."""
        make_disk(self.disk, zero_head=False)
        with open(self.disk, "r+b") as f:
            hdr = bytearray(f.read(1024))
            struct.pack_into("<I", hdr, 446 + 12, 30146560)           # entry 1 of the MBR with another size (as a Definitive)
            struct.pack_into("<I", hdr, 0, lorri._apa_words_sum(bytes(hdr)))
            f.seek(0)
            f.write(hdr)
        with open(self.disk, "rb") as f:
            before = f.read(4096)
        rep = self.run_lorri(confirm_name=self.disk)
        self.assertEqual(rep["state"], "not_for_lorri")
        self.assertEqual(rep["reason"], "healthy_header_custom_profile")
        self.assertEqual(rep["edition"], "custom")
        self.assertNotIn("Nexus", rep["message"])
        self.assertFalse(rep["layout_is_nexus"])
        self.assertFalse(rep["written"])
        with open(self.disk, "rb") as f:
            self.assertEqual(f.read(4096), before)


@skip_win
class TestRepair(Base):
    def test_wrong_confirmation_writes_nothing(self):
        make_disk(self.disk)
        with self.assertRaises(lorri.LorriError):
            self.run_lorri(confirm_name="/dev/other")
        self.assertFalse(any(head4k(self.disk)))

    def test_repair_writes_only_sector0_backs_up_and_verifies(self):
        make_disk(self.disk)
        rest_before = sha_all_but_sector0(self.disk)
        rep = self.run_lorri(confirm_name=self.disk)
        self.assertEqual(rep["state"], "repaired", rep)
        self.assertEqual(sha_all_but_sector0(self.disk), rest_before, "nada fuera del sector 0 cambia")
        head = head4k(self.disk)
        self.assertFalse(any(head[512:]))
        info = lorri.iris.baliza_analyze_sec0(head[:512])
        self.assertEqual((info["profile"], info["checksum_status"]), ("nexus", "valid"))
        start, size, _t = lorri.read_mbr_partition3(head) if hasattr(lorri, "read_mbr_partition3") else (
            struct.unpack_from("<II", head, 446 + 32 + 8) + (0,))
        self.assertEqual((start, size), (lorri.P3_START, TOTAL - lorri.P3_START))
        bk = Path(rep["backup"])
        self.assertEqual(bk.stat().st_size, 4096)
        self.assertFalse(any(bk.read_bytes()))

    def test_the_backup_name_is_clean_for_windows_and_linux_paths(self):
        self.assertEqual(lorri._safe_name("\\\\.\\PhysicalDrive1"), "PhysicalDrive1")
        self.assertEqual(lorri._safe_name("/dev/sdb"), "dev_sdb")
        self.assertEqual(lorri._safe_name(""), "disk")
        make_disk(self.disk)
        rep = self.run_lorri(confirm_name=self.disk)
        self.assertTrue(Path(rep["backup"]).name.startswith("lorri-backup-"), rep["backup"])

    def test_the_confirmation_message_does_not_promise_512_bytes(self):
        make_disk(self.disk)
        rep = self.run_lorri()
        self.assertEqual(rep["state"], "needs_confirmation", rep)
        self.assertNotIn("512 bytes", rep["message"])
        self.assertIn("first sector", rep["message"])

    def test_repaired_disk_is_seen_as_healthy_afterwards(self):
        make_disk(self.disk)
        self.run_lorri(confirm_name=self.disk)
        self.assertEqual(self.run_lorri()["state"], "ok")

    def test_bad_reference_is_refused_without_writing(self):
        make_disk(self.disk)
        s = bytearray(make_reference_sector0())
        struct.pack_into("<II", s, 446 + 8, 4096, 100)           # otra distribucion
        self.ref.write_bytes(bytes(s) + b"\0" * 512)
        with self.assertRaises(lorri.LorriError):
            self.run_lorri(confirm_name=self.disk)
        self.assertFalse(any(head4k(self.disk)))

    def test_backup_failure_aborts_before_writing(self):
        make_disk(self.disk)
        blocker = self.dir / "bk"
        blocker.write_text("i am a file, not a folder")
        with self.assertRaises(Exception):
            self.run_lorri(confirm_name=self.disk)
        self.assertFalse(any(head4k(self.disk)))


@skip_win
class TestChain(Base):
    def test_valid_chain_is_walked_and_problems_are_named(self):
        make_disk(self.disk)
        with open(self.disk, "rb") as f:
            rd = lambda off, n: (f.seek(off), f.read(n))[1]
            parts, problems = lorri.walk_chain(rd, TOTAL, first=lorri.MBR_NEXT, expected_prev=0)
        self.assertEqual([p["sector"] for p in parts], list(CHAIN))
        self.assertEqual(problems, [])

    def test_prev_is_taken_from_the_disk_not_from_the_reference(self):
        # un juego instalado con otra herramienta mueve la ultima particion: la imagen de referencia trae otro "prev"
        chain = (0x40000, 0x80000, 0x100000, 0xF00000)
        make_disk(self.disk, chain=chain)
        rep = self.run_lorri(confirm_name=self.disk)
        self.assertEqual(rep["state"], "repaired", rep)
        self.assertEqual(rep["prev_written"], 0xF00000)
        self.assertEqual(rep["prev_in_reference"], 0xD80000)
        head = head4k(self.disk)
        self.assertEqual(struct.unpack_from("<I", head, 12)[0], 0xF00000)
        self.assertEqual(struct.unpack_from("<I", head, 8)[0], 0x40000)

    def test_a_broken_chain_is_refused_and_nothing_is_written(self):
        cases = {}
        h = chain_headers()
        bad = bytearray(h[0x80000]); bad[100] ^= 0xFF
        cases["checksum"] = ({**h, 0x80000: bytes(bad)}, "bad_checksum")
        h2 = chain_headers()
        cases["no first header"] = ({0x80000: h2[0x80000], 0x100000: h2[0x100000]}, "apa_chain_missing")
        h3 = chain_headers()
        cases["wrong prev"] = ({**h3, 0x100000: apa_header(0x100000, 0, 0x40000, "X", 0x40000)}, "prev_mismatch")
        h4 = chain_headers()
        cases["loop"] = ({**h4, 0x100000: apa_header(0x100000, 0x40000, 0x80000, "X", 0x40000)}, "next_goes_back")
        for name, (hd, frag) in cases.items():
            with self.subTest(name):
                make_disk(self.disk, headers=hd)
                rep = self.run_lorri(confirm_name=self.disk)
                self.assertEqual(rep["state"], "unrepairable", rep)
                self.assertIn(frag, rep["reason"])
                self.assertFalse(rep["written"])
                self.assertFalse(any(head4k(self.disk)))

    def test_the_chain_is_checked_again_after_writing(self):
        make_disk(self.disk)
        real_walk = lorri.walk_chain

        def walk(read_at, total, first=0, expected_prev=None, **k):
            parts, problems = real_walk(read_at, total, first=first, expected_prev=expected_prev, **k)
            return (parts, problems + ["prev_mismatch@0:forced"]) if first == 0 else (parts, problems)

        with mock.patch.object(lorri, "walk_chain", walk):
            rep = self.run_lorri(confirm_name=self.disk)
        self.assertEqual(rep["state"], "verification_failed", rep)
        self.assertIn(".bin", rep["message"])          # dice donde esta la copia

    def test_chain_reaching_the_exfat_is_refused(self):
        make_disk(self.disk, chain=(0x40000, lorri.P3_START - 0x20000))
        rep = self.run_lorri(confirm_name=self.disk)
        self.assertEqual(rep["state"], "unrepairable")
        self.assertIn("overlaps", rep["reason"])

    def test_a_gap_is_only_a_warning(self):
        h = chain_headers()
        h[0x40000] = apa_header(0x40000, 0x80000, 0, "PART0", 0x20000)      # length no llega a next
        make_disk(self.disk, headers=h)
        rep = self.run_lorri()
        self.assertEqual(rep["state"], "needs_confirmation", rep)


class TestStrictRules(unittest.TestCase):
    """Replica de apa_check_slice de hdl_dump; contrastada a mano con el hdl_dump real (compilado de ps2homebrew/hdl-dump)
    sobre 12 cadenas distintas: ninguna diferencia."""
    TOTAL = 8388608

    @staticmethod
    def hdr(start, length, nxt, prv, main=0, flags=0, nsub=0, subs=(), bad=False):
        h = bytearray(1024)
        h[4:8] = b"APA\x00"
        struct.pack_into("<II", h, 8, nxt, prv)
        struct.pack_into("<II", h, 64, start, length)
        struct.pack_into("<HHI", h, 72, 0x100, flags, nsub)
        struct.pack_into("<II", h, 88, main, 0)
        for k, (a, b) in enumerate(subs):
            struct.pack_into("<II", h, 512 + 8 * k, a, b)
        h[0:4] = struct.pack("<I", (sum(struct.unpack("<255I", h[4:1024])) + (1 if bad else 0)) & 0xFFFFFFFF)
        return bytes(h)

    def rules(self, headers):
        rd = lambda off, n: (headers.get(off // 512, b"\0" * 1024) + b"\0" * 4096)[:n]
        parts, _ = lorri.walk_chain(rd, self.TOTAL, first=0)
        return lorri.strict_rules(parts, self.TOTAL)

    def test_valid_chain_has_no_violations(self):
        h = self.hdr
        self.assertEqual(self.rules({0: h(0, 0x40000, 0x40000, 0x100000), 0x40000: h(0x40000, 0x40000, 0x100000, 0),
                                     0x100000: h(0x100000, 0x100000, 0, 0x40000)}), [])

    def test_each_rule_is_reported(self):
        h = self.hdr
        cases = {
            "size_not_multiple": ({0: h(0, 0x40000, 0x40000, 0x40000), 0x40000: h(0x40000, 0x30000, 0, 0)}, "size_not_multiple_of_128MiB"),
            "start_not_multiple": ({0: h(0, 0x40000, 0x40000, 0x40000), 0x40000: h(0x40000, 0x80000, 0, 0)}, "start_not_multiple_of_its_size"),
            "bad_links": ({0: h(0, 0x40000, 0x40000, 0x40000), 0x40000: h(0x40000, 0x40000, 0, 0x123)}, "bad_links"),
            "checksum": ({0: h(0, 0x40000, 0x40000, 0x40000), 0x40000: h(0x40000, 0x40000, 0, 0, bad=True)}, "bad_checksum"),
            "beyond_disk": ({0: h(0, 0x40000, 0x800000, 0x800000), 0x800000: h(0x800000, 0x800000, 0, 0)}, "data_behind_end_of_disk"),
            "wrong_nsub": ({0: h(0, 0x40000, 0x200000, 0x400000),
                            0x200000: h(0x200000, 0x200000, 0x400000, 0, nsub=2, subs=[(0x400000, 0x200000), (0x600000, 0x200000)]),
                            0x400000: h(0x400000, 0x200000, 0, 0x200000, main=0x200000, flags=1)}, "wrong_number_of_sub_partitions"),
            "sub_not_listed": ({0: h(0, 0x40000, 0x200000, 0x400000), 0x200000: h(0x200000, 0x200000, 0x400000, 0),
                                0x400000: h(0x400000, 0x200000, 0, 0x200000, main=0x200000, flags=1)}, "sub_not_listed_in_main"),
        }
        for name, (hd, frag) in cases.items():
            with self.subTest(name):
                self.assertTrue(any(frag in r for r in self.rules(hd)), self.rules(hd))

    def test_a_main_partition_with_a_listed_sub_is_fine(self):
        h = self.hdr
        self.assertEqual(self.rules({
            0: h(0, 0x40000, 0x200000, 0x400000),
            0x200000: h(0x200000, 0x200000, 0x400000, 0, nsub=1, subs=[(0x400000, 0x200000)]),
            0x400000: h(0x400000, 0x200000, 0, 0x200000, main=0x200000, flags=1)}), [])


@skip_win
class TestCli(Base):
    def test_images_cannot_be_repaired_from_the_cli(self):
        make_disk(self.disk)
        rc = lorri.main([self.disk, "--reference", str(self.ref), "--confirm-name", self.disk, "--json"])
        self.assertEqual(rc, lorri.EXIT_GUARD)
        self.assertFalse(any(head4k(self.disk)))

    def test_inspect_of_an_image_is_read_only(self):
        make_disk(self.disk)
        self.assertEqual(lorri.main([self.disk, "--json"]), 0)
        self.assertFalse(any(head4k(self.disk)))


class TestGuardWindowsBranch(Base):
    """The Windows branch of the guard, simulated: it runs on every platform and needs no disk."""
    PHYS = "\\\\.\\PhysicalDrive3"

    def guard(self, path, **kw):
        with mock.patch.object(lorri, "IS_WINDOWS", True):
            return lorri.guard_target(path, **kw)

    def test_a_physical_drive_on_a_safe_bus_that_is_not_the_system_is_accepted(self):
        self.assertEqual(self.guard(self.PHYS, protected=lambda d: (False, ""), safe_bus=lambda d: (True, "VIRTUAL")), self.PHYS)

    def test_the_system_drive_is_refused_with_the_guard_exit_code(self):
        with self.assertRaises(lorri.LorriError) as cm:
            self.guard(self.PHYS, protected=lambda d: (True, "os_system_drive:C:"), safe_bus=lambda d: (True, "USB"))
        self.assertEqual((cm.exception.code, cm.exception.exit_code), ("os_system_drive:C:", lorri.EXIT_GUARD))

    def test_an_unsafe_bus_is_refused(self):
        with self.assertRaises(lorri.LorriError) as cm:
            self.guard(self.PHYS, protected=lambda d: (False, ""), safe_bus=lambda d: (False, "unsafe_bus_type:11"))
        self.assertEqual((cm.exception.code, cm.exception.exit_code), ("unsafe_bus_type:11", lorri.EXIT_GUARD))

    def test_a_volume_or_a_partition_path_is_not_a_whole_disk(self):
        for path in ("C:\\", "\\\\.\\C:", "\\\\.\\Harddisk3Partition2", "/dev/sdz"):
            with self.subTest(path):
                with self.assertRaises(lorri.LorriError) as cm:
                    self.guard(path, protected=lambda d: (False, ""), safe_bus=lambda d: (True, "USB"))
                self.assertIn("not_a_whole_disk", cm.exception.code)

    def test_an_image_file_is_accepted_only_when_allowed(self):
        Path(self.disk).write_bytes(bytes(4096))
        self.assertEqual(self.guard(self.disk, allow_file=True), self.disk)
        with self.assertRaises(lorri.LorriError):
            self.guard(self.disk)


class TestImageFilesDoNotNeedTheRawDeviceLayer(Base):
    """On Windows open_raw_device() only understands \\\\.\\PhysicalDriveN: image files must be read another way.
    Small images only, so these run everywhere (including Windows)."""

    def forbid_raw_device(self):
        return mock.patch.object(lorri, "open_raw_device", side_effect=AssertionError("an image file went through open_raw_device"))

    def test_open_reader_reads_a_file_by_offset_and_reports_its_size(self):
        Path(self.disk).write_bytes(bytes(range(256)) * 16)
        with self.forbid_raw_device(), lorri.open_reader(self.disk) as dev:
            self.assertEqual(dev.size_bytes, 4096)
            self.assertEqual(dev.read_at(250, 12), bytes(list(range(250, 256)) + list(range(6))))
            self.assertEqual(dev.read_at(4090, 100), bytes(range(250, 256)))      # short read at the end, no error

    def test_lorri_looks_at_an_image_file(self):
        Path(self.disk).write_bytes(bytes(2 * 1024 * 1024))
        with self.forbid_raw_device():
            rep = lorri.plan_or_repair(self.disk, "", allow_file=True)
        self.assertEqual((rep["state"], rep["written"]), ("unrepairable", False))

    def test_apacheck_looks_at_an_image_file_and_its_reference(self):
        import apacheck
        Path(self.disk).write_bytes(bytes(2 * 1024 * 1024))
        with self.forbid_raw_device():
            self.assertEqual(apacheck.main([self.disk, "--reference", self.disk, "--json"]), 0)


if __name__ == "__main__":
    unittest.main()
