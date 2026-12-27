"""Parche de estabilidad 1: auditoria final, O_EXCL en bloque, temporales y fsync por ventanas."""
import os, stat, struct, sys, tempfile
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "lib")]

from ssr.rawdev import PosixRawDevice            # noqa: E402
from ssr.exfat import format_exfat_partition      # noqa: E402
from ssr.audit import audit_final_state           # noqa: E402

# This module builds and audits disk images through PosixRawDevice (POSIX-only: os.open without O_BINARY, fsync of
# 256 MiB images, os.geteuid). On Windows the program uses Win32RawDevice, covered by test_rawdev_win32_sim.py and real
# hardware, so these tests only run on Linux and macOS.
pytestmark = pytest.mark.skipif(os.name == "nt", reason="PosixRawDevice-based tests are POSIX-only")

DISK = 256 * 1024 * 1024
SECT = DISK // 512
P3_START = 20480


def _mk_disk(tmp_path):
    img = tmp_path / "d.img"
    with open(img, "wb") as f:
        f.truncate(DISK)
    sec0 = bytearray(512)
    sec0[510:512] = b"\x55\xAA"
    struct.pack_into("<B3sB3sII", sec0, 446 + 2 * 16, 0, b"\xFE\xFF\xFF", 7, b"\xFE\xFF\xFF", P3_START, SECT - P3_START)
    with PosixRawDevice(str(img), write=True) as d:
        d.seek(0); d.write_aligned(bytes(sec0))
        format_exfat_partition(d, P3_START, SECT - P3_START, label="t", folders=["A", "B"])
        d.flush()
    return img


def _audit(img, **kw):
    with PosixRawDevice(str(img), write=False) as r:
        r.drop_cache()
        return audit_final_state(r, True, SECT, **kw)


def test_audit_ok_on_fresh_format(tmp_path):
    assert _audit(_mk_disk(tmp_path), min_p3_start=P3_START) == []


def test_audit_detects_corrupt_boot_checksum(tmp_path):
    img = _mk_disk(tmp_path)
    with open(img, "r+b") as f:
        f.seek(P3_START * 512 + 100); b = f.read(1); f.seek(P3_START * 512 + 100); f.write(bytes([b[0] ^ 0xFF]))
    probs = _audit(img)
    assert "exfat_boot_checksum" in probs and "exfat_backup_mismatch" in probs
    assert "exfat_backup_mismatch" not in _audit(img, compare_backup=False)


def test_audit_detects_missing_exfat_and_overlap(tmp_path):
    img = _mk_disk(tmp_path)
    assert "p3_overlaps_system_region" in _audit(img, min_p3_start=P3_START + 1)
    with open(img, "r+b") as f:
        f.seek(P3_START * 512 + 3); f.write(b"NOTEXFAT")
    assert _audit(img) == ["exfat_signature"]


def test_audit_pure_apa_skips_and_bad_mbr(tmp_path):
    img = tmp_path / "e.img"; img.write_bytes(bytes(1024 * 1024))
    with PosixRawDevice(str(img)) as r:
        assert audit_final_state(r, False, 2048) == []
        assert audit_final_state(r, True, 2048) == ["mbr_signature"]


def test_o_excl_only_for_block_devices(tmp_path, monkeypatch):
    seen = []
    real_open = os.open
    monkeypatch.setattr(os, "open", lambda p, fl, *a: (seen.append(fl), real_open(p, fl, *a))[1])
    f = tmp_path / "r.img"; f.write_bytes(bytes(4096))
    PosixRawDevice(str(f), write=True).close()
    assert not (seen[-1] & os.O_EXCL)
    monkeypatch.setattr(os, "stat", lambda p, *a, **k: type("S", (), {"st_mode": stat.S_IFBLK})())
    try:
        PosixRawDevice(str(f), write=True).close()
    except OSError:
        pass
    assert seen[-1] & os.O_EXCL


def test_tmp_base_and_sync_window(tmp_path, monkeypatch):
    import goldendisk, dtr
    img = tmp_path / "x.img.xz"; img.write_bytes(b"x")
    assert goldendisk._tmp_base(str(img)) == str(tmp_path)
    ro = tmp_path / "ro"; ro.mkdir(); ro.chmod(0o500)
    if os.geteuid() != 0:
        assert goldendisk._tmp_base(str(ro / "y.xz")) is None
    monkeypatch.setenv("SONDA_TMPDIR", str(tmp_path))
    assert goldendisk._tmp_base("/nonexistent/z.xz") == str(tmp_path)
    import lzma, io
    calls = []
    real = os.fsync; monkeypatch.setattr(os, "fsync", lambda fd: (calls.append(fd), real(fd))[1])
    monkeypatch.setattr(dtr, "SYNC_WINDOW", 4 * 1024 * 1024)
    src = tmp_path / "big.img"; src.write_bytes(os.urandom(1024 * 1024) * 10)
    xz = tmp_path / "big.img.xz"; xz.write_bytes(lzma.compress(src.read_bytes()))
    out = dtr.extract_compressed_image(str(xz), str(tmp_path / "o") if (tmp_path / "o").mkdir() is None else "")
    assert Path(out).read_bytes() == src.read_bytes()
    assert len(calls) >= 3


def _apa_valid(img, n=109):
    with open(img, "r+b") as f:
        sec = bytearray(f.read(4096))
        sec[4:8] = b"APA\x00"
        sec[0:4] = struct.pack("<I", sum(struct.unpack(f"<{n}I", bytes(sec[4:4 + 4 * n]))) & 0xFFFFFFFF)
        f.seek(0); f.write(sec)


def test_final_audit_integration_with_iris(tmp_path, capsys, monkeypatch):
    import goldendisk
    img = _mk_disk(tmp_path)
    with open(img, "r+b") as f:       # el MBR queda en el sector 0: partimos de el
        sec = bytearray(f.read(512))
    _apa_valid(img)
    with open(img, "r+b") as f:
        f.seek(446); f.write(bytes(sec[446:512]))   # conserva la tabla MBR sobre la cabecera APA
    _apa_valid(img)
    goldendisk._final_audit(str(img), True, DISK, P3_START, "plain")   # no debe salir
    monkeypatch.setenv("SONDA_FINAL_CHECK", "1")
    with open(img, "r+b") as f:
        f.seek(P3_START * 512 + 3); f.write(b"NOTEXFAT")
    with pytest.raises(SystemExit) as e:
        goldendisk._final_audit(str(img), True, DISK, P3_START, "plain")
    assert e.value.code == 4
    monkeypatch.setenv("SONDA_FINAL_CHECK", "0")
    goldendisk._final_audit(str(img), True, DISK, P3_START, "plain")   # desactivable


def test_audit_tolerates_os_updated_volume_flags(tmp_path):
    """Windows monta el volumen y actualiza VolumeFlags/PercentInUse en la copia principal: no es corrupcion."""
    img = _mk_disk(tmp_path)
    off = P3_START * 512
    with open(img, "r+b") as f:
        f.seek(off + 106); f.write(b"\x02\x00")      # VolumeFlags: volumen sucio
        f.seek(off + 112); f.write(b"\x07")          # PercentInUse
    assert _audit(img, min_p3_start=P3_START) == []


def test_audit_still_detects_real_backup_difference(tmp_path):
    img = _mk_disk(tmp_path)
    off = P3_START * 512
    with open(img, "r+b") as f:
        f.seek(off + 12 * 512 + 200); f.write(b"\xAB")   # un byte real de la copia de seguridad
    assert "exfat_backup_mismatch" in _audit(img, min_p3_start=P3_START)
