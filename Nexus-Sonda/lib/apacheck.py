#!/usr/bin/env python3
"""APACHECK - READ-ONLY. Evaluates whether an APA chain (disk or image) could be made acceptable to other PS2 tools without overwriting data.

Born from ReNavi 0.1.1: other PS2 tools rejected 5 partitions smaller than 128 MiB that the PS2 booted without trouble.
This module writes nothing: it only answers "possible / not possible" and why. Whatever writes later (with the user's
permission) will use this same evaluation.

Rules it uses (size rules only; the other strict rules are named, not fixed):
  * a valid APA partition is a power of 2 >= 128 MiB and starts at a multiple of its size;
  * small ones are usually a 128 MiB gap split in half again and again (8+8+16+32+64): they can be merged back
    ONLY if they exactly cover one aligned 128 MiB gap that no other partition shares;
  * if the small ones are the LAST of the chain, removing them is enough (nothing after them depends on them);
  * sub-partitions and games are never touched.
Data risk per partition: free (an __empty), zero (its area is all zero), same_as_reference (identical to the reference
image, nobody put anything there) or has_data (unknown content).
Verdict: nothing_to_do | possible_free | possible_unused | possible_with_data_loss | not_possible.

Origin of the rules: share/licenses/THIRD_PARTY_NOTICES.md (section 4).

Usage:  python3 lib/apacheck.py /dev/sdX            (or an image)  [--reference image.img] [--json]
"""
import argparse
import json
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

import lorri
from ssr import open_raw_device

SECTOR = 512
SLOT = 0x40000          # 128 MiB in sectors
CHUNK = 2048            # 1 MiB
RANK = {"possible_free": 1, "possible_unused": 2, "possible_with_data_loss": 3}


def region_risk(read_at, ref_read_at, p) -> str:
    """free | zero | same_as_reference | has_data. Read-only."""
    if p["id"] == "__empty" and p["type"] == 0:
        return "free"
    zero, same = True, ref_read_at is not None
    sec, end = p["sector"] + 2, p["sector"] + p["length"]          # after the 1024 header bytes
    while sec < end and (zero or same):
        n = min(CHUNK, end - sec)
        buf = read_at(sec * SECTOR, n * SECTOR)
        if zero and any(buf):
            zero = False
        if same and buf != ref_read_at(sec * SECTOR, n * SECTOR):
            same = False
        sec += n
    return "zero" if zero else ("same_as_reference" if same else "has_data")


def _plain(p) -> bool:
    return p["main"] == 0 and p["flags"] == 0 and p["nsub"] == 0 and p["sector"] != 0


def _extent(action, slot, plist, read_at, ref_read_at):
    risks = [region_risk(read_at, ref_read_at, p) for p in plist]
    verdict = ("possible_free" if all(r == "free" for r in risks)
               else "possible_with_data_loss" if "has_data" in risks else "possible_unused")
    return {"action": action, "slot_start": slot, "verdict": verdict,
            "partitions": [{"id": p["id"], "sector": p["sector"], "length": p["length"], "risk": r} for p, r in zip(plist, risks)]}


def evaluate(read_at, total_sectors: int, ref_read_at=None) -> dict:
    parts, problems = lorri.walk_chain(read_at, total_sectors)
    hard = lorri.hard_problems(problems)
    if hard or not parts:
        return {"overall": "not_possible", "reason": "chain_not_sound:" + (hard[0] if hard else "no_partitions"), "extents": []}
    rules = lorri.strict_rules(parts, total_sectors)
    if not rules:
        return {"overall": "nothing_to_do", "rules": [], "extents": []}
    geometry = ("size_not_multiple_of_128MiB", "start_not_multiple_of_its_size")
    unhandled = [r for r in rules if not r.startswith(geometry)]
    small = [p for p in parts if p["length"] < SLOT and p["sector"] != 0]
    extents = []

    tail = []                                                        # small ones at the end of the chain
    for p in reversed(parts):
        if p["length"] < SLOT and _plain(p):
            tail.insert(0, p)
        else:
            break
    if tail:
        extents.append(_extent("remove_from_tail", None, tail, read_at, ref_read_at))
    rest = [p for p in small if p not in tail]

    for s0 in sorted({p["sector"] // SLOT * SLOT for p in rest}):
        inside = [p for p in parts if p["sector"] < s0 + SLOT and p["sector"] + p["length"] > s0]
        bad = None
        if not all(_plain(p) for p in inside):
            bad = "slot_has_sub_partitions_or_game"
        elif any(p["sector"] < s0 or p["sector"] + p["length"] > s0 + SLOT for p in inside):
            bad = "slot_shared_with_a_bigger_partition"
        elif (inside[0]["sector"] != s0 or sum(p["length"] for p in inside) != SLOT
              or any(a["sector"] + a["length"] != b["sector"] for a, b in zip(inside, inside[1:]))):
            bad = "slot_not_fully_covered"
        if bad:
            extents.append({"action": "merge_into_one_free_128MiB", "slot_start": s0, "verdict": "not_possible", "reason": bad,
                            "partitions": [{"id": p["id"], "sector": p["sector"], "length": p["length"]} for p in inside]})
        else:
            extents.append(_extent("merge_into_one_free_128MiB", s0, inside, read_at, ref_read_at))

    covered = {p["sector"] for e in extents for p in e["partitions"]}
    for r in rules:                                                  # a size failure on a partition that is not small
        if r.startswith(geometry) and int(r.split("@")[1].split(":")[0]) not in covered:
            unhandled.append(r)
    if unhandled:
        overall = "not_possible"
    elif any(e["verdict"] == "not_possible" for e in extents):
        overall = "not_possible"
    else:
        overall = max((e["verdict"] for e in extents), key=lambda v: RANK[v])
    rep = {"overall": overall, "rules": rules, "extents": extents}
    if unhandled:
        rep["unhandled_rules"] = unhandled
    return rep


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="apacheck (read-only): could this APA chain be made acceptable for other PS2 tools without losing data?")
    ap.add_argument("target", help="disk (/dev/sdX, \\\\.\\PhysicalDriveN) or image file")
    ap.add_argument("--reference", default="", help="plain .img image to compare the data of the small partitions with")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    ref = open_raw_device(a.reference, write=False) if a.reference else None
    with open_raw_device(a.target, write=False) as dev:
        rep = evaluate(dev.read_at, dev.size_bytes // SECTOR, ref.read_at if ref else None)
    if ref:
        ref.close()
    if a.json:
        print(json.dumps(rep))
        return 0
    print("Result:", rep["overall"], "-", rep.get("reason", ""))
    for e in rep["extents"]:
        print(f"  {e['action']} @ {e['slot_start']}: {e['verdict']} {e.get('reason', '')}")
        for p in e["partitions"]:
            print(f"      {p['id'] or '(sub)':28s} sector {p['sector']:>10} length {p['length']:>8} {p.get('risk', '')}")
    if rep.get("unhandled_rules"):
        print("  Other strict rules this tool does not fix:", rep["unhandled_rules"])
    print("Read-only: nothing was written.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
