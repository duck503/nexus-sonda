#!/usr/bin/env python3
"""--fix-checksum en Windows (visto en el VHD, 29 Dic 2026): fallaba al final con "'_WinRawStreamAdapter' has no attribute 'flush'",
y la apertura del adaptador no debe cambiar: la usa tambien el flasheo (subproceso 'iris --fix-checksum')."""
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import iris  # noqa: E402
import ssr  # noqa: E402


class FakeDev:
    """Disco de 1 MiB en memoria con la misma interfaz que Win32RawDevice (sin fileno, como el real)."""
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
    # El flasheo y la actualizacion llaman a 'iris --fix-checksum' como subproceso: con clean=False el flasheo en un VHD
    # termino con el checksum invalido (29 Dic 2026). Se mantiene la apertura validada (clean por defecto).
    _, opened, _ = _run(monkeypatch, _broken_sector0())
    assert opened and all(o["clean"] is True for o in opened), opened


def test_only_sector_zero_is_touched(monkeypatch):
    sec0 = _broken_sector0()
    dev, _, _ = _run(monkeypatch, sec0)
    assert bytes(dev.data[4:512]) == sec0[4:512] and not any(dev.data[512:])   # solo cambian los 4 bytes del checksum
