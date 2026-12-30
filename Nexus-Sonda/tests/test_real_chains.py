"""Real APA chains measured on real disks (29 Dec 2026, Linux, apa_chain.py). Only structure is stored (no serials, no data).

They guard three things with REAL layouts, not invented ones:
  * lorri.walk_chain walks the chains of every edition we have measured (Nexus, Definitive with a game, Renavi) without hard problems;
  * strict_rules gives the verdicts we saw: all ok everywhere, except Renavi 0.1.1 (5 partitions under 128 MiB), which strict tools reject while the PS2 boots it;
  * the 'prev' of __mbr is the start of the LAST partition of the chain (even when it is a sub-partition of a game).
Each row: (sector, length, next, prev, type, flags, nsub, main, number, id)."""
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import lorri  # noqa: E402

CHAINS = {
    "nexus_ssd_1tb": (1953525168, [
        (0, 262144, 262144, 14155776, 1, 0, 0, 0, 0, '__mbr'),
        (262144, 262144, 524288, 0, 256, 0, 0, 0, 0, '__net'),
        (524288, 524288, 1048576, 262144, 256, 0, 0, 0, 0, '__system'),
        (1048576, 1048576, 2097152, 524288, 256, 0, 0, 0, 0, '__sysconf'),
        (2097152, 2097152, 4194304, 1048576, 256, 0, 0, 0, 0, '__common'),
        (4194304, 2097152, 6291456, 2097152, 131, 0, 1, 0, 0, '__linux.9'),
        (6291456, 2097152, 8388608, 4194304, 131, 1, 0, 4194304, 1, ''),
        (8388608, 1048576, 9437184, 6291456, 131, 0, 0, 0, 0, '__linux.1'),
        (9437184, 1048576, 10485760, 8388608, 131, 0, 0, 0, 0, '__linux.4'),
        (10485760, 1048576, 11534336, 9437184, 131, 0, 0, 0, 0, '__linux.5'),
        (11534336, 524288, 12058624, 10485760, 131, 0, 0, 0, 0, '__linux.7'),
        (12058624, 262144, 12320768, 11534336, 131, 0, 0, 0, 0, '__linux.6'),
        (12320768, 262144, 12582912, 12058624, 130, 0, 0, 0, 0, '__linux.2'),
        (12582912, 1048576, 13631488, 12320768, 131, 0, 0, 0, 0, '__linux.8'),
        (13631488, 262144, 13893632, 12582912, 256, 0, 0, 0, 0, '__contents'),
        (13893632, 262144, 14155776, 13631488, 256, 0, 0, 0, 0, 'PP.NEXUS.RUNTIME'),
        (14155776, 262144, 0, 13893632, 256, 0, 0, 0, 0, 'PP.NEXUS.PSX'),
    ]),
    "definitive_hdd_1game": (976773168, [
        (0, 262144, 262144, 17825792, 1, 0, 0, 0, 0, '__mbr'),
        (262144, 262144, 524288, 0, 256, 0, 0, 0, 0, '__net'),
        (524288, 524288, 1048576, 262144, 256, 0, 0, 0, 0, '__system'),
        (1048576, 1048576, 2097152, 524288, 256, 0, 0, 0, 0, '__sysconf'),
        (2097152, 2097152, 4194304, 1048576, 256, 0, 0, 0, 0, '__common'),
        (4194304, 1048576, 5242880, 2097152, 131, 0, 0, 0, 0, '__linux.1'),
        (5242880, 262144, 5505024, 4194304, 130, 0, 0, 0, 0, '__linux.2'),
        (5505024, 262144, 5767168, 5242880, 131, 0, 0, 0, 0, '__linux.6'),
        (5767168, 524288, 6291456, 5505024, 131, 0, 0, 0, 0, '__linux.7'),
        (6291456, 1048576, 7340032, 5767168, 131, 0, 0, 0, 0, '__linux.4'),
        (7340032, 1048576, 8388608, 6291456, 131, 0, 0, 0, 0, '__linux.5'),
        (8388608, 4194304, 12582912, 7340032, 131, 0, 0, 0, 0, '__linux.9'),
        (12582912, 2097152, 14680064, 8388608, 131, 0, 0, 0, 0, '__linux.8'),
        (14680064, 2097152, 16777216, 12582912, 256, 0, 0, 0, 0, '__contents'),
        (16777216, 1048576, 17825792, 14680064, 4919, 0, 1, 0, 0, 'PP.SLES-50078..TIMESPLITTERS'),
        (17825792, 262144, 0, 16777216, 4919, 1, 0, 16777216, 1, ''),
    ]),
    "renavi_011_ssd": (468862128, [
        (0, 262144, 262144, 23855104, 1, 0, 0, 0, 0, '__mbr'),
        (262144, 262144, 524288, 0, 256, 0, 0, 0, 0, '__net'),
        (524288, 262144, 786432, 262144, 256, 0, 0, 0, 0, '__system'),
        (786432, 262144, 1048576, 524288, 256, 0, 0, 0, 0, '__sysconf'),
        (1048576, 16384, 1064960, 786432, 256, 0, 0, 0, 0, 'PP.LAUNCHELF.LOCAL.WLER3Z'),
        (1064960, 16384, 1081344, 1048576, 0, 0, 0, 0, 0, '__empty'),
        (1081344, 32768, 1114112, 1064960, 0, 0, 0, 0, 0, '__empty'),
        (1114112, 65536, 1179648, 1081344, 0, 0, 0, 0, 0, '__empty'),
        (1179648, 131072, 1310720, 1114112, 0, 0, 0, 0, 0, '__empty'),
        (1310720, 262144, 1572864, 1179648, 136, 0, 0, 0, 0, '__linux.6'),
        (1572864, 262144, 1835008, 1310720, 256, 0, 0, 0, 0, 'PP.HDD'),
        (1835008, 262144, 2097152, 1572864, 0, 0, 0, 0, 0, '__empty'),
        (2097152, 2097152, 4194304, 1835008, 256, 0, 0, 0, 0, '__common'),
        (4194304, 2097152, 6291456, 2097152, 256, 1, 0, 8388608, 1, ''),
        (6291456, 2097152, 8388608, 4194304, 256, 1, 0, 8388608, 2, ''),
        (8388608, 2097152, 10485760, 6291456, 256, 0, 2, 0, 0, '__contents'),
        (10485760, 2097152, 12582912, 8388608, 131, 0, 1, 0, 0, '__linux.9'),
        (12582912, 2097152, 14680064, 10485760, 131, 1, 0, 10485760, 1, ''),
        (14680064, 1048576, 15728640, 12582912, 131, 0, 0, 0, 0, '__linux.4'),
        (15728640, 1048576, 16777216, 14680064, 131, 0, 0, 0, 0, '__linux.5'),
        (16777216, 262144, 17039360, 15728640, 0, 0, 0, 0, 0, '__empty'),
        (17039360, 262144, 17301504, 16777216, 130, 0, 0, 0, 0, '__linux.2'),
        (17301504, 524288, 17825792, 17039360, 131, 0, 0, 0, 0, '__linux.7'),
        (17825792, 1048576, 18874368, 17301504, 131, 0, 0, 0, 0, '__linux.10'),
        (18874368, 2097152, 20971520, 17825792, 131, 0, 1, 0, 0, '__linux.1'),
        (20971520, 2097152, 23068672, 18874368, 131, 1, 0, 18874368, 1, ''),
        (23068672, 524288, 23592960, 20971520, 0, 0, 0, 0, 0, '__empty'),
        (23592960, 262144, 23855104, 23068672, 256, 0, 0, 0, 0, 'PP.ULE'),
        (23855104, 262144, 0, 23592960, 256, 0, 0, 0, 0, 'PP.LAUNCHER'),
    ]),
    "renavi_011_merged": (468862128, [
        (0, 262144, 262144, 23855104, 1, 0, 0, 0, 0, '__mbr'),
        (262144, 262144, 524288, 0, 256, 0, 0, 0, 0, '__net'),
        (524288, 262144, 786432, 262144, 256, 0, 0, 0, 0, '__system'),
        (786432, 262144, 1048576, 524288, 256, 0, 0, 0, 0, '__sysconf'),
        (1048576, 262144, 1310720, 786432, 0, 0, 0, 0, 0, '__empty'),
        (1310720, 262144, 1572864, 1048576, 136, 0, 0, 0, 0, '__linux.6'),
        (1572864, 262144, 1835008, 1310720, 256, 0, 0, 0, 0, 'PP.HDD'),
        (1835008, 262144, 2097152, 1572864, 0, 0, 0, 0, 0, '__empty'),
        (2097152, 2097152, 4194304, 1835008, 256, 0, 0, 0, 0, '__common'),
        (4194304, 2097152, 6291456, 2097152, 256, 1, 0, 8388608, 1, ''),
        (6291456, 2097152, 8388608, 4194304, 256, 1, 0, 8388608, 2, ''),
        (8388608, 2097152, 10485760, 6291456, 256, 0, 2, 0, 0, '__contents'),
        (10485760, 2097152, 12582912, 8388608, 131, 0, 1, 0, 0, '__linux.9'),
        (12582912, 2097152, 14680064, 10485760, 131, 1, 0, 10485760, 1, ''),
        (14680064, 1048576, 15728640, 12582912, 131, 0, 0, 0, 0, '__linux.4'),
        (15728640, 1048576, 16777216, 14680064, 131, 0, 0, 0, 0, '__linux.5'),
        (16777216, 262144, 17039360, 15728640, 0, 0, 0, 0, 0, '__empty'),
        (17039360, 262144, 17301504, 16777216, 130, 0, 0, 0, 0, '__linux.2'),
        (17301504, 524288, 17825792, 17039360, 131, 0, 0, 0, 0, '__linux.7'),
        (17825792, 1048576, 18874368, 17301504, 131, 0, 0, 0, 0, '__linux.10'),
        (18874368, 2097152, 20971520, 17825792, 131, 0, 1, 0, 0, '__linux.1'),
        (20971520, 2097152, 23068672, 18874368, 131, 1, 0, 18874368, 1, ''),
        (23068672, 524288, 23592960, 20971520, 0, 0, 0, 0, 0, '__empty'),
        (23592960, 262144, 23855104, 23068672, 256, 0, 0, 0, 0, 'PP.ULE'),
        (23855104, 262144, 0, 23592960, 256, 0, 0, 0, 0, 'PP.LAUNCHER'),
    ]),
    "renavi_012_image": (24117248, [
        (0, 262144, 262144, 23855104, 1, 0, 0, 0, 0, '__mbr'),
        (262144, 262144, 524288, 0, 256, 0, 0, 0, 0, '__net'),
        (524288, 262144, 786432, 262144, 256, 0, 0, 0, 0, '__system'),
        (786432, 262144, 1048576, 524288, 256, 0, 0, 0, 0, '__sysconf'),
        (1048576, 262144, 1310720, 786432, 0, 0, 0, 0, 0, '__empty'),
        (1310720, 262144, 1572864, 1048576, 136, 0, 0, 0, 0, '__linux.6'),
        (1572864, 524288, 2097152, 1310720, 0, 0, 0, 0, 0, '__empty'),
        (2097152, 2097152, 4194304, 1572864, 256, 0, 0, 0, 0, '__common'),
        (4194304, 2097152, 6291456, 2097152, 256, 1, 0, 8388608, 1, ''),
        (6291456, 2097152, 8388608, 4194304, 256, 1, 0, 8388608, 2, ''),
        (8388608, 2097152, 10485760, 6291456, 256, 0, 2, 0, 0, '__contents'),
        (10485760, 2097152, 12582912, 8388608, 131, 0, 1, 0, 0, '__linux.9'),
        (12582912, 2097152, 14680064, 10485760, 131, 1, 0, 10485760, 1, ''),
        (14680064, 1048576, 15728640, 12582912, 131, 0, 0, 0, 0, '__linux.4'),
        (15728640, 1048576, 16777216, 14680064, 131, 0, 0, 0, 0, '__linux.5'),
        (16777216, 262144, 17039360, 15728640, 0, 0, 0, 0, 0, '__empty'),
        (17039360, 262144, 17301504, 16777216, 130, 0, 0, 0, 0, '__linux.2'),
        (17301504, 524288, 17825792, 17039360, 131, 0, 0, 0, 0, '__linux.7'),
        (17825792, 1048576, 18874368, 17301504, 131, 0, 0, 0, 0, '__linux.10'),
        (18874368, 2097152, 20971520, 17825792, 131, 0, 1, 0, 0, '__linux.1'),
        (20971520, 2097152, 23068672, 18874368, 131, 1, 0, 18874368, 1, ''),
        (23068672, 524288, 23592960, 20971520, 0, 0, 0, 0, 0, '__empty'),
        (23592960, 262144, 23855104, 23068672, 256, 0, 0, 0, 0, 'PP.ULE'),
        (23855104, 262144, 0, 23592960, 256, 0, 0, 0, 0, 'PP.LAUNCHER'),
    ]),
}

