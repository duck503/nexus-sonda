#!/usr/bin/env python3
"""Simulation of Win32RawDevice WITHOUT hardware (fake kernel32, in memory).

Verifies the I/O policy: writes <= 64 KiB, periodic flush, retry
only of transient errors, immediate abort on 1167/55 and that sector 0
is not sealed when the disk was lost. It does not replace tests on .vhd.
"""
import ctypes
import sys
import unittest
from ctypes import wintypes
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
from ssr import rawdev, platform_win  # noqa: E402

DISK = 24 * 1024 * 1024


class FakeK32:
    """Disk in a bytearray + error injection by call number."""

    def __init__(self, disk_size=DISK, write_errors=None, read_errors=None, flush_errors=None):
        self.disk = bytearray(disk_size)
        self.pos = 0
        self.write_errors = dict(write_errors or {})   # nº de llamada -> codigo de error
        self.read_errors = dict(read_errors or {})
        self.flush_errors = dict(flush_errors or {})
        self.writes = []      # (offset, n)
        self.flushes = 0
        self.alive = True
        self._last = 0
        self._nw = self._nr = self._nf = 0
        self.CreateFileW = lambda *a: 1234   # funcion (admite .restype como ctypes)

    # -- API used by rawdev ------------------------------------------------
    def CloseHandle(self, h):
        return 1

    def SetFilePointerEx(self, h, off, newpos, whence):
        self.pos = off.value if hasattr(off, "value") else int(off)
        return 1

    def DeviceIoControl(self, h, code, inb, insz, out, outsz, ret, ov):
        if code == rawdev.Win32RawDevice.IOCTL_DISK_GET_LENGTH_INFO:
            if not self.alive:
                self._last = 1167
                return 0
            ctypes.memmove(out, len(self.disk).to_bytes(8, "little"), 8)
            ret._obj.value = 8
        return 1

    def _ptr(self, p):
        return p.value if isinstance(p, ctypes.c_void_p) else ctypes.addressof(p)

    def WriteFile(self, h, ptr, n, got, ov):
        self._nw += 1
        err = self.write_errors.get(self._nw)
        if err:
            self._last = err
            if err in rawdev.WIN_ERR_GONE:
                self.alive = False
            return 0
        self.disk[self.pos:self.pos + n] = ctypes.string_at(self._ptr(ptr), n)
        self.writes.append((self.pos, n))
        self.pos += n
        got._obj.value = n
        return 1

    def ReadFile(self, h, ptr, n, got, ov):
        self._nr += 1
        err = self.read_errors.get(self._nr)
        if err:
            self._last = err
            return 0
        ctypes.memmove(self._ptr(ptr), bytes(self.disk[self.pos:self.pos + n]), n)
        self.pos += n
        got._obj.value = n
        return 1

    def FlushFileBuffers(self, h):
        self._nf += 1
        err = self.flush_errors.get(self._nf)
        if err:
            self._last = err
            if err in rawdev.WIN_ERR_GONE:
                self.alive = False
            return 0
        self.flushes += 1
        return 1


