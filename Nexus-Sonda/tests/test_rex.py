"""Tests for devkit/rex.py (REX).

They use a volume made by mkfs.exfat (a third-party formatter) and an INDEPENDENT injector of folders and
files; the oracle is fsck.exfat. Run:
    python3 -m pytest tests/test_rex.py -q
"""
import hashlib
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "devkit"))
sys.path.insert(0, str(ROOT / "lib"))
import rex as rx  # noqa: E402
import iris  # noqa: E402

needs_exfat = pytest.mark.skipif(not (shutil.which("mkfs.exfat") and shutil.which("fsck.exfat")),
                                 reason="mkfs.exfat/fsck.exfat (exfatprogs) are missing")
needs_posix = pytest.mark.skipif(os.name != "posix", reason="Linux/POSIX only")
S = 512
TS = (46 << 25) | (1 << 21) | (1 << 16)  # 2026-01-01 00:00:00


def _name_hash(name):
    h = 0
    for b in name.upper().encode("utf-16le"):
        h = (((h & 1) << 15) | (h >> 1)) + b
        h &= 0xFFFF
    return h


def _entry_set(name, is_dir, first, size, nofat, deleted=False):
    n_ent = -(-len(name) // 15)
    sc = 1 + n_ent
    b = bytearray((sc + 1) * 32)
    b[0], b[1] = 0x85, sc
    struct.pack_into("<H", b, 4, 0x10 if is_dir else 0x20)
    struct.pack_into("<III", b, 8, TS, TS, TS)
    b[32], b[33], b[35] = 0xC0, (0x03 if nofat else 0x01), len(name)
    struct.pack_into("<H", b, 36, _name_hash(name))
    struct.pack_into("<Q", b, 40, size)
    struct.pack_into("<I", b, 52, first)
    struct.pack_into("<Q", b, 56, size)
    u = name.encode("utf-16le")
    for i in range(n_ent):
        o = (2 + i) * 32
        b[o] = 0xC1
        b[o + 2 : o + 2 + len(u[i * 30 : (i + 1) * 30])] = u[i * 30 : (i + 1) * 30]
    csum = 0
    for i, x in enumerate(b):
        if i in (2, 3):
            continue
        csum = (((csum & 1) << 15) | (csum >> 1)) + x
        csum &= 0xFFFF
    struct.pack_into("<H", b, 2, csum)
    if deleted:
        for k in range(sc + 1):
            b[k * 32] &= 0x7F
    return bytes(b)


class Injector:
    """Write folders and files into an exFAT volume already formatted by mkfs.exfat."""

    def __init__(self, path):
        self.f = open(path, "r+b")
        boot = self._rd(0, S)
        self.fat_off, self.fat_len, self.heap_off, self.ccount, self.root = struct.unpack_from("<IIIII", boot, 80)
        self.spc = 1 << boot[109]
        self.clus = S * self.spc
        rootdata = self._rd(self._co(self.root), self.clus)
        self.root_end = None
        for off in range(0, self.clus, 32):
            t = rootdata[off]
            if t == 0x81:
                self.bm_first = struct.unpack_from("<I", rootdata, off + 20)[0]
                self.bm_len = struct.unpack_from("<Q", rootdata, off + 24)[0]
            if t == 0x00 and self.root_end is None:
                self.root_end = off
        self.root_buf = bytearray(rootdata)
        self.bitmap = bytearray(self._rd(self._co(self.bm_first), self.bm_len))

    def _rd(self, off, n):
        self.f.seek(off)
        return self.f.read(n)

    def _wr(self, off, data):
        self.f.seek(off)
        self.f.write(data)

    def _co(self, c):
        return (self.heap_off + (c - 2) * self.spc) * S

    def _free(self, c):
        i = c - 2
        return not (self.bitmap[i // 8] >> (i % 8) & 1)

    def alloc(self, n, from_end=False):
        rng = range(self.ccount + 2 - n, 1, -1) if from_end else range(2, self.ccount + 2 - n + 1)
        for start in rng:
            if all(self._free(start + j) for j in range(n)):
                for j in range(n):
                    i = start + j - 2
                    self.bitmap[i // 8] |= 1 << (i % 8)
                return start
        raise RuntimeError("sin_espacio")

    def set_fat(self, c, v):
        self._wr(self.fat_off * S + c * 4, struct.pack("<I", v))

    def write_file(self, size, from_end=False):
        n = -(-size // self.clus)
        first = self.alloc(n, from_end)
        data = bytes((first + i) % 251 for i in range(4096)) * (self.clus // 4096)
        for j in range(n):
            self._wr(self._co(first + j), data)
        return first

    def build_dir(self, node):
        """node: {'dirs': {name: node}, 'files': {name: size}, 'far': {name: size}, 'deleted': [names]}"""
        sets = []
        for name, child in node.get("dirs", {}).items():
            first, size = self.build_dir(child)
            sets.append(_entry_set(name, True, first, size, False))
        for name, size in node.get("files", {}).items():
            sets.append(_entry_set(name, False, self.write_file(size), size, True))
        for name, size in node.get("far", {}).items():
            sets.append(_entry_set(name, False, self.write_file(size, from_end=True), size, True))
        for name in node.get("deleted", []):
            sets.append(_entry_set(name, False, 0, 0, True, deleted=True))
        raw = b"".join(sets)
        return self.place_dir(raw)

    def place_dir(self, raw, root=False):
        n = max(1, -(-len(raw) // self.clus))
        first = self.alloc(n)
        padded = raw + bytes(n * self.clus - len(raw))
        for j in range(n):
            self._wr(self._co(first + j), padded[j * self.clus : (j + 1) * self.clus])
            self.set_fat(first + j, first + j + 1 if j + 1 < n else 0xFFFFFFFF)
        return first, n * self.clus

    def finish(self, root_node):
        sets = []
        for name, child in root_node.get("dirs", {}).items():
            first, size = self.build_dir(child)
            sets.append(_entry_set(name, True, first, size, False))
        for name, size in root_node.get("files", {}).items():
            sets.append(_entry_set(name, False, self.write_file(size), size, True))
        for name in root_node.get("deleted", []):
            sets.append(_entry_set(name, False, 0, 0, True, deleted=True))
        raw = b"".join(sets)
        assert self.root_end + len(raw) <= self.clus
        self.root_buf[self.root_end : self.root_end + len(raw)] = raw
        self._wr(self._co(self.root), bytes(self.root_buf))
        self._wr(self._co(self.bm_first), bytes(self.bitmap))
        self.f.flush()
        self.f.close()


def expected_dirs(node, prefix=""):
    out = set()
    for name, child in node.get("dirs", {}).items():
        full = f"{prefix}/{name}" if prefix else name
        out.add(full)
        out |= expected_dirs(child, full)
    return out


def count_files(node):
    n = len(node.get("files", {})) + len(node.get("far", {}))
    return n + sum(count_files(c) for c in node.get("dirs", {}).values())


def tree(far=True):
    big = {f"SUBDIRECTORY_{i:05d}": {} for i in range(300)}  # 300 x 128 B > 1 cluster de 32K
    return {
        "dirs": {
            "DVD": {"files": {"game1.iso": 200_000}, "dirs": {"SUB": {"files": {"x.bin": 40_000}}}},
            "CD": {}, "POPS": {"files": {"a.vcd": 100_000}}, "APPS": {},
            "ART": {"dirs": {"A1": {"files": {"p.png": 5_000}}}},
            "BIGDIR": {"dirs": big},
            "ISO": ({"far": {"far.bin": 2 * 1024 * 1024}} if far else {"files": {"near.bin": 100_000}}),
        },
        "files": {"readme.txt": 1234},
        "deleted": ["old_deleted.txt"],
    }


def make_source(tmp_path, cluster, vol_mib, far=True, windows_dirs=False):
    vol = tmp_path / "vol.img"
    with open(vol, "wb") as f:
        f.truncate(vol_mib * 1024 * 1024)
    subprocess.run(["mkfs.exfat", "-c", cluster, "-L", "NEXUS", str(vol)], check=True, capture_output=True)
    node = tree(far)
    if windows_dirs:   # what Windows leaves on a volume it has mounted, plus a look-alike name that must be kept
        node["dirs"]["System Volume Information"] = {"files": {"WPSettings.dat": 12}}
        node["dirs"]["$RECYCLE.BIN"] = {"dirs": {"S-1-5-21-1": {}}}
        node["dirs"]["ART"]["dirs"]["System Volume Information"] = {}
    inj = Injector(vol)
    inj.finish(node)
    chk = subprocess.run(["fsck.exfat", "-n", str(vol)], capture_output=True, text=True)
    assert chk.returncode == 0, "el inyector produjo un volumen que fsck rechaza:\n" + chk.stdout + chk.stderr
    # fake disk: 8 MiB APA region + volume, with APA header and p3 in the MBR
    apa = 16384
    disk = tmp_path / "source.img"
    vol_sectors = vol.stat().st_size // S
    sec0 = bytearray(S)
    sec0[4:8] = b"APA\x00"
    struct.pack_into("<B3sB3sII", sec0, 446 + 32, 0, b"\xfe\xff\xff", 7, b"\xfe\xff\xff", apa, vol_sectors)
    sec0[510:512] = b"\x55\xaa"
    with open(disk, "wb") as d:
        d.write(sec0)
        d.write(bytes((i * 7) % 256 for i in range(S)) * (apa - 1))
        with open(vol, "rb") as v:
            shutil.copyfileobj(v, d, 8 << 20)
    iris.baliza_fix_checksum(str(disk), "nexus")
    return disk, node, apa


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


@pytest.mark.parametrize("cluster,vol_mib", [("32K", 2048), ("4K", 512)])
@needs_exfat
def test_folders_only_shrinks_and_passes_fsck(tmp_path, cluster, vol_mib):
    disk, node, apa = make_source(tmp_path, cluster, vol_mib, far=True)
    before = sha(disk)
    img, blob = tmp_path / "out.img", tmp_path / "out.bin"
    assert rx.run([str(disk), "--image", str(img), "--blob", str(blob)]) == 0
    assert sha(disk) == before, "the source must never change"
    assert subprocess.run(["fsck.exfat", "-n", str(blob)], capture_output=True).returncode == 0
    assert blob.stat().st_size < vol_mib * 1024 * 1024 // 8  # the trailing file does not drag the volume along
    assert img.stat().st_size == apa * S + blob.stat().st_size
    fd = os.open(blob, os.O_RDONLY)
    try:
        v = rx.Vol(fd, 0, blob.stat().st_size)
        dirs, files, info = rx.walk(v)
    finally:
        os.close(fd)
    assert set(dirs) - {""} == expected_dirs(node)
    assert files == [] and info["label"] == "NEXUS"
    res = iris.inspect_target(str(img))
    assert res["architecture"] == "HYBRID_APA_EXFAT" and res["checksum_status"] == "valid"
    assert res["part3_present"] and res["part3_has_data"]
    assert res["mbr_partitions"][-1]["sectors"] == blob.stat().st_size // S


@needs_exfat
def test_keep_files_roundtrip(tmp_path):
    disk, node, _ = make_source(tmp_path, "32K", 1024, far=False)
    blob = tmp_path / "out.bin"
    assert rx.run([str(disk), "--blob", str(blob), "--keep-files"]) == 0
    assert subprocess.run(["fsck.exfat", "-n", str(blob)], capture_output=True).returncode == 0
    fd = os.open(blob, os.O_RDONLY)
    try:
        v = rx.Vol(fd, 0, blob.stat().st_size)
        dirs, files, _ = rx.walk(v)
    finally:
        os.close(fd)
    assert len(files) == count_files(node)


@needs_exfat
def test_keep_files_refuses_when_too_big(tmp_path):
    disk, _, _ = make_source(tmp_path, "32K", 2048, far=True)
    with pytest.raises(rx.RexError, match="output_too_large"):
        rx.run([str(disk), "--blob", str(tmp_path / "o.bin"), "--keep-files", "--max-blob-mib", "1"])
    assert not (tmp_path / "o.bin").exists() and not (tmp_path / "o.bin.part").exists()


@needs_exfat
def test_never_overwrites_and_leaves_no_partial(tmp_path):
    disk, _, _ = make_source(tmp_path, "32K", 1024, far=False)
    out = tmp_path / "exists.img"
    out.write_bytes(b"x")
    with pytest.raises(rx.RexError, match="output_already_exists"):
        rx.run([str(disk), "--image", str(out)])
    assert out.read_bytes() == b"x"
    with pytest.raises(rx.RexError, match="output_cannot_be_the_source"):
        rx.run([str(disk), "--image", str(disk)])


@needs_exfat
def test_spare_clusters_are_free_and_fsck_clean(tmp_path):
    disk, _, _ = make_source(tmp_path, "32K", 1024, far=False)
    a, b = tmp_path / "a.bin", tmp_path / "b.bin"
    rx.run([str(disk), "--blob", str(a)])
    rx.run([str(disk), "--blob", str(b), "--spare-clusters", "64"])
    assert b.stat().st_size > a.stat().st_size
    assert subprocess.run(["fsck.exfat", "-n", str(b)], capture_output=True).returncode == 0


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() != 0, reason="necesita root para cambiar el propietario")
@needs_exfat
def test_output_goes_to_the_sudo_user(tmp_path, monkeypatch):
    """With "sudo rex.py" the output must belong to the user who ran sudo, not root; without sudo it is left alone."""
    disk, _, _ = make_source(tmp_path, "32K", 1024, far=False)
    monkeypatch.setenv("SUDO_UID", "1234")
    monkeypatch.setenv("SUDO_GID", "2345")
    img, blob = tmp_path / "a.img", tmp_path / "a.bin"
    assert rx.run([str(disk), "--image", str(img), "--blob", str(blob), "--no-fsck"]) == 0
    for f in (img, blob):
        st = f.stat()
        assert (st.st_uid, st.st_gid) == (1234, 2345), f
    monkeypatch.delenv("SUDO_UID")
    monkeypatch.delenv("SUDO_GID")
    img2 = tmp_path / "b.img"
    assert rx.run([str(disk), "--image", str(img2), "--no-fsck"]) == 0
    assert img2.stat().st_uid == 0


# ---------------------------------------------------------------- partitions, mounts and the output guard
def test_is_part_of_never_matches_a_sibling_disk():
    assert rx._is_part_of("/dev/sda", "/dev/sda")
    assert rx._is_part_of("/dev/sda1", "/dev/sda")
    assert rx._is_part_of("/dev/nvme0n1p2", "/dev/nvme0n1")
    assert rx._is_part_of("/dev/mmcblk0p1", "/dev/mmcblk0")
    assert not rx._is_part_of("/dev/sdab", "/dev/sda")       # another disk
    assert not rx._is_part_of("/dev/sdb1", "/dev/sda")
    assert not rx._is_part_of("/dev/sda1x", "/dev/sda")


def test_mounted_partitions_only_lists_that_disk():
    mounts = [("/dev/sdb1", "/media/x"), ("/dev/sdb3", "/media/my disk"), ("/dev/sdbb1", "/media/y"),
              ("tmpfs", "/tmp"), ("/dev/sda1", "/")]
    got = rx._mounted_partitions("/dev/sdb", mounts)
    assert got == [("/dev/sdb1", "/media/x"), ("/dev/sdb3", "/media/my disk")]


def _fake_sysfs(root, disks):
    """disks: {"sda": (8, 0, [("sda1", 1)])} -> /sys/dev/block/<maj>:<min> links to .../sda[/sda1] with 'dev' and 'partition' files."""
    for name, (maj, mn, parts) in disks.items():
        d = root / "devices" / name
        d.mkdir(parents=True)
        (d / "dev").write_text(f"{maj}:{mn}\n")
        (root / "block").mkdir(exist_ok=True)
        os.symlink(d, root / "block" / f"{maj}:{mn}")
        for pname, pn in parts:
            pd = d / pname
            pd.mkdir()
            (pd / "dev").write_text(f"{maj}:{mn + pn}\n")
            (pd / "partition").write_text(str(pn))
            os.symlink(pd, root / "block" / f"{maj}:{mn + pn}")
    return str(root / "block")


@needs_posix
def test_same_disk_resolves_partitions_to_their_disk(tmp_path):
    sysroot = _fake_sysfs(tmp_path, {"sda": (8, 0, [("sda1", 1), ("sda3", 3)]), "sdb": (8, 16, [("sdb1", 1)])})
    mk = os.makedev
    assert rx._same_disk(mk(8, 3), mk(8, 0), sysroot)        # a partition and its own disk
    assert rx._same_disk(mk(8, 1), mk(8, 3), sysroot)        # two partitions of the same disk
    assert not rx._same_disk(mk(8, 17), mk(8, 0), sysroot)   # another disk
    assert not rx._same_disk(mk(9, 9), mk(8, 0), sysroot)    # unknown device: never claims "same"
    assert not rx._same_disk(mk(9, 9), mk(9, 8), sysroot)    # two unknown devices are not "the same disk" either


# ---------------------------------------------------------------- interactive mode (no real disk is touched)
class _Script:
    def __init__(self, *answers):
        self.answers, self.asked, self.said = list(answers), [], []

    def input(self, prompt=""):
        self.asked.append(prompt)
        return self.answers.pop(0)

    def say(self, msg=""):
        self.said.append(msg)


DISKS = [{"path": "/dev/sdb", "size_human": "29.8 GiB", "model": "microSD", "transport": "USB"},
         {"path": "/dev/sdc", "size_human": "500 GiB", "model": "HDD", "transport": "USB"}]
HYBRID = {"architecture": "HYBRID_APA_EXFAT", "part3_present": True, "part3_has_folders": True, "part3_label": "nexus", "profile": "nexus"}


class _Runner:
    def __init__(self, rc=0):
        self.calls, self.rc = [], rc

    def __call__(self, cmd, **kw):
        self.calls.append(cmd)
        return type("R", (), {"returncode": self.rc, "stdout": "", "stderr": "target is busy"})()


def _wizard(s, det=HYBRID, mounts=None, runner=None, disks=DISKS, windows=False):   # these tests are about the Linux flow, on any host
    state = {"mounts": list(mounts or [])}
    r = runner or _Runner()
    def mounts_fn():
        return list(state["mounts"]) if r.rc == 0 and not r.calls else ([] if r.rc == 0 else list(state["mounts"]))
    return rx.wizard(input_fn=s.input, say=s.say, disks=disks, mounts_fn=mounts_fn, runner=r,
                     inspect=lambda p: dict(det), cwd="/work", windows=windows), r


def test_wizard_happy_path_without_mounts():
    s = _Script("1", "", "y")
    argv, r = _wizard(s)
    assert argv == ["/dev/sdb", "--image", os.path.join("/work", "rex_nexus.img")]
    assert r.calls == []                                     # nothing to unmount


def test_wizard_asks_before_unmounting_and_only_that_disk():
    s = _Script("1", "y", "/tmp/out.img", "y")
    argv, r = _wizard(s, mounts=[("/dev/sdb1", "/media/a"), ("/dev/sdb3", "/media/b"), ("/dev/sdc1", "/media/other")])
    assert argv == ["/dev/sdb", "--image", "/tmp/out.img"]
    assert r.calls == [["umount", "/dev/sdb3"], ["umount", "/dev/sdb1"]]   # plain umount, never -f / -l, other disk untouched
    assert any("must be unmounted" in q for q in s.asked)


def test_wizard_declining_the_unmount_stops_without_touching_anything():
    s = _Script("1", "n")
    argv, r = _wizard(s, mounts=[("/dev/sdb1", "/media/a")])
    assert argv is None and r.calls == []


def test_wizard_stops_if_umount_fails():
    s = _Script("1", "y")
    argv, r = _wizard(s, mounts=[("/dev/sdb1", "/media/a")], runner=_Runner(rc=32))
    assert argv is None and len(r.calls) == 1
    assert any("could not unmount" in m for m in s.said)


def test_wizard_rejects_a_drive_that_is_not_hybrid_apa():
    s = _Script("1")
    argv, _ = _wizard(s, det={"architecture": "UNKNOWN_OR_NON_APA", "part3_present": False})
    assert argv is None


def test_wizard_warns_when_there_are_no_folders_and_needs_a_yes():
    det = dict(HYBRID, part3_has_folders=False)
    assert _wizard(_Script("1", "n"), det=det)[0] is None
    assert _wizard(_Script("1", "y", "", "y"), det=det)[0] == ["/dev/sdb", "--image", os.path.join("/work", "rex_nexus.img")]


def test_wizard_cancel_and_bad_input():
    assert _wizard(_Script(""))[0] is None
    assert _wizard(_Script("7"))[0] is None
    assert _wizard(_Script("x"))[0] is None
    assert _wizard(_Script("1", "", "n"))[0] is None         # last confirmation declined
    assert _wizard(_Script(), disks=[])[0] is None           # no drives at all


def test_without_a_terminal_a_source_is_required(monkeypatch):
    monkeypatch.setattr(sys.stdin, "isatty", lambda: False)
    with pytest.raises(SystemExit):
        rx.run([])


@needs_posix
def test_a_source_without_a_valid_mbr_gives_a_clear_error(tmp_path):
    junk = tmp_path / "junk.img"
    junk.write_bytes(os.urandom(4096))
    with pytest.raises(rx.RexError, match="not_an_apa_exfat_source"):
        rx.run([str(junk), "--image", str(tmp_path / "o.img")])
    assert not (tmp_path / "o.img").exists() and not (tmp_path / "o.img.part").exists()


@pytest.mark.skipif(not (hasattr(os, "geteuid") and os.geteuid() == 0 and shutil.which("losetup") and shutil.which("mkfs.ext4")),
                    reason="needs root, losetup and mkfs.ext4")
def test_output_on_the_drive_being_read_is_refused(tmp_path):
    """Real block device: a mounted loop drive is the source and the output would land on it."""
    img = tmp_path / "d.img"
    with open(img, "wb") as f:
        f.truncate(64 * 1024 * 1024)
    loop = subprocess.run(["losetup", "-f", "--show", str(img)], capture_output=True, text=True).stdout.strip()
    if not loop:
        pytest.skip("no loop devices")
    mnt = tmp_path / "m"
    mnt.mkdir()
    try:
        subprocess.run(["mkfs.ext4", "-q", loop], check=True)
        if subprocess.run(["mount", loop, str(mnt)], capture_output=True).returncode != 0:
            pytest.skip("cannot mount here")
        try:
            with pytest.raises(rx.RexError, match="output_is_on_the_drive_being_read"):
                rx.run([loop, "--image", str(mnt / "out.img"), "--allow-mounted"])
            assert not (mnt / "out.img").exists() and not (mnt / "out.img.part").exists()
        finally:
            subprocess.run(["umount", str(mnt)], capture_output=True)
    finally:
        subprocess.run(["losetup", "-d", loop], capture_output=True)