SMALL_RENAVI_011 = {1048576, 1064960, 1081344, 1114112, 1179648}


def build_headers(rows):
    mains = {r[0]: r for r in rows if r[7] == 0 and r[5] == 0 and r[0] != 0}
    heads = {}
    for sec, length, nxt, prv, typ, flags, nsub, main, number, ident in rows:
        h = bytearray(1024)
        h[4:8] = b"APA\0"
        struct.pack_into("<II", h, 8, nxt, prv)
        h[16:16 + len(ident)] = ident.encode()
        struct.pack_into("<II", h, 64, sec, length)
        struct.pack_into("<HHI", h, 72, typ, flags, nsub)
        struct.pack_into("<II", h, 88, main, number)
        if sec in mains:
            subs = [(r[0], r[1]) for r in rows if r[7] == sec]
            for k, (s, ln) in enumerate(subs):
                struct.pack_into("<II", h, 512 + 8 * k, s, ln)
        struct.pack_into("<I", h, 0, lorri._apa_words_sum(bytes(h)))
        heads[sec * 512] = bytes(h)
    return heads


def reader(heads):
    def read_at(off, n):
        return heads.get(off, b"\0" * n)[:n].ljust(n, b"\0")
    return read_at


def walk(name):
    total, rows = CHAINS[name]
    parts, problems = lorri.walk_chain(reader(build_headers(rows)), total)
    return total, rows, parts, problems


