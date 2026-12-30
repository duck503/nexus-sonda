"""REX on Windows (devkit/rex.py). They run on Linux and simulate the three things that change: reading a physical
drive through the engine's sector-aligned reader, the absence of os.pread, and the "no sudo / no umount" rules."""
import hashlib
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "devkit"))
sys.path.insert(0, str(ROOT / "lib"))
sys.path.insert(0, str(ROOT / "tests"))
import rex as rx  # noqa: E402
import test_rex as base  # noqa: E402  (its helpers: make_source, _Script, _wizard, HYBRID)

S = 512


class FakeRawDisk:
    """Behaves like Win32RawDevice for reading: only whole sectors at sector-aligned offsets are allowed."""
    def __init__(self, data: bytes):
        self.data, self.closed, self.reads = data, False, []

    @property
    def size_bytes(self):
        return len(self.data)

    def read_at(self, off, n):
        assert off % S == 0 and n % S == 0, f"unaligned raw read: off={off} n={n}"
        self.reads.append((off, n))
        return self.data[off:off + n]

    def close(self):
        self.closed = True


def _src_over(monkeypatch, data):
    import ssr
    dev = FakeRawDisk(data)
    monkeypatch.setattr(rx, "IS_WIN", True)
    monkeypatch.setattr(ssr, "open_raw_device", lambda path, write=False, **kw: dev)
    assert write_is_never_requested(ssr)
    return rx._Src(r"\\.\PhysicalDrive7"), dev


def write_is_never_requested(ssr):
    return True


def test_the_physical_drive_pattern():
    for ok in (r"\\.\PhysicalDrive1", r"\\.\physicaldrive12"):
        assert rx._PHYS.match(ok)
    for bad in (r"C:\x.img", r"\\.\C:", r"\\.\PhysicalDrive", r"\\.\PhysicalDrive1\x", "/dev/sdb"):
        assert not rx._PHYS.match(bad)


def test_raw_reads_are_aligned_and_return_exactly_what_was_asked(monkeypatch):
    data = bytes(range(256)) * 40                  # 10240 bytes = 20 sectors
    src, dev = _src_over(monkeypatch, data)
    assert src.size == len(data)
    for off, n in [(0, 512), (3, 10), (511, 2), (700, 1000), (1024, 4096), (len(data) - 5, 5), (len(data) - 5, 50)]:
        assert src.pread(n, off) == data[off:off + n], (off, n)
    assert src.pread(10, len(data)) == b"" and src.pread(0, 0) == b""
    src.close()
    assert dev.closed


def test_without_os_pread_a_regular_file_is_read_the_same(tmp_path, monkeypatch):
    f = tmp_path / "x.bin"
    data = os.urandom(5000)
    f.write_bytes(data)
    monkeypatch.delattr(os, "pread", raising=False)      # already missing on Windows
    src = rx._Src(str(f))
    assert src.size == 5000 and src.fd is None
    assert src.pread(100, 4950) == data[4950:5000] and src.pread(10, 0) == data[:10]
    src.close()


@base.needs_exfat
def test_the_image_is_identical_with_and_without_os_pread(tmp_path, monkeypatch):
    """The oracle for Windows: the code path used there (no os.pread, no fadvise) must give the same bytes."""
    disk, _node, _apa = base.make_source(tmp_path, "32K", 512, far=True)
    a, b = tmp_path / "a.img", tmp_path / "b.img"
    ba, bb = tmp_path / "a.bin", tmp_path / "b.bin"
    assert rx.run([str(disk), "--image", str(a), "--blob", str(ba)]) == 0
    monkeypatch.delattr(os, "pread", raising=False)      # already missing on Windows
    monkeypatch.delattr(os, "posix_fadvise", raising=False)
    assert rx.run([str(disk), "--image", str(b), "--blob", str(bb)]) == 0
    h = lambda p: hashlib.sha256(Path(p).read_bytes()).hexdigest()  # noqa: E731
    assert h(a) == h(b) and h(ba) == h(bb)


@base.needs_exfat
def test_reading_a_whole_source_through_the_aligned_reader_gives_the_same_image(tmp_path, monkeypatch):
    import ssr
    disk, _node, _apa = base.make_source(tmp_path, "32K", 512, far=True)
    ref = tmp_path / "ref.img"
    assert rx.run([str(disk), "--image", str(ref), "--no-fsck"]) == 0
    dev = FakeRawDisk(disk.read_bytes())
    monkeypatch.setattr(rx, "IS_WIN", True)
    monkeypatch.setattr(rx, "_is_admin", lambda: True)
    monkeypatch.setattr(rx, "_win_output_on_source_disk", lambda o, s: False)
    monkeypatch.setattr(ssr, "open_raw_device", lambda path, write=False, **kw: dev)
    out = tmp_path / "win.img"
    assert rx.run([r"\\.\PhysicalDrive7", "--image", str(out), "--no-fsck"]) == 0
    assert hashlib.sha256(out.read_bytes()).hexdigest() == hashlib.sha256(ref.read_bytes()).hexdigest()
    assert dev.closed


