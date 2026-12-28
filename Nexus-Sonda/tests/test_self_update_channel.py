#!/usr/bin/env python3
"""Canal de autoactualizacion: una version estable solo recibe ofertas de versiones estables; las preliminares ven tambien preliminares."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "gui"))
from config import best_self_update as best, ver_key  # noqa: E402


def R(tag, pre=None):
    d = {"tag_name": tag}
    if pre is not None:
        d["prerelease"] = pre
    return d


def tag(rel):
    return rel["tag_name"] if rel else None


def test_a_stable_user_is_not_offered_a_prerelease():
    rels = [R("v0.6.0-rc.1", True), R("v0.5.0"), R("v0.5.0-rc3", True)]
    assert best(rels, "0.5.0") is None
    assert tag(best(rels + [R("v0.5.1")], "0.5.0")) == "v0.5.1"


def test_a_prerelease_user_sees_prereleases_and_the_stable_that_follows():
    rels = [R("v0.6.0-rc.1", True), R("v0.5.0"), R("v0.5.0-rc3", True)]
    assert tag(best(rels, "0.5.0-rc3")) == "v0.6.0-rc.1"
    assert tag(best([R("v0.5.0"), R("v0.5.0-rc3", True)], "0.5.0-rc3")) == "v0.5.0"
    assert best([R("v0.5.0-rc3", True)], "0.5.0-rc3") is None
    assert tag(best([R("v0.6.0-rc.2", True), R("v0.6.0", False)], "0.6.0-rc.1")) == "v0.6.0"


def test_a_release_flagged_as_prerelease_counts_even_without_a_dash_in_its_tag():
    assert best([R("v0.6.0", True)], "0.5.0") is None
    assert tag(best([R("v0.6.0", True)], "0.5.0-rc3")) == "v0.6.0"


def test_the_tags_fallback_without_the_prerelease_flag_is_filtered_by_name():
    assert best([{"tag_name": "v0.6.0-beta.1"}, {"tag_name": "v0.5.0"}], "0.5.0") is None


def test_ordering_of_prereleases_and_stable():
    assert ver_key("0.5.0") > ver_key("0.5.0-rc3") > ver_key("0.5.0-beta.2") > ver_key("0.5.0-alpha.9") > ver_key("0.4.9")
    assert ver_key("0.6.0-rc.10") > ver_key("0.6.0-rc.9")
    assert ver_key("v0.6.0-rc.1") > ver_key("0.5.0")


def test_garbage_and_empty_lists_offer_nothing():
    for rels in (None, [], [{}], [{"tag_name": ""}], ["x", 3, None]):
        assert best(rels, "0.5.0") is None


def test_the_app_uses_this_decision_and_keeps_no_second_copy_of_it():
    app = (ROOT / "gui" / "app.py").read_text(encoding="utf-8")
    assert "best_self_update(rels, self.ver)" in app
    assert 'valid_rels = [r for r in rels if r.get("tag_name")]' not in app
    assert "return ver_key(v_str)" in app
