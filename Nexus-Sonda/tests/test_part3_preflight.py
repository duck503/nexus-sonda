#!/usr/bin/env python3
"""Clean flash of a hybrid image: the engine refuses BEFORE writing when Partition 3 cannot fit, and a hybrid .zip is
extracted like .xz/.tar.gz/.7z (a pure APA .zip is still streamed). The CLI behaves the same whatever the GUI does."""
import contextlib
import io
import json
import struct
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))
import dtr  # noqa: E402
import iris  # noqa: E402
import goldendisk as gd  # noqa: E402
from ssr import expand_mbr_partition3  # noqa: E402
from test_engine import make_dummy_apa_image  # noqa: E402

P3_MIN_SECTORS = 40960      # the expansion needs more than 20 MiB after the start of Partition 3


def _image_without_p3(path: Path, mb: int = 8) -> int:
    """Hybrid-like image whose MBR has NO partition 3: the start is derived from the image size."""
    with open(path, "wb") as f:
        f.truncate(mb * 1024 * 1024)
        m = bytearray(512)
        m[510:512] = b"\x55\xaa"
        struct.pack_into("<B3sB3sII", m, 446, 0, b"\0\0\0", 0x83, b"\0\0\0", 2048, 2048)
        m[4:8] = b"APA\x00"
        f.write(m)
    iris.baliza_fix_checksum(str(path), "nexus")
    return path.stat().st_size