@pytest.mark.parametrize("name", sorted(CHAINS))
def test_every_measured_chain_walks_without_hard_problems(name):
    total, rows, parts, problems = walk(name)
    assert lorri.hard_problems(problems) == [], problems
    assert [p["sector"] for p in parts] == [r[0] for r in rows]


@pytest.mark.parametrize("name", sorted(CHAINS))
def test_mbr_prev_is_the_start_of_the_last_partition(name):
    _, _, parts, _ = walk(name)
    assert parts[0]["prev"] == parts[-1]["sector"]


def test_with_a_game_installed_the_last_partition_is_the_games_sub_partition():
    _, _, parts, _ = walk("definitive_hdd_1game")
    last = parts[-1]
    assert last["flags"] == 1 and last["main"] != 0                  # a sub-partition of the game
    assert parts[0]["prev"] == last["sector"] == 17825792


def test_from_0x40000_the_walk_that_lorri_uses_also_works_on_every_chain():
    for name in CHAINS:
        total, rows = CHAINS[name]
        parts, problems = lorri.walk_chain(reader(build_headers(rows)), total, first=lorri.MBR_NEXT, expected_prev=0)
        assert lorri.hard_problems(problems) == [], (name, problems)
        assert len(parts) == len(rows) - 1


@pytest.mark.parametrize("name", ["nexus_ssd_1tb", "definitive_hdd_1game", "renavi_011_merged", "renavi_012_image"])
def test_strict_rules_accept_the_chains_other_tools_accept(name):
    total, _, parts, _ = walk(name)
    assert lorri.strict_rules(parts, total) == []


