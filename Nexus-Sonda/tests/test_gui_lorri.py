#!/usr/bin/env python3
"""The lorri card: command line, meaning of each answer, and the rule for the repair button. No screen needed.
The GUI only calls the same lorri as the CLI; these tests keep it from ever asking for a write by itself."""
import json
import os
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "gui"), str(ROOT / "lib")]
import lorri_runner as LR   # noqa: E402

LANGS = ("en", "es", "pt")


def _lang(code):
    out = {}
    for line in (ROOT / "share" / "lang" / f"{code}.lang").read_text(encoding="utf-8").splitlines():
        m = re.match(r'^([A-Z0-9_]+)="(.*)"$', line)
        if m:
            out[m.group(1)] = m.group(2).replace("\\n", "\n")
    return out


def test_examine_never_asks_for_a_write():
    cmd = LR.build_cmd("/dev/sdb", frozen=False)
    assert cmd[-2:] == ["/dev/sdb", "--json"]
    assert "--confirm-name" not in cmd and "--reference" not in cmd


def test_look_with_reference_still_writes_nothing():
    cmd = LR.build_cmd("/dev/sdb", reference="/x/nexus.img", frozen=False)
    assert "--reference" in cmd and "--confirm-name" not in cmd


def test_repair_passes_the_typed_name_and_target_first():
    cmd = LR.build_cmd("/dev/sdb", reference="r.img", confirm_name="/dev/sdb", backup_dir="/b", frozen=False)
    assert cmd[1].endswith("lorri.py") and cmd[2] == "/dev/sdb"
    assert cmd[cmd.index("--confirm-name") + 1] == "/dev/sdb" and cmd[cmd.index("--backup-dir") + 1] == "/b"


def test_frozen_build_uses_the_internal_runner():
    cmd = LR.build_cmd("/dev/sdb", frozen=True)
    assert cmd[1:4] == ["--internal-run", "lorri", "/dev/sdb"]


def test_device_of_label():
    assert LR.device_of("/dev/sdb  (58.0G)  Model  [FREE]") == "/dev/sdb"
    assert LR.device_of("") == ""
    assert LR.is_protected("/dev/sda  (1T)  X  [OS PROTECTED]", "[OS PROTECTED]")
    assert not LR.is_protected("/dev/sdb  (1T)  X  [FREE]", "[OS PROTECTED]")


def test_the_name_must_be_typed_exactly(monkeypatch):
    monkeypatch.setattr(LR, "IS_WINDOWS", False)
    assert LR.confirm_matches("/dev/sdb", "/dev/sdb")
    assert not LR.confirm_matches("/dev/SDB", "/dev/sdb")
    assert not LR.confirm_matches("/dev/sdb1", "/dev/sdb")
    assert not LR.confirm_matches("", "/dev/sdb")
    assert not LR.confirm_matches("/dev/sdb", "")
    monkeypatch.setattr(LR, "IS_WINDOWS", True)
    assert LR.confirm_matches("\\\\.\\physicaldrive3", "\\\\.\\PhysicalDrive3")


@pytest.mark.parametrize("state,ok", [("needs_reference", True), ("needs_confirmation", True), ("ok", False),
                                      ("not_for_lorri", False), ("unrepairable", False), ("refused", False),
                                      ("repaired", False), ("verification_failed", False)])
def test_repair_button_only_for_a_repairable_examination(state, ok, monkeypatch):
    monkeypatch.setattr(LR, "IS_WINDOWS", False)
    assert LR.repair_allowed({"state": state}, "/dev/sdb", "/dev/sdb", "ref.img") is ok


