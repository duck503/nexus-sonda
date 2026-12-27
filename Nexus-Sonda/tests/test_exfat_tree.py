"""Lector del arbol de carpetas exFAT (plantillas .bin y estructura de imagenes integradas).

Los volumenes de prueba se construyen byte a byte en memoria con un constructor independiente del formateador,
asi se ejercitan casos que el formateador del proyecto nunca genera: carpetas de varios clusters con cadena FAT,
carpetas contiguas (NoFatChain), bucles en la FAT y volumenes grandes con el monton de clusters lejos del inicio.
"""
import os
import struct
import sys
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "lib"))

from ssr import exfat  # noqa: E402
from ssr.exfat import (TREE_MAX_DIRS, format_exfat_partition, load_exfat_template, parse_exfat_vbr_tree,  # noqa: E402
                       read_exfat_tree, read_existing_part3_tree)


def _set(name, first=0, size=0, is_dir=True, nofat=False):
    n_ent = -(-len(name) // 15)
    sc = 1 + n_ent
    b = bytearray((sc + 1) * 32)
    b[0], b[1] = 0x85, sc
    struct.pack_into("<H", b, 4, 0x10 if is_dir else 0x20)
    b[32], b[33], b[35] = 0xC0, (0x03 if nofat else 0x01), len(name)
    struct.pack_into("<I", b, 52, first)
    struct.pack_into("<Q", b, 56, size)
    u = name.encode("utf-16le")
    for i in range(n_ent):
        o = (2 + i) * 32
        b[o] = 0xC1
        b[o + 2 : o + 2 + len(u[i * 30 : (i + 1) * 30])] = u[i * 30 : (i + 1) * 30]
    return bytes(b)


def _label(text):
    b = bytearray(32)
    b[0], b[1] = 0x83, len(text)
    b[2 : 2 + len(text) * 2] = text.encode("utf-16le")
    return bytes(b)


class MemVolume:
    """Volumen exFAT minimo en memoria (clusters de 4 KiB, sectores de 512 B)."""

    def __init__(self, nclus=600, spc=8, root=2):
        self.spc, self.clus, self.nclus = spc, 512 * spc, nclus
        fat_len = -(-((nclus + 2) * 4) // 512)
        self.fat_off = 24
        self.heap_off = -(-(self.fat_off + fat_len) // spc) * spc
        self.b = bytearray((self.heap_off + nclus * spc) * 512)
        self.b[3:11] = b"EXFAT   "
        struct.pack_into("<IIIII", self.b, 80, self.fat_off, fat_len, self.heap_off, nclus, root)
        self.b[108], self.b[109] = 9, spc.bit_length() - 1

    def fat(self, c, v):
        struct.pack_into("<I", self.b, self.fat_off * 512 + c * 4, v)

    def write_dir(self, clusters, raw, chained=True):
        assert len(raw) <= len(clusters) * self.clus
        for i, c in enumerate(clusters):
            off = (self.heap_off + (c - 2) * self.spc) * 512
            part = raw[i * self.clus : (i + 1) * self.clus]
            self.b[off : off + len(part)] = part
            if chained:
                self.fat(c, clusters[i + 1] if i + 1 < len(clusters) else 0xFFFFFFFF)

    def reader(self):
        data = bytes(self.b)
        return lambda off, n: data[off : off + n]


def sample_volume():
    v = MemVolume()
    root = [_label("DEVLAB")]
    root += [_set(f"F{i:02d}") for i in range(60)]           # 60 x 96 B > un cluster de 4 KiB: la raiz ocupa 2 clusters
    root += [_set(".oculta"), _set("System Volume Information"), _set("MALO:NOMBRE"), _set("fichero.txt", is_dir=False)]
    root += [_set("NOFAT", first=10, size=2 * v.clus, nofat=True), _set("CHAINED", first=20)]
    v.write_dir([2, 3], b"".join(root))
    v.write_dir([10, 11], b"".join(_set(f"SUB{i:02d}") for i in range(50)), chained=False)   # contigua, sin FAT
    v.write_dir([20, 25], b"".join(_set(f"SUB{i:02d}") for i in range(50)))                  # cadena FAT no contigua
    exp = {f"F{i:02d}" for i in range(60)} | {"NOFAT", "CHAINED"}
    exp |= {f"NOFAT/SUB{i:02d}" for i in range(50)} | {f"CHAINED/SUB{i:02d}" for i in range(50)}
    return v, exp


class TestTreeReader(unittest.TestCase):
    def test_multi_cluster_fat_chain_and_nofatchain_directories(self):
        v, exp = sample_volume()
        lbl, dirs, clus = read_exfat_tree(v.reader())
        self.assertEqual(lbl, "DEVLAB")
        self.assertEqual(clus, 4096)
        self.assertEqual(set(dirs), exp)
        self.assertEqual(len(dirs), len(exp))             # sin duplicados

    def test_names_that_exfat_forbids_or_hides_are_ignored(self):
        v, _ = sample_volume()
        _, dirs, _ = read_exfat_tree(v.reader())
        for bad in (".oculta", "System Volume Information", "MALO:NOMBRE", "fichero.txt"):
            self.assertNotIn(bad, dirs)

    def test_legacy_in_memory_entry_point_still_works(self):
        v, exp = sample_volume()
        lbl, dirs, _ = parse_exfat_vbr_tree(bytes(v.b))
        self.assertEqual((lbl, set(dirs)), ("DEVLAB", exp))

    def test_template_bin_file(self):
        v, exp = sample_volume()
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "t.bin"
            p.write_bytes(bytes(v.b))
            lbl, dirs, clus = load_exfat_template(str(p))
        self.assertEqual((lbl, set(dirs), clus), ("DEVLAB", exp, 4096))

    def test_fat_loop_does_not_hang(self):
        v = MemVolume()
        v.write_dir([2, 3], _label("X") + _set("A") + _set("B"))
        v.fat(3, 2)                                     # 2 -> 3 -> 2 ...
        lbl, dirs, _ = read_exfat_tree(v.reader())
        self.assertEqual((lbl, dirs), ("X", ["A", "B"]))

    def test_directory_pointing_to_itself_terminates(self):
        v = MemVolume()
        v.write_dir([2], _label("X") + _set("LOOP", first=2))
        lbl, dirs, _ = read_exfat_tree(v.reader())
        self.assertEqual(dirs, ["LOOP"])

    def test_garbage_and_short_reads_return_empty(self):
        self.assertEqual(read_exfat_tree(lambda o, n: b"")[:2], ("", []))
        self.assertEqual(read_exfat_tree(lambda o, n: os.urandom(n))[:2], ("", []))
        v, _ = sample_volume()
        cut = bytes(v.b)[: v.heap_off * 512 + 4096]     # imagen cortada justo despues del primer cluster
        lbl, dirs, _ = read_exfat_tree(lambda o, n: cut[o : o + n])
        self.assertTrue(set(dirs) <= {f"F{i:02d}" for i in range(60)} | {"NOFAT", "CHAINED"})

    def test_directory_count_is_capped_and_reported(self):
        n = TREE_MAX_DIRS + 500
        v = MemVolume(nclus=400)
        sets = [_label("BIG")] + [_set(f"D{i:05d}") for i in range(n)]    # 96 B cada una: ~ 120 clusters de 4 KiB
        v.write_dir(list(range(2, 2 + 130)), b"".join(sets))
        info = {}
        _, dirs, _ = read_exfat_tree(v.reader(), 0, info)
        self.assertEqual(len(dirs), TREE_MAX_DIRS)
        self.assertTrue(info["truncated"])


@unittest.skipIf(os.name == "nt", "usa ficheros como dispositivos (solo POSIX)")
class TestLargeVolume(unittest.TestCase):
    """El monton de clusters de un volumen grande empieza a decenas de MiB: antes no se leia nada pasados ~160 GiB."""

    def _check(self, gib):
        from ssr.rawdev import open_raw_device
        size = gib * 1024 ** 3
        start = 16384
        folders = ["DVD", "CD", "MIS_JUEGOS/PS2", "PSBBN_BACKUP"]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "disk.img"
            with open(p, "wb") as f:
                f.truncate(size)
            sec0 = bytearray(512)
            struct.pack_into("<B3sB3sII", sec0, 446 + 32, 0, b"\xfe\xff\xff", 7, b"\xfe\xff\xff", start, size // 512 - start)
            sec0[510:512] = b"\x55\xaa"
            with open_raw_device(str(p), write=True) as dev:
                dev.seek(0)
                dev.write_aligned(bytes(sec0) + bytes(512 * 7))
                format_exfat_partition(dev, start, size // 512 - start, label="MIDISCO", folders=folders)
            with open_raw_device(str(p), write=False) as dev:
                lbl, dirs = read_existing_part3_tree(dev)
        self.assertEqual(lbl, "MIDISCO")
        self.assertEqual(set(dirs), {"DVD", "CD", "MIS_JUEGOS", "MIS_JUEGOS/PS2", "PSBBN_BACKUP"})

    def test_62_gib(self):
        self._check(62)

    def test_240_gib(self):
        self._check(240)

    def test_500_gib(self):
        self._check(500)


def _disk_with_volume(tmp, vol: MemVolume, p3_start=2048):
    """Fichero con MBR (particion 3 en p3_start) y el volumen en memoria colocado ahi."""
    path = Path(tmp) / "d.img"
    sec0 = bytearray(512)
    struct.pack_into("<B3sB3sII", sec0, 446 + 32, 0, b"\xfe\xff\xff", 7, b"\xfe\xff\xff", p3_start, len(vol.b) // 512)
    sec0[510:512] = b"\x55\xaa"
    with open(path, "wb") as f:
        f.write(sec0)
        f.seek(p3_start * 512)
        f.write(bytes(vol.b))
        f.write(bytes(65536))
    return path


class TestIrisFolderSignal(unittest.TestCase):
    """part3_has_folders: la senal de que una imagen trae su propia estructura (la etiqueta y los ficheros no cuentan)."""

    def _detect(self, entries):
        import iris
        v = MemVolume()
        v.write_dir([2], b"".join(entries))
        with tempfile.TemporaryDirectory() as d:
            r = iris.inspect_target(str(_disk_with_volume(d, v)), full_chain=False)
        return r["part3_present"], r["part3_has_data"], r["part3_has_folders"]

    def test_folders_are_the_signal(self):
        self.assertEqual(self._detect([_label("X"), _set("DVD"), _set("CD")]), (True, True, True))

    def test_folder_after_files_is_still_found(self):
        self.assertEqual(self._detect([_label("X"), _set("a.txt", is_dir=False), _set("b.bin", is_dir=False), _set("POPS")]), (True, True, True))

    def test_a_loose_file_is_not_a_layout(self):
        self.assertEqual(self._detect([_label("X"), _set("LEEME.txt", is_dir=False)]), (True, True, False))

    def test_empty_volume_is_not_a_layout(self):
        self.assertEqual(self._detect([_label("X")]), (True, False, False))

    def test_hidden_and_system_folders_do_not_count(self):
        self.assertEqual(self._detect([_label("X"), _set("System Volume Information"), _set(".Trash-1000")]), (True, True, False))


class TestGuiDecision(unittest.TestCase):
    """La GUI solo evita preguntar si la imagen trae carpetas; un fichero suelto o una exFAT vacia piden perfil o plantilla."""

    def setUp(self):
        # Solo se ejercita la rama que decide (no dibuja nada): si este entorno no tiene tkinter, se importa con un sustituto vacio.
        import types
        self._added = []
        try:
            import tkinter  # noqa: F401
        except ImportError:
            for name in ("tkinter", "tkinter.messagebox", "tkinter.filedialog"):
                if name not in sys.modules:
                    sys.modules[name] = types.ModuleType(name)
                    self._added.append(name)
            sys.modules["tkinter"].messagebox = sys.modules["tkinter.messagebox"]
            sys.modules["tkinter"].filedialog = sys.modules["tkinter.filedialog"]
        sys.path.insert(0, str(ROOT / "gui"))
        for m in ("workers", "config"):
            sys.modules.pop(m, None)
        import workers
        self.workers = workers

    def tearDown(self):
        for name in self._added + ["workers", "config"]:
            sys.modules.pop(name, None)
        if str(ROOT / "gui") in sys.path:
            sys.path.remove(str(ROOT / "gui"))

    def plan(self, det):
        return self.workers.resolve_custom_iris_plan(None, det, lambda k, d, **kw: d)

    def test_pure_apa_passes(self):
        self.assertEqual(self.plan({"architecture": "PURE_APA_NATIVE"})["flag"], "--flash")

    def test_hybrid_with_folders_passes_without_asking(self):
        p = self.plan({"architecture": "HYBRID_APA_EXFAT", "profile": "nexus", "part3_has_data": True, "part3_has_folders": True})
        self.assertEqual((p["action"], p["flag"]), ("flash", "--flash-custom"))

    def test_hybrid_with_only_a_file_does_not_pass(self):
        asked = []
        self.workers.tk = type("TkStop", (), {"Toplevel": staticmethod(lambda *a, **k: asked.append("dialogo") or (_ for _ in ()).throw(RuntimeError("pregunta")))})
        with self.assertRaises(RuntimeError):
            self.plan({"architecture": "HYBRID_APA_EXFAT", "profile": "nexus", "part3_has_data": True, "part3_has_folders": False})
        self.assertEqual(asked, ["dialogo"])      # con perfil conocido: abre el dialogo perfil / plantilla

    def test_hybrid_with_unknown_profile_asks_for_a_template(self):
        asked = []
        self.workers.pick_file = lambda *a, **k: asked.append("selector") or ""
        p = self.plan({"architecture": "HYBRID_APA_EXFAT", "profile": "unknown", "part3_has_data": True, "part3_has_folders": False})
        self.assertEqual((p["action"], asked), ("cancel", ["selector"]))      # pide .json/.bin


class TestExtractHybridArchive(TestGuiDecision):
    """La GUI descomprime las hibridas comprimidas a un temporal y vuelve a pasar Iris sobre el .img (no se escribe nada fuera del temporal)."""

    def _pack(self, entries, kind):
        import lzma, tarfile, zipfile
        v = MemVolume()
        v.write_dir([2], b"".join(entries))
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        img = _disk_with_volume(d, v)
        out = Path(d) / ("paquete." + kind)
        if kind == "zip":
            with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
                z.write(img, "disco.img")
        elif kind == "xz":
            with lzma.open(out, "wb") as f:
                f.write(img.read_bytes())
        else:
            with tarfile.open(out, "w:gz") as tf:
                tf.add(img, "disco.img")
        return str(out), img.read_bytes()

    def test_extracts_exactly_the_image_and_iris_sees_the_folders(self):
        import iris
        for kind in ("zip", "xz", "tar.gz"):
            with self.subTest(kind=kind):
                arch, original = self._pack([_label("X"), _set("DVD")], kind)
                path, tmp = self.workers.extract_hybrid_archive(arch)
                try:
                    self.assertEqual(Path(path).read_bytes(), original)
                    self.assertTrue(os.path.basename(tmp).startswith(".gd_ext_"))
                    self.assertEqual(os.path.dirname(tmp), os.path.dirname(arch))
                    r = iris.inspect_target(path, full_chain=False)
                    self.assertEqual((r["compressed"], r["part3_has_folders"]), (False, True))
                finally:
                    self.workers.remove_extracted(tmp)
                self.assertFalse(os.path.exists(tmp))

    def test_only_a_file_inside_the_archive_is_not_a_signal(self):
        import iris
        arch, _ = self._pack([_label("X"), _set("LEEME.txt", is_dir=False)], "zip")
        path, tmp = self.workers.extract_hybrid_archive(arch)
        try:
            self.assertFalse(iris.inspect_target(path, full_chain=False)["part3_has_folders"])
        finally:
            self.workers.remove_extracted(tmp)

    def test_failure_leaves_no_temporary_directory(self):
        import zipfile
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        bad = Path(d) / "dos.zip"
        with zipfile.ZipFile(bad, "w") as z:
            z.writestr("a.img", b"x"); z.writestr("b.img", b"y")      # dos .img: ambigua
        with self.assertRaises(RuntimeError):
            self.workers.extract_hybrid_archive(str(bad))
        self.assertEqual([n for n in os.listdir(d) if n.startswith(".gd_ext_")], [])

    def test_remove_extracted_only_touches_its_own_prefix(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        self.workers.remove_extracted(d)
        self.assertTrue(os.path.isdir(d))


if __name__ == "__main__":
    unittest.main()
