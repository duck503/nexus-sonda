"""apacheck: read-only evaluation of "could this chain be made acceptable for hdl_dump without losing data?".
Uses the REAL chains measured on 29 Dec 2026 (tests/test_real_chains.py) plus invented cases for what the real ones do not show."""
import os
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import apacheck  # noqa: E402
import lorri  # noqa: E402
from test_real_chains import CHAINS, build_headers  # noqa: E402

SLOT = 0x40000


def make_reader(rows, data=None):
    """Headers of the chain; the rest reads as zeros, except the sectors in `data` ({sector: bytes}). Never writes."""
    heads = build_headers(rows)
    data = data or {}

    def read_at(off, n):
        out = bytearray(n)
        for h_off, h in heads.items():
            if off < h_off + len(h) and h_off < off + n:
                a, b = max(off, h_off), min(off + n, h_off + len(h))
                out[a - off:b - off] = h[a - h_off:b - h_off]
        for sec, blob in data.items():
            if off < sec * 512 + len(blob) and sec * 512 < off + n:
                a, b = max(off, sec * 512), min(off + n, sec * 512 + len(blob))
                out[a - off:b - off] = blob[a - sec * 512:b - sec * 512]
        return bytes(out)
    return read_at


def chain(items, total=1 << 26):
    """items: [(id, length, type, flags, main)] laid out one after another from sector 0; links and __mbr prev are computed."""
    rows, sec = [], 0
    for i, (ident, length, typ, flags, main) in enumerate(items):
        rows.append([sec, length, sec + length, 0, typ, flags, 0, main, 0, ident])
        sec += length
    rows[-1][2] = 0
    for i, r in enumerate(rows):
        r[3] = rows[i - 1][0] if i else rows[-1][0]
    return total, [tuple(r) for r in rows]


BASE = [("__mbr", SLOT, 1, 0, 0), ("__net", SLOT, 0x100, 0, 0), ("__system", SLOT, 0x100, 0, 0), ("__sysconf", SLOT, 0x100, 0, 0)]


def run(rows, total, data=None, ref=None):
    return apacheck.evaluate(make_reader(rows, data), total, ref)


@pytest.mark.parametrize("name", ["nexus_ssd_1tb", "definitive_hdd_1game", "renavi_011_merged", "renavi_012_image"])
def test_a_chain_the_strict_rules_accept_has_nothing_to_do(name):
    total, rows = CHAINS[name]
    rep = run(rows, total)
    assert rep["overall"] == "nothing_to_do" and rep["extents"] == []


def test_renavi_011_is_one_merge_of_five_partitions_into_one_128MiB_slot():
    total, rows = CHAINS["renavi_011_ssd"]
    rep = run(rows, total)
    assert len(rep["extents"]) == 1
    e = rep["extents"][0]
    assert e["action"] == "merge_into_one_free_128MiB" and e["slot_start"] == 1048576
    assert [p["id"] for p in e["partitions"]][0] == "PP.LAUNCHELF.LOCAL.WLER3Z" and len(e["partitions"]) == 5
    assert [p["risk"] for p in e["partitions"]] == ["zero", "free", "free", "free", "free"]
    assert rep["overall"] == "possible_unused"


def test_the_used_small_partition_with_data_means_possible_only_losing_data():
    total, rows = CHAINS["renavi_011_ssd"]
    rep = run(rows, total, data={1048576 + 4096: b"user data"})
    e = rep["extents"][0]
    assert e["partitions"][0]["risk"] == "has_data" and rep["overall"] == "possible_with_data_loss"


def test_the_reference_image_shows_when_nobody_put_anything_there():
    total, rows = CHAINS["renavi_011_ssd"]
    blob = {1048576 + 4096: b"launcher bytes"}
    rep = run(rows, total, data=blob, ref=make_reader(rows, blob))
    assert rep["extents"][0]["partitions"][0]["risk"] == "same_as_reference" and rep["overall"] == "possible_unused"
    changed = run(rows, total, data=blob, ref=make_reader(rows, {1048576 + 4096: b"other bytes"}))
    assert changed["overall"] == "possible_with_data_loss"


def test_a_lone_6_MiB_free_partition_between_used_ones_is_not_possible():
    total, rows = chain(BASE + [("__empty", 0x3000, 0, 0, 0), ("PP.GAME", SLOT, 0x100, 0, 0), ("__common", 0x200000, 0x100, 0, 0)])
    rep = run(rows, total)
    assert rep["overall"] == "not_possible"
    assert rep["extents"][0]["reason"] == "slot_shared_with_a_bigger_partition"


