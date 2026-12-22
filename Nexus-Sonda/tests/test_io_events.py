"""IO_EVENT: los reintentos y las paradas largas quedan visibles en stderr (simulador Win32)."""
import io, sys, unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parent.parent / "lib")]
from test_rawdev_win32_sim import FakeK32, Win32SimBase   # noqa: E402
from ssr import rawdev                                    # noqa: E402


class TestIoEvents(Win32SimBase):
    def setUp(self):
        rawdev._events = 0

    def test_retry_is_reported(self):
        dev = self.open(FakeK32(write_errors={3: 121}))
        dev.seek(4096)
        buf = io.StringIO()
        with redirect_stderr(buf):
            dev.write_aligned(self.payload(1024 * 1024))
        self.assertIn("IO_EVENT:retry:write:err=121", buf.getvalue())
        dev.close()

    def test_slow_operation_is_reported_as_stall(self):
        dev = self.open(FakeK32())
        dev.seek(4096)
        ticks = iter([0.0, 5.0] + [5.0] * 10000)         # la primera operacion "tarda" 5 s
        buf = io.StringIO()
        with mock.patch.object(rawdev, "_now", lambda: next(ticks)), redirect_stderr(buf):
            dev.write_aligned(self.payload(64 * 1024))
        self.assertIn("IO_EVENT:stall:write:5.0s", buf.getvalue())
        dev.close()

    def test_fast_operations_are_silent_and_events_are_capped(self):
        dev = self.open(FakeK32())
        dev.seek(4096)
        buf = io.StringIO()
        with redirect_stderr(buf):
            dev.write_aligned(self.payload(1024 * 1024))
        self.assertEqual(buf.getvalue(), "")
        buf = io.StringIO()
        with redirect_stderr(buf):
            for i in range(100):
                rawdev._io_event(f"x{i}")
        self.assertEqual(len(buf.getvalue().splitlines()), 40)
        dev.close()


if __name__ == "__main__":
    unittest.main()


class TestSlowChunk(unittest.TestCase):
    def test_slow_source_read_is_attributed_to_the_source(self):
        import dtr, tempfile, os
        from ssr.rawdev import PosixRawDevice
        rawdev._events = 0
        with tempfile.TemporaryDirectory() as d:
            img = os.path.join(d, "i.img"); open(img, "wb").write(os.urandom(2 * 1024 * 1024))
            dev = os.path.join(d, "d.img"); open(dev, "wb").truncate(4 * 1024 * 1024)
            ticks = iter([0.0, 3.0, 3.0, 3.0] + [3.0] * 1000)   # t_a, t_b, t_c, t_d: la lectura de la imagen "tarda" 3 s
            import types
            fake_time = types.SimpleNamespace(perf_counter=lambda: next(ticks))   # solo dentro de dtr, no el reloj global
            buf = io.StringIO()
            with mock.patch.object(dtr, "time", fake_time), redirect_stderr(buf):
                with PosixRawDevice(dev, write=True) as rd:
                    dtr.stream_write_and_hash(img, rd, 2 * 1024 * 1024, "json")
            out = buf.getvalue()
            self.assertIn("IO_EVENT:slow_chunk:off_mib=0", out)
            self.assertIn("src_read=3.0s", out)
            self.assertIn("write=0.0s", out)

    def test_fast_chunks_are_silent(self):
        import dtr, tempfile, os
        from ssr.rawdev import PosixRawDevice
        rawdev._events = 0
        with tempfile.TemporaryDirectory() as d:
            img = os.path.join(d, "i.img"); open(img, "wb").write(os.urandom(2 * 1024 * 1024))
            dev = os.path.join(d, "d.img"); open(dev, "wb").truncate(4 * 1024 * 1024)
            buf = io.StringIO()
            with redirect_stderr(buf):
                with PosixRawDevice(dev, write=True) as rd:
                    dtr.stream_write_and_hash(img, rd, 2 * 1024 * 1024, "json")
            self.assertNotIn("IO_EVENT", buf.getvalue())
