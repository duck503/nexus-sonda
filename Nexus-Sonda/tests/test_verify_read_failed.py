#!/usr/bin/env python3
"""A clean flash whose drive stops answering during the read-back says so; a failed write keeps its own message."""
import json
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "gui"))
sys.path.insert(0, str(ROOT / "tests"))
import goldendisk as gd  # noqa: E402
import iris  # noqa: E402
from flash_errors import drive_gone  # noqa: E402


class FakeDev:
    size_bytes = 64 * 1024 * 1024
    def __enter__(self): return self
    def __exit__(self, *a): return False
    def read_at(self, off, n): return b"\0" * n
    def seek(self, *a): pass
    def write_aligned(self, *a): pass
    def flush(self): pass


def _image(path: Path) -> None:
    with open(path, "wb") as f:
        f.truncate(8 * 1024 * 1024)
        m = bytearray(512)
        m[510:512] = b"\x55\xaa"
        struct.pack_into("<B3sB3sII", m, 446, 0, b"\0\0\0", 0x83, b"\0\0\0", 2048, 2048)
        m[4:8] = b"APA\x00"
        f.write(m)
    iris.baliza_fix_checksum(str(path), "nexus")


def _flash(tmp_path, monkeypatch, capsys, write_exc=None, verify_exc=None, verify_fn=None):
    img = tmp_path / "h.img"
    _image(img)
    monkeypatch.setattr(sys, "argv", ["goldendisk.py", "--flash-clean", "--img", str(img), "--dev", "fake", "--confirm", "--json"])
    monkeypatch.setattr(gd, "_validate_target", lambda d, m: d)
    monkeypatch.setattr(gd, "open_raw_device", lambda *a, **k: FakeDev())
    monkeypatch.setattr(gd, "_unmount_linux_partitions", lambda *a, **k: None)
    monkeypatch.setattr(gd, "_purge_residual_apa_signatures", lambda *a, **k: None)

    def write(*a, **k):
        if write_exc:
            raise write_exc
        return "sha"

    def verify(*a, **k):
        if verify_exc:
            raise verify_exc
        return "sha"
    monkeypatch.setattr(gd, "_stream_write_and_hash", write)
    monkeypatch.setattr(gd, "_verify_disk", verify_fn or verify)
    with pytest.raises(SystemExit) as ex:
        gd.main()
    out = [l for l in capsys.readouterr().out.strip().splitlines() if l.startswith("{")]
    return ex.value.code, json.loads(out[-1]), len(out)


def test_a_vanished_drive_during_verification_is_a_read_failure(tmp_path, monkeypatch, capsys):
    code, j, n = _flash(tmp_path, monkeypatch, capsys, verify_exc=OSError("win32_read_failed:0/512:off=0:err=55"))
    assert code == 4 and n == 1 and j["error_code"].startswith("verify_read_failed:")
    assert "could not be read back" in j["message"]
    assert drive_gone(j["error_code"])            # the GUI still recognises a drive that left the bus


def test_a_failed_write_keeps_the_write_message(tmp_path, monkeypatch, capsys):
    code, j, n = _flash(tmp_path, monkeypatch, capsys, write_exc=OSError("win32_write_failed:0/65536:off=4096:err=55"))
    assert code == 4 and n == 1 and j["error_code"].startswith("dd_write_failed:")


def test_a_mismatch_keeps_its_own_code(tmp_path, monkeypatch, capsys):
    def mismatch(*a, **k):
        gd.emit_err(4, "verification_failed:off_4096_of_8192", "json")     # what _verify_disk does for a comparison failure
    code, j, n = _flash(tmp_path, monkeypatch, capsys, verify_fn=mismatch)
    assert code == 4 and n == 1 and j["error_code"] == "verification_failed:off_4096_of_8192"


def test_an_error_after_the_verification_is_not_called_a_read_failure(tmp_path, monkeypatch, capsys):
    code, j, n = _flash(tmp_path, monkeypatch, capsys)     # verification passes; the later steps fail on the fake drive
    assert not j.get("error_code", "").startswith("verify_read_failed")


def test_the_code_is_documented():
    assert "verify_read_failed" in (ROOT / "docs" / "CLI.md").read_text(encoding="utf-8")
    assert "verify_read_failed" in gd.HUMAN_ERRORS