def test_strict_rules_reject_renavi_011_only_for_its_five_small_partitions():
    total, _, parts, _ = walk("renavi_011_ssd")
    got = lorri.strict_rules(parts, total)
    assert {int(g.split("@")[1].split(":")[0]) for g in got} == SMALL_RENAVI_011
    assert all(g.startswith("size_not_multiple_of_128MiB") for g in got)


def test_a_chain_the_strict_rules_reject_is_not_a_broken_chain():
    """Other tools stricter than the PS2: lorri must NOT treat the strict_rules verdict as a reason to refuse (it is information)."""
    _, _, parts, problems = walk("renavi_011_ssd")
    assert lorri.hard_problems(problems) == []


def test_the_five_small_partitions_of_renavi_011_fill_exactly_one_128_MiB_slot():
    _, rows = CHAINS["renavi_011_ssd"]
    small = [r for r in rows if r[0] in SMALL_RENAVI_011]
    assert sum(r[1] for r in small) == 0x40000 and min(r[0] for r in small) % 0x40000 == 0


def test_breaking_a_real_chain_is_noticed():
    total, rows = CHAINS["nexus_ssd_1tb"]
    bad = [list(r) for r in rows]
    bad[5][3] = 0x123456                                              # wrong 'prev' in one header
    heads = build_headers([tuple(r) for r in bad])
    parts, problems = lorri.walk_chain(reader(heads), total)
    assert any(x.startswith("prev_mismatch") for x in lorri.hard_problems(problems))     # the walk notices it...
    assert any(x.startswith("bad_links") for x in lorri.strict_rules(parts, total))          # ...and so do the strict rules