def test_the_minimum_is_exactly_what_the_real_expansion_accepts(tmp_path):
    img = tmp_path / "h.img"
    n = _image_without_p3(img)
    need = gd._part3_shortfall(str(img), n, n)
    assert need == (n // 512 + P3_MIN_SECTORS + 1) * 512
    sec0 = img.read_bytes()[:512]
    expand_mbr_partition3(bytearray(sec0), need // 512, 0x07, min_start_lba=n // 512)          # fits at the minimum
    with pytest.raises(ValueError):
        expand_mbr_partition3(bytearray(sec0), need // 512 - 1, 0x07, min_start_lba=n // 512)  # one sector less does not
    assert gd._part3_shortfall(str(img), n, need) is None
    assert gd._part3_shortfall(str(img), n, need + 512 * 1000) is None
    assert gd._part3_shortfall(str(img), n, need - 512) == need


def test_an_image_that_carries_its_own_partition3_uses_that_start(tmp_path):
    img = tmp_path / "h.img"
    make_dummy_apa_image(img, 40)                        # its MBR puts partition 3 at sector 6144
    n = img.stat().st_size
    need = (6144 + P3_MIN_SECTORS + 1) * 512
    assert gd._part3_shortfall(str(img), n, 10 * 1024 ** 2) == need
    assert gd._part3_shortfall(str(img), n, need) is None


def test_a_zip_is_judged_from_its_stream_like_the_raw_image(tmp_path):
    img = tmp_path / "h.img"
    n = _image_without_p3(img)
    z = tmp_path / "h.zip"
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(img, "h.img")
    assert gd._part3_shortfall(str(z), n, n) == gd._part3_shortfall(str(img), n, n) is not None


def test_an_unreadable_image_is_not_judged_here(tmp_path):
    assert gd._part3_shortfall(str(tmp_path / "missing.img"), 1 << 20, 1 << 20) is None   # the real expansion still decides


def _run_main(monkeypatch, capsys, argv, dev_bytes):
    class FakeDev:
        size_bytes = dev_bytes
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read_at(self, off, n): return b"\0" * n
    monkeypatch.setattr(sys, "argv", ["goldendisk.py", *argv])
    monkeypatch.setattr(gd, "_validate_target", lambda d, m: d)
    monkeypatch.setattr(gd, "open_raw_device", lambda *a, **k: FakeDev())
    with pytest.raises(SystemExit) as ex:
        gd.main()
    out = capsys.readouterr().out.strip().splitlines()
    return ex.value.code, (json.loads(out[-1]) if out else {})


def test_cli_refuses_before_writing_when_partition3_does_not_fit(tmp_path, monkeypatch, capsys):
    img = tmp_path / "h.img"
    n = _image_without_p3(img)
    need = (n // 512 + P3_MIN_SECTORS + 1) * 512
    code, j = _run_main(monkeypatch, capsys, ["--flash-clean", "--img", str(img), "--dev", "fake", "--dry-run", "--json"], n + 4096)
    assert code == 3 and j["status"] == "error"
    assert j["error_code"] == f"target_too_small_for_part3:need_{need}_dev_{n + 4096}"
    assert "Nothing was written" in j["message"]


def test_cli_dry_run_passes_at_the_minimum(tmp_path, monkeypatch, capsys):
    img = tmp_path / "h.img"
    n = _image_without_p3(img)
    need = (n // 512 + P3_MIN_SECTORS + 1) * 512
    code, j = _run_main(monkeypatch, capsys, ["--flash-clean", "--img", str(img), "--dev", "fake", "--dry-run", "--json"], need)
    assert code == 0 and j["status"] == "ok" and j["dry_run"] is True


def test_the_image_still_too_big_keeps_its_own_message(tmp_path, monkeypatch, capsys):
    img = tmp_path / "h.img"
    n = _image_without_p3(img)
    code, j = _run_main(monkeypatch, capsys, ["--flash-clean", "--img", str(img), "--dev", "fake", "--dry-run", "--json"], n - 512)
    assert code == 3 and j["error_code"].startswith("target_too_small:img_")


def test_every_message_and_language_for_the_new_error_exists():
    assert "target_too_small_for_part3" in gd.HUMAN_ERRORS
    for lang in ("en", "es", "pt"):
        line = next(l for l in (ROOT / "share" / "lang" / f"{lang}.lang").read_text(encoding="utf-8").splitlines() if l.startswith("GUI_ERR_TOO_SMALL_P3="))
        assert "{need:.2f}" in line, lang
    gui = (ROOT / "gui" / "tab_flash.py").read_text(encoding="utf-8")
    assert gui.index('"target_too_small_for_part3" in raw_m') < gui.index('elif "target_too_small" in raw_m')   # the more specific one first


# ---- hybrid .zip: extracted; pure APA .zip: streamed -------------------------------------------------------------------

def _zip_of(img: Path, member: str = "h.img") -> Path:
    z = img.with_suffix(".zip")
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.write(img, member)
    return z


def test_a_zip_is_streamed_unless_the_engine_asks_to_extract_it(tmp_path):
    img = tmp_path / "h.img"
    _image_without_p3(img)
    z = _zip_of(img)
    out = tmp_path / "tmp"
    out.mkdir()
    assert dtr.extract_compressed_image(str(z), str(out)) == str(z)
    assert list(out.iterdir()) == []
    got = dtr.extract_compressed_image(str(z), str(out), "json", True)
    assert Path(got).parent == out and Path(got).read_bytes() == img.read_bytes()


def test_a_zip_member_can_never_leave_the_temporary_directory(tmp_path):
    img = tmp_path / "h.img"
    _image_without_p3(img)
    z = _zip_of(img, "../../evil.img")
    out = tmp_path / "a" / "b"
    out.mkdir(parents=True)
    got = Path(dtr.extract_compressed_image(str(z), str(out), "json", True))
    assert got.parent == out and got.name == "evil.img"
    assert not (tmp_path / "evil.img").exists()


def test_a_zip_with_two_images_is_refused_before_extracting(tmp_path):
    img = tmp_path / "h.img"
    _image_without_p3(img)
    z = tmp_path / "two.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(img, "a.img")
        zf.write(img, "b.img")
    out = tmp_path / "tmp"
    out.mkdir()
    with pytest.raises(RuntimeError, match="iris_detect_failed"):
        dtr.extract_compressed_image(str(z), str(out), "json", True)
    assert list(out.iterdir()) == []


def test_the_engine_extracts_only_hybrid_zips_and_never_in_a_dry_run():
    t = (ROOT / "lib" / "goldendisk.py").read_text(encoding="utf-8")
    assert 'zip_extract = zipfile.is_zipfile(img) and not arch_type.startswith("PURE_APA_NATIVE") and not dry_run' in t
    assert "_extract_compressed_image(img, tmp_ext, out_mode, zip_extract)" in t


def test_a_hybrid_zip_on_a_drive_too_small_is_refused_before_extracting_anything(tmp_path, monkeypatch, capsys):
    img = tmp_path / "h.img"
    n = _image_without_p3(img)
    z = _zip_of(img)
    img.unlink()
    need = (n // 512 + P3_MIN_SECTORS + 1) * 512

    def must_not_extract(*a, **k):
        raise AssertionError("the zip was extracted although the drive cannot hold Partition 3")
    monkeypatch.setattr(gd, "_dtr_extract", must_not_extract)
    code, j = _run_main(monkeypatch, capsys, ["--flash-clean", "--img", str(z), "--dev", "fake", "--confirm", "--json"], need - 512)
    assert code == 3 and j["error_code"] == f"target_too_small_for_part3:need_{need}_dev_{need - 512}"
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".gd_ext_")]      # no temporary left behind


def test_a_zip_bigger_than_the_drive_is_refused_before_extracting_too(tmp_path, monkeypatch, capsys):
    img = tmp_path / "h.img"
    n = _image_without_p3(img)
    z = _zip_of(img)
    img.unlink()
    monkeypatch.setattr(gd, "_dtr_extract", lambda *a, **k: (_ for _ in ()).throw(AssertionError("extracted")))
    code, j = _run_main(monkeypatch, capsys, ["--flash-clean", "--img", str(z), "--dev", "fake", "--confirm", "--json"], n - 512)
    assert code == 3 and j["error_code"].startswith("target_too_small:img_")
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".gd_ext_")]
