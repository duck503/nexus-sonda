#!/usr/bin/env python3
"""Mensaje en claro cuando el disco se desconecta o deja de responder durante una escritura."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "gui"))
from config import load_lang  # noqa: E402
from flash_errors import drive_gone, gone_message_key  # noqa: E402


def test_the_real_error_seen_on_hardware_is_recognised():
    # Caida del USB durante la actualizacion desde la GUI (28 Dic 2026, dmesg: DID_NO_CONNECT)
    assert drive_gone("dd_update_or_verify_failed:OSError:[Errno 5] Input/output error")


def test_other_ways_a_drive_disappears_are_recognised():
    for raw in ("dd_update_or_verify_failed:OSError:[Errno 19] No such device",
                "dd_update_or_verify_failed:OSError:[Errno 6] No such device or address",
                "win32_device_lost:off=123456:err=1167",
                "win32_write_failed:0/65536:off=4096:err=55",
                # VHD desmontado al 47 % de una actualizacion en Windows (29 Dic 2026)
                "win32_head_restore_failed:win32_write_failed:0/4096:off=0:err=433"):
        assert drive_gone(raw), raw


def test_ordinary_failures_are_not_taken_for_a_disconnection():
    for raw in ("profile_mismatch:expected_nexus_got_definitive", "target_too_small:img_1_dev_0",
                "geom_mismatch", "verification_failed:reopen_off_4096", "umount_busy:/media/x:/dev/sda1",
                "final_audit_failed:p3_overlaps_system_region", "", None):
        assert not drive_gone(raw), raw


def test_update_and_flash_get_different_messages_in_every_language():
    assert gone_message_key(True) == "GUI_ERR_IO_GONE_UPD" and gone_message_key(False) == "GUI_ERR_IO_GONE_FLASH"
    for lang in ("en", "es", "pt"):
        d = load_lang(lang)
        for k in ("GUI_ERR_IO_GONE_UPD", "GUI_ERR_IO_GONE_FLASH"):
            assert k in d and "{rc}" in d[k], (lang, k)
        assert d["GUI_ERR_IO_GONE_UPD"] != d["GUI_ERR_IO_GONE_FLASH"]


def test_the_update_message_says_not_to_use_the_drive_and_what_to_do():
    en = load_lang("en")["GUI_ERR_IO_GONE_UPD"]
    assert "do not use the drive until you run the update again" in en
    assert "flash it again" in en and "Partition 3 was not touched" in en
    assert "another USB port or cable" in en
    assert "do not use it, flash it again" in load_lang("en")["GUI_ERR_IO_GONE_FLASH"]


def test_the_gui_uses_it_before_showing_the_raw_error_text():
    t = (ROOT / "gui" / "tab_flash.py").read_text(encoding="utf-8")
    assert "self._flash_mode = mode_flag" in t
    i, j = t.index("elif drive_gone(raw_m) or drive_gone(out):"), t.index("elif raw_m:")
    assert i < j, "the disconnection message must come before the generic raw text"
    assert re.search(r'gone_message_key\(getattr\(self, "_flash_mode", ""\) == "--update"\)', t)
