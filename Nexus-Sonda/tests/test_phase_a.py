"""v0.6 fase A: buffer reutilizado, lectura directa (Win32), verificacion por reapertura y --diag."""
import hashlib, os, struct, sys
from pathlib import Path
from unittest import mock
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "lib"), str(ROOT / "tests")]

import dtr                                       # noqa: E402
from ssr import rawdev                           # noqa: E402
from ssr.rawdev import PosixRawDevice            # noqa: E402
from ssr.diag import parse_adapter_descriptor, collect_diag   # noqa: E402
import goldendisk                                # noqa: E402


def _payload(n):
    return bytes((i * 31 + 7) & 0xFF for i in range(n))


# These tests use ordinary files as if they were block devices. On Windows the program opens real disks through
# Win32RawDevice (\\.\PhysicalDriveN), which cannot open an ordinary file the same way; that code is covered by
# test_rawdev_win32_sim.py and by the hardware tests, so here they only run on Linux and macOS.
file_as_device = pytest.mark.skipif(os.name == "nt", reason="uses an ordinary file as a block device (POSIX only)")


@pytest.mark.skipif(os.name == "nt", reason="PosixRawDevice is POSIX-only (os.open without O_BINARY, mmap, fadvise); "
                                            "on Windows the program uses Win32RawDevice, covered by test_rawdev_win32_sim.py")