def test_repair_needs_reference_and_typed_name_and_an_examination(monkeypatch):
    monkeypatch.setattr(LR, "IS_WINDOWS", False)
    rep = {"state": "needs_confirmation"}
    assert LR.repair_allowed(rep, "/dev/sdb", "/dev/sdb", "ref.img")
    assert not LR.repair_allowed(rep, "/dev/sdb", "/dev/sdb", "")          # no reference
    assert not LR.repair_allowed(rep, "/dev/sdc", "/dev/sdb", "ref.img")   # wrong name
    assert not LR.repair_allowed(None, "/dev/sdb", "/dev/sdb", "ref.img")  # never examined


def test_every_state_and_reason_has_text_in_all_languages():
    keys = set(LR.STATE_KEYS.values()) | set(LR.REASON_KEYS.values())
    for code in LANGS:
        lang = _lang(code)
        missing = [k for k in keys if k not in lang]
        assert not missing, (code, missing)


def test_every_lorri_key_exists_in_all_languages_and_keeps_placeholders():
    base = {k for k in _lang("en") if "LORRI" in k}
    assert len(base) > 25
    for code in LANGS:
        lang = _lang(code)
        assert base <= set(lang), (code, base - set(lang))
        for k in base:
            assert set(re.findall(r"\{(\w+)", lang[k])) == set(re.findall(r"\{(\w+)", _lang("en")[k])), (code, k)


def test_describe_uses_the_reason_and_shows_the_technical_code():
    tr = lambda k, d="": _lang("en").get(k, d)
    t, key = LR.describe({"state": "refused", "reason": "confirmation_does_not_match_device"}, tr)
    assert key == "GUI_LORRI_R_CONFIRM" and "does not match" in t
    t, key = LR.describe({"state": "unrepairable", "reason": "disk_too_small"}, tr)
    assert key == "GUI_LORRI_S_UNREPAIRABLE" and "[disk_too_small]" in t
    t, key = LR.describe({"state": "repaired", "backup": "/b/x.bin"}, tr)
    assert "/b/x.bin" in t
    t, key = LR.describe({"state": "something_new"}, tr)
    assert key == "GUI_LORRI_S_REFUSED"


def test_run_turns_garbage_into_a_refusal(monkeypatch):
    class R:
        returncode, stdout = 0, "not json"
    monkeypatch.setattr(LR.subprocess, "run", lambda *a, **k: R())
    monkeypatch.setattr(LR.os, "geteuid", lambda: 0, raising=False)
    rc, rep = LR.run(["x"])
    assert rep["state"] == "refused" and rep["written"] is False


def test_real_lorri_on_an_image_file_is_read_only(tmp_path):
    img = tmp_path / "blank.img"
    img.write_bytes(b"\0" * (1 << 20))
    before = img.read_bytes()
    rc, rep = LR.run(LR.build_cmd(str(img)))
    assert rep["state"] in ("unrepairable", "refused", "not_for_lorri") and not rep.get("written")
    assert img.read_bytes() == before


def test_panel_asks_for_the_name_and_checks_the_reference_before_writing():
    src = (ROOT / "gui" / "lorri_panel.py").read_text(encoding="utf-8")
    assert not (ROOT / "gui" / "lorri_dialog.py").exists()
    # the write run is the last one and only comes after a read-only run with the reference said needs_confirmation
    assert 'rep.get("state") != "needs_confirmation"' in src
    assert "confirm_matches(typed, dev)" in src
    assert src.count("confirm=typed.strip()") == 1 and "writing=True" in src
    # examining never passes a reference or a confirmation
    assert "self._run(dev, lambda rep: self._examined(dev, rep))" in src


def test_phase_texts_exist_in_all_languages():
    for code in LANGS:
        lang = _lang(code)
        assert all(k in lang for k in LR.PHASE_KEYS), code


def test_selecting_another_card_hides_the_lorri_panel():
    src = (ROOT / "gui" / "tab_extras.py").read_text(encoding="utf-8")
    assert "def select_extra(self, key):" in src and "self.lorri_panel.pack_forget()" in src
    assert 'w.bind("<Button-1>", lambda e, k=key: self.select_extra(k), add="+")' in src