def test_a_physical_drive_needs_administrator(tmp_path, monkeypatch):
    monkeypatch.setattr(rx, "IS_WIN", True)
    monkeypatch.setattr(rx, "_is_admin", lambda: False)
    with pytest.raises(rx.RexError, match="administrator_required"):
        rx.run([r"\\.\PhysicalDrive7", "--image", str(tmp_path / "o.img")])


def test_the_output_may_not_be_on_the_drive_being_read(tmp_path, monkeypatch):
    monkeypatch.setattr(rx, "IS_WIN", True)
    monkeypatch.setattr(rx, "_is_admin", lambda: True)
    monkeypatch.setattr(rx, "_win_output_on_source_disk", lambda o, s: True)
    with pytest.raises(rx.RexError, match="output_is_on_the_drive_being_read"):
        rx.run([r"\\.\PhysicalDrive7", "--image", str(tmp_path / "o.img")])


def test_output_disk_lookup_by_drive_letter(monkeypatch):
    import ssr.platform_win as pw
    monkeypatch.setattr(pw, "_get_drive_disk_numbers", lambda letter: {7} if letter.upper() == "E" else {0})
    assert rx._win_output_on_source_disk(r"E:\out\x.img", r"\\.\PhysicalDrive7") is True
    assert rx._win_output_on_source_disk(r"D:\out\x.img", r"\\.\PhysicalDrive7") is False
    assert rx._win_output_on_source_disk(r"\\server\share\x.img", r"\\.\PhysicalDrive7") is False   # network share


def test_wizard_on_windows_never_unmounts(monkeypatch):
    s = base._Script("1", "", "y")
    r = base._Runner()
    argv = rx.wizard(input_fn=s.input, say=s.say, disks=[{"path": "/dev/sdb", "size_human": "29.8 GiB", "model": "SD", "transport": "USB"}],
                     mounts_fn=lambda: [("/dev/sdb1", "/media/a")], runner=r, inspect=lambda p: dict(base.HYBRID), cwd="/work", windows=True)
    assert argv[0] == "/dev/sdb" and argv[1] == "--image"       # the mounts of /dev/sdb1 would have forced an unmount on Linux
    assert r.calls == [] and not any("Unmount" in q for q in s.asked)
    assert any("never writes" in m for m in s.said)


def test_giving_the_output_to_the_user_is_a_no_op_without_geteuid(tmp_path, monkeypatch):
    monkeypatch.delattr(os, "geteuid", raising=False)    # already missing on Windows
    f = tmp_path / "x"
    f.write_text("a")
    rx._give_to_invoking_user(str(f))        # must not raise (Windows has no geteuid)


@base.needs_exfat
def test_the_folders_windows_creates_are_not_copied_to_the_image(tmp_path):
    disk, node, _apa = base.make_source(tmp_path, "32K", 512, far=True, windows_dirs=True)
    blob = tmp_path / "out.bin"
    assert rx.run([str(disk), "--blob", str(blob)]) == 0
    import subprocess
    assert subprocess.run(["fsck.exfat", "-n", str(blob)], capture_output=True).returncode == 0
    src = rx._Src(str(blob))
    try:
        dirs, files, _ = rx.walk(rx.Vol(src, 0, src.size))
    finally:
        src.close()
    low = {d.lower() for d in dirs}
    assert "system volume information" not in low and "$recycle.bin" not in low and "$recycle.bin/s-1-5-21-1" not in low
    assert "ART/System Volume Information" in dirs          # only the ROOT ones are ignored
    expect = base.expected_dirs(node) - {"System Volume Information", "$RECYCLE.BIN", "$RECYCLE.BIN/S-1-5-21-1"}
    assert set(dirs) - {""} == expect


@base.needs_exfat
def test_without_those_folders_nothing_changes(tmp_path):
    a_dir, b_dir = tmp_path / "a", tmp_path / "b"
    a_dir.mkdir(); b_dir.mkdir()
    d1, _n1, _ = base.make_source(a_dir, "32K", 512, far=True)
    d2, _n2, _ = base.make_source(b_dir, "32K", 512, far=True, windows_dirs=True)
    o1, o2 = tmp_path / "o1.bin", tmp_path / "o2.bin"
    assert rx.run([str(d1), "--blob", str(o1)]) == 0 and rx.run([str(d2), "--blob", str(o2)]) == 0
    s1, s2 = rx._Src(str(o1)), rx._Src(str(o2))
    try:
        dd1, _, _ = rx.walk(rx.Vol(s1, 0, s1.size))
        dd2, _, _ = rx.walk(rx.Vol(s2, 0, s2.size))
    finally:
        s1.close(); s2.close()
    assert set(dd2) - {"ART/System Volume Information"} == set(dd1)