class Win32SimBase(unittest.TestCase):
    def open(self, fake, write=True, **kw):
        self.fake = fake
        self.sleeps = []
        patches = [
            mock.patch.object(rawdev, "_win_k32", lambda: fake),
            mock.patch.object(rawdev.time, "sleep", lambda s: self.sleeps.append(s)),
            mock.patch.object(ctypes, "get_last_error", lambda: fake._last, create=True),
            mock.patch.object(platform_win, "parse_physical_drive_number", lambda p: 9),
            mock.patch.object(platform_win, "clean_disk_partitions", lambda n: None),
            mock.patch.object(platform_win, "_set_win_autoplay_suppress", lambda s: None),
            mock.patch.object(platform_win, "lock_and_dismount_disk_volumes", lambda n: []),
            mock.patch.object(platform_win, "unlock_and_close_volumes", lambda h: None),
            mock.patch.object(platform_win, "update_disk_properties", lambda h: None),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        return rawdev.Win32RawDevice(r"\\.\PhysicalDrive9", write=write, **kw)

    @staticmethod
    def payload(n, seed=1):
        return bytes((i * 7 + seed) & 0xFF for i in range(n))


class TestWin32Sim(Win32SimBase):
    def test_writes_are_fragmented_and_data_is_identical(self):
        data = self.payload(16 * 1024 * 1024)
        dev = self.open(FakeK32())
        dev.seek(0)
        for off in range(0, len(data), rawdev.CHUNK_BYTES):
            dev.write_aligned(data[off:off + rawdev.CHUNK_BYTES])
        dev.close()
        self.assertLessEqual(max(n for _, n in self.fake.writes), 64 * 1024)
        self.assertEqual(bytes(self.fake.disk[:len(data)]), data)   # includes sector 0, sealed on close

    def test_flush_is_periodic(self):
        dev = self.open(FakeK32())
        dev.seek(0)
        for _ in range(3):                      # 3 x 8 MiB con FLUSH_EVERY = 8 MiB
            dev.write_aligned(self.payload(rawdev.CHUNK_BYTES))
        self.assertGreaterEqual(self.fake.flushes, 3)
        dev.close()

    def test_transient_error_is_retried_then_succeeds(self):
        dev = self.open(FakeK32(write_errors={3: 121}))
        dev.seek(4096)
        dev.write_aligned(self.payload(1024 * 1024))
        self.assertEqual(self.sleeps, [rawdev.RETRY_DELAYS[0]])
        dev.close()

    def test_four_consecutive_transient_errors_abort(self):
        dev = self.open(FakeK32(write_errors={3: 21, 4: 21, 5: 21, 6: 21}))
        dev.seek(0)                              # the head (sector 0) stays deferred in memory
        with self.assertRaises(OSError):
            dev.write_aligned(self.payload(1024 * 1024))
        self.assertEqual(self.sleeps, list(rawdev.RETRY_DELAYS))
        dev.close()
        self.assertEqual(bytes(self.fake.disk[:4096]), b"\x00" * 4096)   # sector 0 NO sellado

    def test_device_not_connected_aborts_without_retry_and_does_not_seal_head(self):
        dev = self.open(FakeK32(write_errors={3: 1167}))
        dev.seek(0)
        head = self.payload(512, seed=9)
        with self.assertRaises(OSError) as cm:
            dev.write_aligned(head + self.payload(1024 * 1024))
        self.assertIn("err=1167", str(cm.exception))
        self.assertEqual(self.sleeps, [])
        dev.close()
        self.assertEqual(bytes(self.fake.disk[:4096]), b"\x00" * 4096)   # sector 0 intacto

    def test_unknown_error_is_not_retried(self):
        dev = self.open(FakeK32(write_errors={3: 5}))
        dev.seek(0)
        with self.assertRaises(OSError):
            dev.write_aligned(self.payload(1024 * 1024))
        self.assertEqual(self.sleeps, [])
        dev.close()
        self.assertEqual(bytes(self.fake.disk[:4096]), b"\x00" * 4096)   # sector 0 NO sellado

    def test_exception_inside_with_block_does_not_seal_head(self):
        fake = FakeK32()
        with self.assertRaises(RuntimeError):
            with self.open(fake) as dev:
                dev.seek(0)
                dev.write_aligned(self.payload(512, seed=5) + bytes(512))
                raise RuntimeError("caller abort")
        self.assertEqual(bytes(fake.disk[:4096]), b"\x00" * 4096)

    def test_clean_close_seals_head(self):
        fake = FakeK32()
        data = self.payload(8192, seed=3)
        with self.open(fake) as dev:
            dev.seek(0)
            dev.write_aligned(data)
        self.assertEqual(bytes(fake.disk[:8192]), data)

    def test_flush_1167_aborts_and_unsupported_flush_is_ignored(self):
        dev = self.open(FakeK32(flush_errors={1: 1167}))
        with self.assertRaises(OSError):
            dev.flush()
        dev._device_gone = True
        dev.close()
        dev2 = self.open(FakeK32(flush_errors={1: 1}))   # ERROR_INVALID_FUNCTION
        dev2.flush()                                      # must not raise
        dev2.close()

    def test_transient_read_error_is_retried(self):
        fake = FakeK32(read_errors={2: 121})
        fake.disk[:] = self.payload(len(fake.disk))
        dev = self.open(fake, write=False)
        out = dev.read_at(0, 1024 * 1024)
        self.assertEqual(out, bytes(fake.disk[:1024 * 1024]))
        self.assertEqual(self.sleeps, [rawdev.RETRY_DELAYS[0]])
        dev.close()

    # ---- 433 (NO_SUCH_DEVICE): retried on reads only ----------------------------------
    def test_433_on_a_read_is_retried_and_the_data_is_right(self):
        fake = FakeK32(read_errors={2: 433})
        fake.disk[:] = self.payload(len(fake.disk))
        dev = self.open(fake, write=False)
        out = dev.read_at(0, 1024 * 1024)
        self.assertEqual(out, bytes(fake.disk[:1024 * 1024]))
        self.assertEqual(self.sleeps, [rawdev.RETRY_DELAYS[0]])
        dev.close()

    def test_433_on_every_attempt_of_a_read_still_aborts(self):
        fake = FakeK32(read_errors={2: 433, 3: 433, 4: 433, 5: 433})
        dev = self.open(fake, write=False)
        with self.assertRaises(OSError) as cm:
            dev.read_at(0, 1024 * 1024)
        self.assertIn("err=433", str(cm.exception))
        self.assertEqual(self.sleeps, list(rawdev.RETRY_DELAYS))
        dev.close()

    def test_433_on_a_read_of_a_disk_that_is_really_gone_aborts_as_device_lost(self):
        fake = FakeK32(read_errors={1: 433})
        dev = self.open(fake, write=False)
        fake.alive = False
        with self.assertRaises(OSError) as cm:
            dev.read_at(0, 65536)
        self.assertIn("win32_device_lost", str(cm.exception))
        self.assertEqual(self.sleeps, [rawdev.RETRY_DELAYS[0]])
        dev.close()

    def test_433_on_a_write_is_never_retried(self):
        dev = self.open(FakeK32(write_errors={3: 433}))
        dev.seek(0)
        with self.assertRaises(OSError) as cm:
            dev.write_aligned(self.payload(512, seed=9) + self.payload(1024 * 1024))
        self.assertIn("err=433", str(cm.exception))
        self.assertEqual(self.sleeps, [])
        dev.close()
        self.assertEqual(bytes(self.fake.disk[:4096]), b"\x00" * 4096)   # sector 0 not sealed


if __name__ == "__main__":
    unittest.main()


class TestKeepHead(Win32SimBase):
    """Update: if it does not finish, the ORIGINAL header goes back to the disk (before, it was left zeroed and the disk had no table)."""

    HEAD = bytes((i * 3 + 5) & 0xFF for i in range(4096))

    def disk(self):
        f = FakeK32()
        f.disk[:4096] = self.HEAD
        f.disk[4096:8192] = b"\xAB" * 4096
        return f

    def write_partial(self, dev, n=2 * 1024 * 1024):
        dev.seek(0)
        data = self.payload(n, seed=9)
        for off in range(0, n, rawdev.CHUNK_BYTES):
            dev.write_aligned(data[off:off + rawdev.CHUNK_BYTES])
        return data

    def test_an_interrupted_update_puts_the_original_head_back(self):
        fake = self.disk()
        dev = self.open(fake, keep_head=True)
        with self.assertRaises(KeyboardInterrupt):
            with dev:
                data = self.write_partial(dev)
                self.assertEqual(bytes(fake.disk[:4096]), b"\x00" * 4096)   # during the write the header is zero
                raise KeyboardInterrupt
        self.assertEqual(bytes(fake.disk[:4096]), self.HEAD)
        self.assertEqual(bytes(fake.disk[4096:len(data)]), data[4096:])      # the rest WAS written

    def test_a_failed_update_puts_the_original_head_back_too(self):
        fake = self.disk()
        dev = self.open(fake, keep_head=True)
        with self.assertRaises(RuntimeError):
            with dev:
                self.write_partial(dev)
                raise RuntimeError("verification_failed")
        self.assertEqual(bytes(fake.disk[:4096]), self.HEAD)

    def test_a_completed_update_seals_the_new_head(self):
        fake = self.disk()
        dev = self.open(fake, keep_head=True)
        with dev:
            data = self.write_partial(dev)
            dev.mark_complete()
        self.assertEqual(bytes(fake.disk[:len(data)]), data)

    def test_without_keep_head_an_abort_still_does_not_seal(self):
        """A full flash keeps its behaviour: a half-written disk does not look valid."""
        fake = self.disk()
        dev = self.open(fake)
        with self.assertRaises(RuntimeError):
            with dev:
                self.write_partial(dev)
                raise RuntimeError("x")
        self.assertEqual(bytes(fake.disk[:4096]), b"\x00" * 4096)

    def test_if_the_device_is_gone_the_head_is_not_touched_again(self):
        fake = self.disk()
        dev = self.open(fake, keep_head=True)
        with self.assertRaises(OSError):
            with dev:
                self.write_partial(dev, 1024 * 1024)
                n_before = len(fake.writes)
                dev._device_gone = True
                raise OSError("gone")
        self.assertEqual(len(fake.writes), n_before)