def test_small_partitions_at_the_end_of_the_chain_are_simply_removed():
    total, rows = chain(BASE + [("__empty", 0x4000, 0, 0, 0), ("__empty", 0x4000, 0, 0, 0), ("__empty", 0x8000, 0, 0, 0)])
    rep = run(rows, total)
    assert [e["action"] for e in rep["extents"]] == ["remove_from_tail"]
    assert rep["overall"] == "possible_free"


def test_a_used_partition_at_the_tail_is_possible_only_losing_data():
    total, rows = chain(BASE + [("PP.TOOL", 0x4000, 0x100, 0, 0), ("__empty", 0x4000, 0, 0, 0)])
    sector_of_tool = rows[4][0]
    rep = run(rows, total, data={sector_of_tool + 100: b"x"})
    assert rep["overall"] == "possible_with_data_loss"


def test_sub_partitions_and_games_are_never_touched():
    total, rows = chain(BASE + [("", 0x4000, 0x1337, 1, 0x100000), ("__empty", 0x4000 * 3, 0, 0, 0), ("__empty", 0x20000, 0, 0, 0),
                                ("PP.LAST", SLOT, 0x100, 0, 0)])
    rep = run(rows, total)
    assert rep["overall"] == "not_possible"
    assert any(e.get("reason") == "slot_has_sub_partitions_or_game" for e in rep["extents"])


def test_a_slot_that_is_not_fully_covered_is_not_possible():
    total, rows = chain(BASE + [("__empty", 0x10000, 0, 0, 0), ("__empty", 0x10000, 0, 0, 0), ("PP.LAST", SLOT, 0x100, 0, 0)])
    rows = [list(r) for r in rows]
    rows[-1][0] += SLOT                      # a gap of one slot where the rest of the 128 MiB should be
    rows[-2][2] = rows[-1][0]
    rows[0][3] = rows[-1][0]
    rows[-1][3] = rows[-2][0]
    rep = run([tuple(r) for r in rows], total)
    assert rep["overall"] == "not_possible" and rep["extents"][0]["reason"] in ("slot_not_fully_covered",)


def test_a_broken_chain_is_not_evaluated():
    total, rows = CHAINS["renavi_011_ssd"]
    bad = [list(r) for r in rows]
    bad[7][3] = 123456
    rep = run([tuple(r) for r in bad], total)
    assert rep["overall"] == "not_possible" and rep["reason"].startswith("chain_not_sound")


def test_other_strict_rules_are_named_and_not_hidden():
    total, rows = chain(BASE + [("__empty", 0x4000, 0, 0, 0), ("__empty", 0x4000, 0, 0, 0)])
    rows = [list(r) for r in rows]
    rows[1][1] = 0x50000                      # a big partition whose size is not a multiple of 128 MiB (not "small")
    rows[1][2] = rows[2][0]
    rep = run([tuple(r) for r in rows], total)
    assert rep["overall"] == "not_possible" and any("size_not_multiple" in r for r in rep["unhandled_rules"])


def test_evaluating_never_writes():
    total, rows = CHAINS["renavi_011_ssd"]
    reader = make_reader(rows)
    assert not hasattr(reader, "write_at")
    apacheck.evaluate(reader, total)            # a function that only has read_at cannot write: this just documents the contract


def test_a_partition_called_empty_but_typed_as_used_is_not_trusted_as_free():
    total, rows = chain(BASE + [("__empty", 0x4000, 0x100, 0, 0)])
    rep = run(rows, total, data={rows[4][0] + 100: b"x"})
    assert rep["extents"][0]["partitions"][0]["risk"] == "has_data"


@pytest.mark.skipif(os.name == "nt", reason="11.5 GiB sparse image: not sparse on NTFS; Windows reads image files in test_lorri.py")
def test_command_line_on_an_image_is_read_only(tmp_path, capsys):
    total, rows = CHAINS["renavi_011_ssd"]
    img = tmp_path / "chain.img"
    with open(img, "wb") as f:
        f.truncate(24117248 * 512)
        for off, h in build_headers(rows).items():
            f.seek(off)
            f.write(h)
    def head():
        with open(img, "rb") as f:
            return f.read(30 * 1024 * 1024)
    before = head()
    assert apacheck.main([str(img)]) == 0
    out = capsys.readouterr().out
    assert "possible_unused" in out and "Read-only" in out
    assert head() == before
