"""The strict read-back reports its progress (and the fast one stays silent)."""
import hashlib
import io
import sys
from contextlib import redirect_stderr
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
import dtr  # noqa: E402

CHUNK = dtr.WRITE_CHUNK


class FakeDev:
    def __init__(self, data: bytes):
        self.data = data

    def read_at(self, off, n):
        return self.data[off:off + n]


def _run(tmp_path, mode, out_mode, size=CHUNK * 5 + 4096, corrupt=False):
    data = (bytes(range(256)) * (size // 256 + 1))[:size]
    img = tmp_path / "x.img"
    img.write_bytes(data)
    disk = bytearray(data)
    if corrupt:
        disk[CHUNK + 5] ^= 0xFF
    err = io.StringIO()
    with redirect_stderr(err):
        res = dtr.verify_disk_raw(str(img), FakeDev(bytes(disk)), size, mode, hashlib.sha256(data).hexdigest(), out_mode)
    return res, err.getvalue()


def test_strict_json_emits_monotonic_progress_from_0_to_100(tmp_path):
    res, err = _run(tmp_path, "strict", "json")
    lines = [l for l in err.splitlines() if l.startswith("VERIFY_PROGRESS:")]
    pcts = [int(l.split(":", 1)[1].split("%")[0]) for l in lines]
    assert pcts[0] == 0 and pcts[-1] == 100
    assert pcts == sorted(set(pcts)) and len(pcts) <= 101
    assert all("MB" in l for l in lines)
    assert lines[-1].endswith("|40/40 MB")    # 5 chunks of 8 MiB (+4 KiB)
    assert len(res) == 64      # the SHA-256 is still returned


def test_progress_does_not_use_the_write_prefix(tmp_path):
    _, err = _run(tmp_path, "strict", "json")
    assert not any(l.startswith("PROGRESS:") for l in err.splitlines())


def test_fast_mode_prints_no_progress(tmp_path):
    res, err = _run(tmp_path, "fast", "json")
    assert res == "fast_verified"
    assert "VERIFY_PROGRESS" not in err and "Verifying drive:" not in err


def test_human_mode_prints_a_readable_line(tmp_path):
    _, err = _run(tmp_path, "strict", "human")
    assert "Verifying drive: 100%" in err and "VERIFY_PROGRESS" not in err


def test_a_mismatch_still_fails_the_same_way(tmp_path):
    with pytest.raises(RuntimeError, match="verification_failed:off_"):
        _run(tmp_path, "strict", "json", corrupt=True)


def test_gui_handles_the_prefix_and_the_text_exists_in_every_language():
    gui = (ROOT / "gui" / "tab_flash.py").read_text(encoding="utf-8")
    assert 's.startswith("VERIFY_PROGRESS:")' in gui
    for lang in ("en", "es", "pt"):
        txt = (ROOT / "share" / "lang" / f"{lang}.lang").read_text(encoding="utf-8")
        assert 'GUI_VERIFYING_PCT="' in txt and "{pct}" in txt.split('GUI_VERIFYING_PCT="')[1].split("\n")[0]
