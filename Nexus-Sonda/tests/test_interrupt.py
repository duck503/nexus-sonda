#!/usr/bin/env python3
"""Ctrl+C: short message instead of a dump, code 130, and the launcher lets the child finish (it does not kill it at 0.25 s)."""
import io
import os
import signal
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "lib"))
posix_only = pytest.mark.skipif(os.name != "posix", reason="needs POSIX signals")


def test_the_message_for_an_update_says_the_data_is_untouched_and_to_repeat_it():
    import goldendisk
    m = goldendisk.interrupted_message(["--update-sys", "--img", "x", "--dev", "d"])
    assert "Partition 3" in m and "not touched" in m and "run the update again" in m
    assert "must NOT be used" in m and "flash the drive again" in m
    assert "Traceback" not in m


def test_the_message_for_a_flash_says_the_drive_is_incomplete():
    import goldendisk
    m = goldendisk.interrupted_message(["--flash-clean", "--img", "x"])
    assert "incomplete" in m and "again" in m and "not touched" not in m


def test_run_cli_turns_an_interrupt_into_exit_130_without_a_traceback(monkeypatch, capsys):
    import goldendisk

    def boom():
        raise KeyboardInterrupt
    monkeypatch.setattr(goldendisk, "main", boom)
    monkeypatch.setattr(sys, "argv", ["goldendisk.py", "--update-sys"])
    with pytest.raises(SystemExit) as e:
        goldendisk.run_cli()
    assert e.value.code == 130 == goldendisk.INTERRUPTED_RC
    err = capsys.readouterr().err
    assert "Interrupted" in err and "Traceback" not in err


def test_run_cli_does_not_swallow_other_errors(monkeypatch):
    import goldendisk
    monkeypatch.setattr(goldendisk, "main", lambda: (_ for _ in ()).throw(RuntimeError("real bug")))
    with pytest.raises(RuntimeError):
        goldendisk.run_cli()


def test_every_entry_point_uses_run_cli_and_the_launcher_waits_for_the_child():
    gd = (ROOT / "lib" / "goldendisk.py").read_text(encoding="utf-8")
    assert gd.rstrip().endswith('if __name__ == "__main__":\n    run_cli()')
    ln = (ROOT / "bin" / "nexus-sonda.py").read_text(encoding="utf-8")
    assert "goldendisk.main()" not in ln and ln.count("goldendisk.run_cli()") == 2
    assert "subprocess.run(_py_module_cmd(GD_BIN" not in ln
    assert ln.count("_run_child(_py_module_cmd(GD_BIN") == 2


@posix_only
def test_the_launcher_lets_a_slow_child_finish_its_cleanup_after_ctrl_c(tmp_path):
    """subprocess.run would kill the child at 0.25 s: here the child takes 1.2 s to clean up and must finish."""
    child = tmp_path / "child.py"
    marker = tmp_path / "cleaned"
    child.write_text(textwrap.dedent(f"""
        import sys, time
        try:                                # sin manejador propio: como goldendisk.py, depende del de Python por defecto
            print("ready", flush=True)      # dentro del try: la senal puede llegar justo despues de imprimir
            time.sleep(30)
        except KeyboardInterrupt:           # el Ctrl+C debe LLEGAR al hijo (SIGINT no heredado como ignorado)
            time.sleep(1.2)
            open({str(marker)!r}, "w").write("done")
            sys.exit(130)
    """), encoding="utf-8")
    harness = tmp_path / "harness.py"
    harness.write_text(textwrap.dedent(f"""
        import importlib.util, sys
        sys.path.insert(0, {str(ROOT / 'lib')!r})
        spec = importlib.util.spec_from_file_location("launcher", {str(ROOT / 'bin' / 'nexus-sonda.py')!r})
        m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
        sys.exit(m._run_child([sys.executable, {str(child)!r}]))
    """), encoding="utf-8")
    p = subprocess.Popen([sys.executable, str(harness)], stdout=subprocess.PIPE, text=True, start_new_session=True)
    try:
        assert p.stdout.readline().strip() == "ready"
        os.killpg(p.pid, signal.SIGINT)      # like Ctrl+C: it reaches the launcher and the child
        rc = p.wait(timeout=20)
    finally:
        if p.poll() is None:
            os.killpg(p.pid, signal.SIGKILL)
    assert marker.exists(), "the child did not get Ctrl+C or was killed before it finished cleaning up"
    assert rc == 130


def test_the_update_asks_for_keep_head_and_marks_the_write_complete_only_after_restoring_the_partition_3_entry():
    """Windows: without mark_complete the new header is never sealed (a good update would end up with the original);
    without keep_head an interrupted update leaves the header zeroed."""
    s = (ROOT / "lib" / "goldendisk.py").read_text(encoding="utf-8")
    assert s.count("open_raw_device(dev, write=True, clean=False, keep_head=True)") == 1
    i = s.index("restore_mbr_partition3(sec0, d_p3_s, d_p3_sz, d_p3_tp)")
    j = s.index("wdev.mark_complete()", i)
    assert 0 < j - i < 600