def test_readinto_exact_and_odd_size_write(tmp_path):
    n = dtr.WRITE_CHUNK + 1000 + 3          # not a multiple of 512 and larger than one chunk
    data = _payload(n)
    img = tmp_path / "a.img"; img.write_bytes(data)
    dev = tmp_path / "dev.img"
    with open(dev, "wb") as f:
        f.truncate(4 * dtr.WRITE_CHUNK)
    with PosixRawDevice(str(dev), write=True) as d:
        sha = dtr.stream_write_and_hash(str(img), d, n, "json")
    assert sha == hashlib.sha256(data).hexdigest()
    out = dev.read_bytes()
    assert out[:n] == data
    pad_end = ((n + 511) // 512) * 512
    assert out[n:pad_end] == bytes(pad_end - n)     # zero padding, no leftovers from the previous buffer
    assert out[pad_end:pad_end + 512] == bytes(512)


def test_win32_direct_flag_only_for_direct_reads():
    from test_rawdev_win32_sim import FakeK32, Win32SimBase
    seen = []

    class T(Win32SimBase):
        def runTest(self): pass

    def flags_for(write, direct):
        t = T(); fake = FakeK32()
        fake.CreateFileW = lambda *a: (seen.append(a[5]), 1234)[1]
        seen.clear()
        patches = [mock.patch.object(rawdev, "_win_k32", lambda: fake)]
        from ssr import platform_win
        patches += [mock.patch.object(platform_win, n, f, create=True) for n, f in [
            ("parse_physical_drive_number", lambda p: 9), ("clean_disk_partitions", lambda n: None),
            ("_set_win_autoplay_suppress", lambda s: None), ("lock_and_dismount_disk_volumes", lambda n: []),
            ("unlock_and_close_volumes", lambda h: None), ("update_disk_properties", lambda h: None)]]
        for p in patches: p.start()
        try:
            rawdev.Win32RawDevice(r"\\.\PhysicalDrive9", write=write, direct=direct)
        finally:
            for p in patches: p.stop()
        return seen[0]

    assert flags_for(False, True) == rawdev.Win32RawDevice.FILE_FLAG_NO_BUFFERING
    assert flags_for(False, False) == 0
    assert flags_for(True, True) == rawdev.Win32RawDevice.FILE_FLAG_WRITE_THROUGH   # escritura nunca directa


def _flash_like(tmp_path, n=3 * 1024 * 1024 + 4096):
    data = _payload(n)
    img = tmp_path / "i.img"; img.write_bytes(data)
    dev = tmp_path / "d.img"; dev.write_bytes(data)
    return img, dev, n


@file_as_device
def test_verify_reopen_ok_and_off_by_default(tmp_path, monkeypatch):
    img, dev, n = _flash_like(tmp_path)
    monkeypatch.setenv("SONDA_VERIFY_REOPEN", "1")
    goldendisk._verify_reopen(str(img), str(dev), n, "json")      # no lanza


@file_as_device
def test_verify_reopen_detects_difference(tmp_path, monkeypatch):
    img, dev, n = _flash_like(tmp_path)
    b = bytearray(dev.read_bytes()); b[2 * 1024 * 1024 + 17] ^= 0xFF; dev.write_bytes(b)
    monkeypatch.setenv("SONDA_VERIFY_REOPEN", "1")
    with pytest.raises(SystemExit) as e:
        goldendisk._verify_reopen(str(img), str(dev), n, "json")
    assert e.value.code == 4
    monkeypatch.setenv("SONDA_VERIFY_REOPEN", "0")
    goldendisk._verify_reopen(str(img), str(dev), n, "json")      # desactivado: no mira


@file_as_device
def test_verify_reopen_ignores_first_4k(tmp_path, monkeypatch):
    img, dev, n = _flash_like(tmp_path)
    b = bytearray(dev.read_bytes()); b[100] ^= 0xFF; dev.write_bytes(b)   # sealing/MBR is covered by the audit
    monkeypatch.setenv("SONDA_VERIFY_REOPEN", "1")
    goldendisk._verify_reopen(str(img), str(dev), n, "json")


def test_parse_adapter_descriptor():
    raw = struct.pack("<IIIII", 1, 20, 131072, 33, 511)
    assert parse_adapter_descriptor(raw) == {"max_transfer_bytes": 131072, "max_physical_pages": 33, "alignment_mask": 511}
    assert parse_adapter_descriptor(b"\x00" * 4) == {}


@file_as_device
def test_collect_diag_has_no_serial_and_reads(tmp_path):
    dev = tmp_path / "d.img"; dev.write_bytes(_payload(8 * 1024 * 1024))
    fake = [{"path": str(dev), "model": "X", "serial": "SECRET123", "size_bytes": 1}]
    with mock.patch("ssr.diag.list_physical_disks", lambda include_system=False: fake):
        r = collect_diag(str(dev), 4, "t")
    assert "SECRET123" not in repr(r) and r["drive"]["model"] == "X"
    assert r["read_bench"]["bytes"] == 4 * 1024 * 1024 and "error" not in r["read_bench"]


def test_gui_flash_loop_ignores_unknown_steps():
    """The GUI stderr loop has no 'else' branch and does not raise on an unknown STEP (additive rule of v2)."""
    import re
    src = (ROOT / "gui" / "tab_flash.py").read_text(encoding="utf-8")
    i = src.index("for line in iter(proc.stderr.readline")
    j = src.index("out = proc.stdout.read()", i)
    loop = src[i:j]
    assert "STEP:FINAL_AUDIT" not in loop and "STEP:VERIFY_REOPEN" not in loop   # la GUI no los consume
    assert not re.search(r"^\s{16}else\s*:", loop, re.M)                         # no else branch at the level of the elif chain
    assert "raise" not in loop
    # the remaining lines are dumped to the log instead of failing
    assert "self.log(m)" in loop


@pytest.mark.skipif(hasattr(os, "geteuid") and os.geteuid() != 0, reason="--diag pide elevacion (sudo) si no es root")
def test_cli_diag_out_file(tmp_path):
    import subprocess, json
    dev = tmp_path / "d.img"; dev.write_bytes(_payload(4 * 1024 * 1024))
    out = tmp_path / "r.json"
    r = subprocess.run([sys.executable, str(ROOT / "bin" / "nexus-sonda.py"), "--diag", str(dev), "--bench-mib", "1", "--out", str(out)],
                       capture_output=True, text=True, timeout=60)
    assert out.exists() and json.loads(out.read_text(encoding="utf-8"))["schema_version"] == 2
    assert json.loads(r.stdout)["device"] == str(dev)


def test_adapter_query_is_full_size():
    from ssr.diag import build_adapter_query
    q = build_adapter_query()
    assert len(q) == 12 and struct.unpack_from("<II", q) == (1, 0)


def test_xfer_kib_default_and_clamp(monkeypatch):
    assert rawdev.Win32RawDevice.WRITE_STEP == 64 * 1024            # unchanged by default
    monkeypatch.setenv("SONDA_XFER_KIB", "100000"); assert rawdev._env_kib("SONDA_XFER_KIB", 64) == 512
    monkeypatch.setenv("SONDA_XFER_KIB", "1");      assert rawdev._env_kib("SONDA_XFER_KIB", 64) == 16
    monkeypatch.setenv("SONDA_XFER_KIB", "x");      assert rawdev._env_kib("SONDA_XFER_KIB", 64) == 64
    monkeypatch.setenv("SONDA_XFER_KIB", "130");    assert rawdev._env_kib("SONDA_XFER_KIB", 64) == 128


def test_diag_zero_size_device_reports_error(tmp_path):
    dev = tmp_path / "empty.img"; dev.write_bytes(b"")
    r = collect_diag(str(dev), 1, "t")
    assert r["read_bench"].get("error")
