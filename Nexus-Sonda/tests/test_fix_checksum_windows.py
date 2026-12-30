#!/usr/bin/env python3
"""--fix-checksum on Windows (seen on the VHD): it failed at the end with "'_WinRawStreamAdapter' has no attribute 'flush'",
and the way the adapter is opened must not change: flashing uses it too (subprocess 'iris --fix-checksum')."""
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import iris  # noqa: E402
import ssr  # noqa: E402


class FakeDev:
    """1 MiB in-memory disk with the same interface as Win32RawDevice (no fileno, like the real one)."""
    def __init__(self, sec0):
        self.data = bytearray(1 << 20); self.data[:512] = sec0
        self.size_bytes = len(self.data); self.pos = 0; self.flushed = 0

    def read_at(self, off, n): return bytes(self.data[off:off + n])
    def seek(self, off): self.pos = off
    def write_aligned(self, buf): self.data[self.pos:self.pos + len(buf)] = buf
    def flush(self): self.flushed += 1
    def close(self): pass


def _broken_sector0():
    s = bytearray(512)
    s[4:8] = b"APA\x00"
    for i in range(8, 512, 4):
        s[i:i + 4] = struct.pack("<I", i * 7)
    s[:4] = struct.pack("<I", 0xDEADBEEF)              # checksum equivocado
    return bytes(s)


def _run(monkeypatch, sec0):
    dev, opened = FakeDev(sec0), []

    def fake_open(path, write=False, clean=True, **kw):
        opened.append({"write": write, "clean": clean})
        return dev
    monkeypatch.setattr(ssr, "open_raw_device", fake_open)
    monkeypatch.setattr(iris, "_open_iris_target",
                        lambda p, mode="rb", buffering=-1: iris._WinRawStreamAdapter(p, write=("+" in mode or "w" in mode)))
    return dev, opened, iris.baliza_fix_checksum("\\\\.\\PhysicalDrive9", "nexus")


def test_the_repair_finishes_and_leaves_a_valid_checksum(monkeypatch):
    dev, _, res = _run(monkeypatch, _broken_sector0())
    assert res["status"] == "ok" and dev.flushed >= 1
    assert iris.baliza_analyze_sec0(bytes(dev.data[:512]))["checksum_status"] == "valid"


def test_the_adapter_keeps_the_open_mode_validated_in_0_5_0(monkeypatch):
    # Flashing and updating call 'iris --fix-checksum' as a subprocess: with clean=False the flash on a VHD
    # ended with an invalid checksum. The validated way of opening is kept (clean by default).
    _, opened, _ = _run(monkeypatch, _broken_sector0())
    assert opened and all(o["clean"] is True for o in opened), opened


def test_only_sector_zero_is_touched(monkeypatch):
    sec0 = _broken_sector0()
    dev, _, _ = _run(monkeypatch, sec0)
    assert bytes(dev.data[4:512]) == sec0[4:512] and not any(dev.data[512:])   # only the 4 bytes of the checksum change
