#!/usr/bin/env python3
"""Nexus Sonda test kit - summary of one test and results matrix (standard library only).

Run from the project folder (the one that contains ./results):
  python3 testkit/summarize.py ID            summary of one test (e.g. SSD_L_01); also rebuilds matrix.csv
  python3 testkit/summarize.py --matrix      rebuild results/matrix.csv and print the table
  python3 testkit/summarize.py --zip [ID]    zip with everything to upload (or only the files of ID)
  python3 testkit/summarize.py --pauses ID   table for a pause study (menu option 3 of probar_linux.sh)
  python3 testkit/summarize.py --gate        which release criteria the results in ./results cover

It only counts what was MEASURED in the files of ./results; it does not interpret causes.
Works for Linux and Windows: both write the same file names and the same flash_<ID>.txt format.
Result files written by older kit versions (Spanish names and words) are still read.
"""
import csv
import glob
import json
import os
import re
import statistics
import sys

# "results" is the current folder name; "resultados" is read if it is the only one that exists.
DIR = os.environ.get("NS_RESULTS") or (
    "results" if os.path.isdir("results") or not os.path.isdir("resultados") else "resultados")

# PROVISIONAL warning thresholds (they are warnings, not failures).
WARN_DIRTY_KB = 65536
WARN_WB_KB = 32768
WARN_DIRTY_EXTRACT_KB = 98304   # T5: extraction uses a 64 MiB window by design (+ margin)
WARN_WB_EXTRACT_KB = 98304
WARN_MEM_DROP_MB = 500
IOSTAT_PAUSE_MS = 200

TS = re.compile(r"^(\d{2}):(\d{2}):(\d{2})(?:[.,](\d{1,3}))?\s*(.*)$")
LINK_DMESG = re.compile(
    r"(?i)(iuCRC|uCRC|Aborted Command|DID_ERROR|CDB: Read\(|op 0x0:\(READ\)|callbacks suppressed)")
ALERTS_DMESG = re.compile(
    r"(?i)\b(reset|uas|i/o error|timeout|timed out|abort\w*|offline|disconnect\w*|"
    r"unrecoverable|blk_update_request|buffer i/o|failed|error)\b")

# Older result files used Spanish names and words.
NAME_ALIASES = {"memory": ("memory", "memoria"), "audit": ("audit", "auditoria"),
                "disk": ("disk", "disco"), "summary": ("summary", "resumen")}
OK_VERDICTS = ("OK", "OK with warnings", "OK con avisos")


def read(kind, ID, ext):
    """Read results/<kind>_<ID>.<ext> (also under the old Spanish name) as a list of lines; None if missing."""
    for k in NAME_ALIASES.get(kind, (kind,)):
        try:
            with open(os.path.join(DIR, f"{k}_{ID}.{ext}"), "rb") as f:
                b = f.read()
        except OSError:
            continue
        if b[:2] in (b"\xff\xfe", b"\xfe\xff"):
            t = b.decode("utf-16", "replace")
        else:
            t = b.decode("utf-8-sig", "replace")
        return t.splitlines()
    return None


def f1(x, nd=1):
    return "-" if x is None else f"{x:.{nd}f}"


def hms(sec):
    sec = int(sec) % 86400
    return f"{sec // 3600:02d}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


# ---------------------------------------------------------------- flash
def parse_flash(lines):
    r = dict(t0=None, w0=None, w1=None, v0=None, v1=None, ok=None, fin_s=None, exit=None,
             total_mb=None, first_mb=None, checksum=None, sha=None, slow=[], retry=0,
             stall=0, err=None)
    prev, off = None, 0.0
    for ln in lines:
        # The END line (FIN in older files) is written by the script without a timestamp.
        mf = re.search(r"(?:END|FIN) exit=(\d+) total=([\d.]+)s", ln)
        if mf:
            r["exit"], r["fin_s"] = int(mf.group(1)), float(mf.group(2))
    for ln in lines:
        m = TS.match(ln)
        if not m:
            continue
        ms = int(m.group(4).ljust(3, "0")) / 1000 if m.group(4) else 0.0
        t = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + ms
        if prev is not None and t + off < prev - 1:
            off += 86400          # midnight rollover
        t += off
        prev = t
        txt = m.group(5)
        if r["t0"] is None:
            r["t0"] = t
        mm = re.search(r"Writing drive: (\d+)% \((\d+)/(\d+) MB\)", txt)
        if mm:
            pct = int(mm.group(1))
            if pct == 0 and r["w0"] is None:
                r["w0"], r["first_mb"] = t, int(mm.group(2))
            if pct == 100:
                r["w1"] = t
            r["total_mb"] = int(mm.group(3))
        if "[1.5/4]" in txt and r["v0"] is None:
            r["v0"] = t
        if "[2/4]" in txt and r["v1"] is None:
            r["v1"] = t
        mo = re.search(r"\[OK\].*?Checksum: (0x[0-9a-fA-F]+)(?:.*?Image SHA256: ([0-9a-f]{64}))?", txt)
        if mo and r["ok"] is None:   # --flash-clean prints the image SHA256; --update-sys does not
            r["ok"], r["checksum"], r["sha"] = t, mo.group(1).lower(), mo.group(2)
        for off_mib, secs in re.findall(r"IO_EVENT:slow_chunk:off_mib=(\d+):total=([\d.]+)s", txt):
            r["slow"].append((int(off_mib), float(secs)))
        r["retry"] += txt.count("IO_EVENT:retry")
        r["stall"] += txt.count("IO_EVENT:stall")
        if (r["err"] is None and "IO_EVENT" not in txt and "[OK]" not in txt
                and re.search(r"(?i)\b(error|failed|exception|traceback)\b", txt)):
            r["err"] = txt.strip()[:160]
    return r


def episodes(slow):
    eps = []
    for off, secs in slow:
        if eps and off - eps[-1]["last"] <= 16:
            e = eps[-1]
            e["n"] += 1
            e["s"] += secs
            e["last"] = off
        else:
            eps.append(dict(start=off, last=off, n=1, s=secs))
    return eps


# ---------------------------------------------------------------- iostat / memory / dmesg / audit
def parse_iostat(lines):
    rows, ts, cols = [], None, None
    for ln in lines:
        m = re.match(r"^\d{4}-\d{2}-\d{2}T(\d{2}):(\d{2}):(\d{2})", ln)
        if m:
            ts = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + int(m.group(3))
            continue
        if ln.startswith("Device"):
            cols = ln.split()
            continue
        if cols and ts is not None and re.match(r"^\S+\s+[\d.,]+\s", ln):
            p = ln.split()
            if len(p) == len(cols):
                try:
                    d = {c: float(x.replace(",", ".")) for c, x in zip(cols[1:], p[1:])}
                except ValueError:
                    continue
                d["t"] = ts
                rows.append(d)
    return rows


def parse_mem(lines):
    rows = []
    for ln in lines[1:]:
        p = ln.split(",")
        if len(p) != 4:
            continue
        try:
            h, mi, s = map(int, p[0].split(":"))
            wb = int(p[2]) if p[2].strip() else None   # Windows does not measure Writeback
            rows.append((h * 3600 + mi * 60 + s, int(p[1]), wb, int(p[3])))
        except ValueError:
            continue
    return rows


# ---------------------------------------------------------------- analysis of one test
def analyze(ID):
    a = {"id": ID, "warnings": [], "failures": []}
    p = ID.rsplit("_", 2)
    a["cfg"], a["plat"], a["run"] = p if len(p) == 3 else (ID, "", "")
    is_linux = a["plat"] == "L"

    for ln in read("info", ID, "txt") or []:
        if ln.startswith(("date:", "fecha:")):
            a["date"] = ln.split(":", 1)[1].strip()
        elif ln.startswith(("tool:", "sonda:")):
            a["version"] = ln.split(":", 1)[1].strip()
    try:
        with open(os.path.join(DIR, f"diag_{ID}.json"), encoding="utf-8-sig") as f:
            dg = json.load(f)
        drv = dg.get("drive") if isinstance(dg.get("drive"), dict) else {}
        rb = dg.get("read_bench") if isinstance(dg.get("read_bench"), dict) else {}
        a["model"], a["size"] = drv.get("model", ""), drv.get("size_human", "")
        a["diag_mbps"] = rb.get("mb_per_s")
        a.setdefault("version", dg.get("tool_version"))
    except (OSError, ValueError, AttributeError):
        pass

    fl = read("flash", ID, "txt")
    fr = parse_flash(fl) if fl else None
    a["flash"] = fr
    lo = hi = None
    if fr:
        a["exit"] = fr["exit"]
        a["checksum"], a["sha12"] = fr["checksum"], (fr["sha"] or "")[:12]
        if fr["w0"] is not None and fr["w1"] is not None and fr["total_mb"]:
            a["write_s"] = fr["w1"] - fr["w0"]
            if a["write_s"] > 0:
                a["write_mbps"] = (fr["total_mb"] - fr["first_mb"]) / a["write_s"]
        if fr["v0"] is not None and fr["v1"] is not None and fr["total_mb"]:
            a["verify_s"] = fr["v1"] - fr["v0"]
            if a["verify_s"] > 0:
                a["verify_mbps"] = fr["total_mb"] / a["verify_s"]
        if fr["v1"] is not None and fr["ok"] is not None:
            a["steps_s"] = fr["ok"] - fr["v1"]
        if fr["fin_s"] is not None:
            a["total_s"] = fr["fin_s"]
        elif fr["ok"] is not None and fr["t0"] is not None:
            a["total_s"] = fr["ok"] - fr["t0"]
        eps = episodes(fr["slow"])
        a["pauses"] = eps
        lo = (fr["t0"] or 0) - 1
        hi = (fr["ok"] if fr["ok"] is not None else (fr["t0"] or 0) + (a.get("total_s") or 0)) + 1
        if fr["ok"] is None or fr["exit"] not in (0, None):
            a["failures"].append("the flash did not end in [OK] or its exit code is not 0")
        elif fr["exit"] is None:
            a["warnings"].append("the log has no END line (exit code unknown)")
        if fr["err"]:
            a["failures"].append("error message in the log: " + fr["err"])
        if fr["retry"]:
            a["warnings"].append(f"{fr['retry']} IO_EVENT:retry retries")
    else:
        a["failures"].append("missing flash_" + ID + ".txt")

    # memory
    ml = read("memory", ID, "csv")
    if ml and lo is not None:
        rows = parse_mem(ml)
        inside = [r for r in rows if lo % 86400 <= r[0] <= hi % 86400] or []
        before = [r[3] for r in rows if r[0] < lo % 86400][-10:]
        if inside:
            a["dirty_max_kb"] = max(r[1] for r in inside)
            wbs = [r[2] for r in inside if r[2] is not None]
            a["wb_max_kb"] = max(wbs) if wbs else None
            base = statistics.median(before) if before else inside[0][3]
            a["mem_drop_mb"] = max(0.0, (base - min(r[3] for r in inside)) / 1024)
            extr = ID.startswith(("T5xr-", "T5tr-", "T5zr-"))
            lim_d = WARN_DIRTY_EXTRACT_KB if extr else WARN_DIRTY_KB
            lim_w = WARN_WB_EXTRACT_KB if extr else WARN_WB_KB
            if is_linux and a["dirty_max_kb"] > lim_d:   # on Windows "Modified" is not comparable
                a["warnings"].append(f"Dirty maximum {a['dirty_max_kb']} kB")
            if a["wb_max_kb"] is not None and a["wb_max_kb"] > lim_w:
                a["warnings"].append(f"Writeback maximum {a['wb_max_kb']} kB")
            if a["mem_drop_mb"] > WARN_MEM_DROP_MB:
                a["warnings"].append(f"MemAvailable drops {a['mem_drop_mb']:.0f} MB")
    elif is_linux:
        a["warnings"].append("no memory_" + ID + ".csv")

    # iostat
    il = read("iostat", ID, "txt")
    if il and lo is not None:
        rows = [r for r in parse_iostat(il) if lo % 86400 <= r["t"] <= hi % 86400]
        if rows:
            pa = [r for r in rows if r.get("w/s", 0) > 0 and r.get("w_await", 0) > IOSTAT_PAUSE_MS]
            a["io_pause_s"] = len(pa)
            a["io_pause_t"] = [hms(r["t"]) for r in pa]
            a["io_pause_await_max"] = max((r["w_await"] for r in pa), default=None)
            a["io_peak_w"] = max(r.get("wkB/s", 0) for r in rows) / 1024
            a["io_peak_r"] = max(r.get("rkB/s", 0) for r in rows) / 1024
            a["io_aqu_max"] = max(r.get("aqu-sz", 0) for r in rows)
        elif is_linux:
            a["warnings"].append("iostat has no timestamped samples in the window (old format?)")
    elif is_linux:
        a["warnings"].append("no iostat_" + ID + ".txt")

    # Windows disk counters: time,wr_kBs,rd_kBs,wr_await_ms,queue
    wl = read("disk", ID, "csv")
    if wl and lo is not None:
        rows = []
        for ln in wl[1:]:
            q = ln.split(",")
            if len(q) == 6:   # kit of 22 Dec 2026 and earlier on Windows with a comma decimal: "23,6" was split in two
                q = [q[0], q[1], q[2], q[3] + "." + q[4], q[5]]
            try:
                h, mi, se = map(int, q[0].split(":"))
                rows.append(dict(t=h * 3600 + mi * 60 + se, w=float(q[1]), r=float(q[2]),
                                 aw=float(q[3]), qd=float(q[4])))
            except (ValueError, IndexError):
                continue
        rows = [r for r in rows if lo % 86400 <= r["t"] <= hi % 86400]
        if rows:
            pa = [r for r in rows if r["w"] > 0 and r["aw"] > IOSTAT_PAUSE_MS]
            a["io_pause_s"] = len(pa)
            a["io_pause_t"] = [hms(r["t"]) for r in pa]
            a["io_pause_await_max"] = max((r["aw"] for r in pa), default=None)
            a["io_peak_w"] = max(r["w"] for r in rows) / 1024
            a["io_peak_r"] = max(r["r"] for r in rows) / 1024
            a["io_aqu_max"] = max(r["qd"] for r in rows)
    elif not is_linux:
        a["warnings"].append("no disk_" + ID + ".csv")

    # dmesg
    dl = read("dmesg", ID, "txt")
    if dl is not None:
        al = [ln for ln in dl if ALERTS_DMESG.search(ln)]
        # CRC errors on READS that the kernel retries are kept apart from real alerts
        # (reset, disconnect, failed write...): they do not corrupt data if verification passes.
        link = [ln for ln in al if LINK_DMESG.search(ln)]
        real = [ln for ln in al if not LINK_DMESG.search(ln)]
        a["dmesg_lines"], a["dmesg_alerts"], a["dmesg_ex"] = len(dl), len(real), (real or link)[:5]
        a["link_n"] = len(link)
        if real:
            a["failures"].append(f"dmesg has {len(real)} alert lines (reset/uas/error...)")
    elif is_linux:
        a["warnings"].append("no dmesg_" + ID + ".txt")

    # T2 audit
    au = read("audit", ID, "txt")
    if au is not None:
        txt = "\n".join(au)
        exits = [int(x) for x in re.findall(r"\[exit=(\d+)\]", txt)]
        stored = re.search(r"Stored: (0x[0-9a-fA-F]+)", txt)
        a["t2_exits"] = exits
        a["t2_stored"] = stored.group(1).lower() if stored else None
        m2 = re.search(r"\[exit2=(\d+)\]", txt)
        fs2 = int(m2.group(1)) if m2 else None
        if is_linux and len(exits) >= 3:          # order: sfdisk, fsck.exfat, --detect
            fs1, others = exits[1], [exits[0], exits[2]]
        else:
            fs1, others = (0 if "clean" in txt else None), exits
        a["t2_fsck_clean"] = (fs1 == 0) if is_linux else None
        base_ok = bool(exits) and all(e == 0 for e in others) \
            and a["t2_stored"] is not None and a["t2_stored"] == a.get("checksum")
        if is_linux and fs1 not in (0, None) and fs2 == 0:
            a["warnings"].append(f"fsck.exfat failed on the first pass (exit {fs1}) and passed after flushing the cache: "
                                 "consistent with a stale kernel cache; compare the direct and cached reads in the audit")
            a["t2_fsck_clean"] = True
        a["t2_ok"] = base_ok and (a["t2_fsck_clean"] if is_linux else True)
        if not a["t2_ok"]:
            a["failures"].append("T2 audit not clean (exit code, fsck or stored checksum)")
    else:
        a["warnings"].append("no audit_" + ID + ".txt")

    if a.get("link_n"):
        data_ok = a.get("exit") == 0 and a.get("t2_ok") is not False
        if data_ok:
            a["warnings"].append(f"USB LINK: {a['link_n']} CRC error lines on reads retried by the kernel; "
                                 "verification and audit pass (data is correct). Check cable, port and adapter")
        else:
            a["failures"].append(f"USB LINK: {a['link_n']} CRC error lines and the flash or the audit is not clean")
    a["verdict"] = "FAIL" if a["failures"] else ("OK with warnings" if a["warnings"] else "OK")
    return a


# ---------------------------------------------------------------- output
def text(a):
    is_l = a["plat"] == "L"
    L = []
    add = L.append
    add(f"=== SUMMARY {a['id']} ===")
    add(f"config {a['cfg']} | platform {a['plat']} | test {a['run']} | {a.get('date', '-')}")
    add(f"version: {a.get('version', '-')} | drive: {a.get('model', '-')} {a.get('size', '')}".rstrip())
    if a.get("diag_mbps") is not None:
        add(f"--diag read: {f1(a['diag_mbps'])} MB/s")
    add("")
    add(f"FLASH    exit={a.get('exit', '-')}  checksum={a.get('checksum', '-')}  image={a.get('sha12', '-')}")
    add(f"  write        {f1(a.get('write_s'))} s   {f1(a.get('write_mbps'), 0)} MB/s")
    add(f"  verification {f1(a.get('verify_s'))} s   {f1(a.get('verify_mbps'), 0)} MB/s")
    add(f"  final steps  {f1(a.get('steps_s'))} s")
    add(f"  TOTAL        {f1(a.get('total_s'))} s")
    eps = a.get("pauses") or []
    fr = a.get("flash") or {}
    if eps:
        pos = ", ".join(f"{e['start']}-{e['last'] + 8}" for e in eps)
        add(f"PAUSES (slow_chunk)  {len(eps)} episode(s), {sum(e['s'] for e in eps):.1f} s in slow windows; MiB: {pos}")
    else:
        add("PAUSES (slow_chunk)  none")
    if fr.get("retry") or fr.get("stall"):
        add(f"  IO_EVENT retry={fr.get('retry')} stall={fr.get('stall')}")
    add("")
    if "dirty_max_kb" in a:
        wb = "n/a" if a["wb_max_kb"] is None else f"{a['wb_max_kb']} kB"
        add(f"MEMORY   {'Dirty' if is_l else 'Modified'} max {a['dirty_max_kb']} kB | Writeback max {wb} | "
            f"Available drops {a['mem_drop_mb']:.0f} MB")
    if "io_pause_s" in a:
        add(f"{'IOSTAT' if is_l else 'DISK  '}   write peak {a['io_peak_w']:.0f} MB/s | read peak {a['io_peak_r']:.0f} MB/s | "
            f"aqu-sz max {a['io_aqu_max']:.1f}")
        if a["io_pause_s"]:
            add(f"         {a['io_pause_s']} s with w_await > {IOSTAT_PAUSE_MS} ms "
                f"(max {a['io_pause_await_max']:.0f} ms) at {', '.join(a['io_pause_t'])}")
        else:
            add(f"         no second with w_await > {IOSTAT_PAUSE_MS} ms")
    if "dmesg_alerts" in a:
        add(f"DMESG    {a['dmesg_lines']} lines, {a['dmesg_alerts']} alerts"
            + (f", {a['link_n']} USB link (CRC on reads)" if a.get("link_n") else ""))
        for ln in a["dmesg_ex"]:
            add("         " + ln.strip()[:150])
    if "t2_ok" in a:
        add(f"T2 AUDIT exits={a['t2_exits']}  fsck clean={a['t2_fsck_clean'] if is_l else 'n/a'}  "
            f"stored={a['t2_stored']}  matches flash={a['t2_ok']}")
    add("")
    add(f"VERDICT: {a['verdict']}")
    for x in a["failures"]:
        add("  FAIL: " + x)
    for x in a["warnings"]:
        add("  warning: " + x)
    return "\n".join(L)


COLUMNS = ["id", "cfg", "plat", "run", "date", "version", "model", "diag_mbps", "sha12", "exit",
           "checksum", "write_s", "write_mbps", "verify_s", "verify_mbps", "steps_s", "total_s",
           "pauses_n", "pauses_pos_mib", "pauses_s", "io_retry", "io_stall", "dirty_max_kb",
           "wb_max_kb", "mem_drop_mb", "io_pause_s", "io_peak_w", "io_peak_r", "dmesg_alerts",
           "t2_ok", "verdict"]


def row(a):
    fr = a.get("flash") or {}
    eps = a.get("pauses") or []
    d = dict(a)
    d["sha12"] = a.get("sha12", "")
    d["pauses_n"] = len(eps)
    d["pauses_pos_mib"] = " ".join(f"{e['start']}-{e['last'] + 8}" for e in eps)
    d["pauses_s"] = round(sum(e["s"] for e in eps), 1)
    d["io_retry"], d["io_stall"] = fr.get("retry", ""), fr.get("stall", "")
    d["io_peak_w"] = round(a["io_peak_w"], 1) if "io_peak_w" in a else ""
    d["io_peak_r"] = round(a["io_peak_r"], 1) if "io_peak_r" in a else ""
    out = {}
    for c in COLUMNS:
        v = d.get(c, "")
        out[c] = round(v, 1) if isinstance(v, float) else v
    return out


def existing_ids():
    ids = []
    for p in glob.glob(os.path.join(DIR, "flash_*.txt")):
        ids.append(os.path.basename(p)[len("flash_"):-len(".txt")])

    def key(i):
        p = i.rsplit("_", 2)
        return (p[0], p[1] if len(p) == 3 else "", int(p[2]) if len(p) == 3 and p[2].isdigit() else 0)
    return sorted(ids, key=key)


def matrix(quiet=False):
    res = [analyze(i) for i in existing_ids()]
    for a in res:    # negative tests: the flash is EXPECTED to end with an error (exit 6, 3...); not a failure
        if a["id"].startswith(("T6ax-", "T5spr-", "T6bx-", "T6cx-")):
            a["verdict"] = "NEGATIVE (expected)"
    with open(os.path.join(DIR, "matrix.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        for a in res:
            w.writerow(row(a))
    if quiet:
        return res
    print(f"\n=== MATRIX ({DIR}/matrix.csv) ===")
    print(f"{'ID':<12}{'total s':>9}{'wr MB/s':>10}{'ver MB/s':>10}{'pauses':>8}  verdict")
    for a in res:
        print(f"{a['id']:<12}{f1(a.get('total_s')):>9}{f1(a.get('write_mbps'), 0):>10}"
              f"{f1(a.get('verify_mbps'), 0):>10}{len(a.get('pauses') or []):>8}  {a['verdict']}")
    groups = {}
    for a in res:
        if a.get("total_s") is not None and a["verdict"] != "FAIL":
            groups.setdefault((a["cfg"], a["plat"]), []).append(a["total_s"])
    if groups:
        print("\nBy configuration and platform (tests without FAIL only):")
        for (c, pl), v in sorted(groups.items()):
            print(f"  {c} {pl}: n={len(v)}  total {min(v):.1f}-{max(v):.1f} s")
    shas = {a.get("sha12") for a in res if a.get("sha12")}
    if len(shas) > 1:
        print(f"\nWARNING: the matrix has {len(shas)} different images: {sorted(shas)}. "
              "Comparisons are only valid with the same image.")
    return res


def package(ID=None):
    """Zip with what must be uploaded: all of results/ (no hidden files) or only the files of ID (+ matrices)."""
    import zipfile
    import time
    base = os.path.abspath(DIR)
    slug = ""
    if ID:   # model of the medium (from "model:" in info_<ID>.txt, no serial number) so the zips can be told apart
        for ln in read("info", ID, "txt") or []:
            if ln.startswith("model:"):
                slug = re.sub(r"[^A-Za-z0-9]+", "-", ln.split(":", 1)[1]).strip("-")[:24].strip("-")
                break
    name = f"upload_{ID or 'all'}{'_' + slug if slug else ''}_{time.strftime('%Y%m%d-%H%M%S')}.zip"
    dest = os.path.join(base, name)
    n = 0
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(base)):
            path = os.path.join(base, f)
            if f.startswith(".") or not os.path.isfile(path) or f.endswith(".zip"):
                continue
            if ID and (f"_{ID}." not in f and f"_{ID}_" not in f
                       and f not in ("matrix.csv", "extras.csv", "matriz.csv")):
                continue
            z.write(path, f)
            n += 1
    print(f"Zip to upload: {dest}  ({n} files, {os.path.getsize(dest)//1024} KiB)")
    return 0


# ---------------------------------------------------------------- pause study
def dd_report(lines):
    """Seconds and MB/s from dd's closing line ('N bytes (...) copied, S s, R MB/s')."""
    for ln in lines or []:
        m = re.search(r"(\d+) bytes .*?copied, ([\d.,]+) s", ln)
        if m:
            by, sec = int(m.group(1)), float(m.group(2).replace(",", "."))
            return by, sec, (by / 1e6 / sec if sec > 0 else None)
    return None, None, None


def pauses(SID):
    """Table of a pause study: one row per dd run, from the files written by probar_linux.sh option 3."""
    meta = read("pauses", SID, "csv")
    if not meta:
        print(f"No {DIR}/pauses_{SID}.csv")
        return 1
    print(f"=== PAUSE STUDY {SID} ===")
    print("Only measured values. 'slow s' = seconds with w_await > "
          f"{IOSTAT_PAUSE_MS} ms while writing; 'first slow at' = MB written before the first such second.")
    print(f"{'run':<4}{'var':<5}{'start':>9}{'dur s':>8}{'dd MB/s':>9}{'peak MB/s':>11}"
          f"{'slow s':>8}{'max await':>11}{'first slow at':>15}{'temp C':>8}{'end C':>7}")
    for ln in meta[1:]:
        q = ln.split(",")
        if len(q) < 4:
            continue
        run, var, start, temp = q[0], q[1], q[2], (q[3] if q[3] else "-")
        temp_end = q[4] if len(q) > 4 and q[4] else "-"   # older studies have no end temperature
        tag = f"{SID}_r{run}{var}"
        dd = read("pauses", tag + "_dd", "txt")
        by, sec, mbps = dd_report(dd)
        io = parse_iostat(read("pauses", tag + "_iostat", "txt") or [])
        wr = [r for r in io if r.get("w/s", 0) > 0]
        slow = [r for r in wr if r.get("w_await", 0) > IOSTAT_PAUSE_MS]
        peak = max((r.get("wkB/s", 0) for r in wr), default=0) / 1024
        first = None
        if slow:
            first = sum(r.get("wkB/s", 0) for r in wr if r["t"] < slow[0]["t"]) / 1024
        mx = max((r["w_await"] for r in slow), default=0)
        print(f"{run:<4}{var:<5}{start:>9}{f1(sec):>8}{f1(mbps, 0):>9}{peak:>11.0f}"
              f"{len(slow):>8}{mx:>11.0f}{(f'{first:.0f} MB' if first is not None else '-'):>15}{temp:>8}{temp_end:>7}")
    return 0


# ---------------------------------------------------------------- release gate
GATE_EXTRAS = ["T3", "T4", "T5x", "T5t", "T5z", "T5sp", "T6a", "T6b", "T6c", "T7", "T8"]
GATE_REQUIRED = ("HDD", "SSD")


def _read_csv(name):
    try:
        with open(os.path.join(DIR, name), newline="", encoding="utf-8") as f:
            return list(csv.DictReader(f))
    except OSError:
        return []


def _cfg_of(id_):
    m = re.match(r"^(?:T\d+[A-Za-z]*-)?(.+?)_([LW])_(\d+)$", id_)
    return (m.group(1), m.group(2)) if m else (None, None)


def gate():
    """Which release-gate points are covered by what is in results/ (read-only)."""
    mat = matrix(quiet=True) and _read_csv("matrix.csv")
    ext = _read_csv("extras.csv")
    if not mat:
        print("No flash results found: run the flash test first.")
        return 1
    per_cfg = {}
    for r in mat:
        cfg, plat = _cfg_of(r["id"])
        if cfg is None or r.get("exit") != "0":
            continue
        d = per_cfg.setdefault((cfg, plat), {"ok": 0, "cks": set(), "bad": 0})
        if r["t2_ok"] == "True" and r["verdict"] in OK_VERDICTS:
            d["ok"] += 1
            d["cks"].add(r["checksum"])
        else:
            d["bad"] += 1
    ext_ok = {}
    for r in ext:
        verdict = r.get("verdict") or r.get("veredicto") or ""
        m = re.match(r"^(T\w+?)-(.+?)_([LW])_\d+$", r["id"])
        if m and verdict in OK_VERDICTS:
            ext_ok.setdefault((m.group(2), m.group(3)), set()).add(m.group(1))
    rows = []

    def add(txt, state, det=""):
        rows.append((state, txt, det))

    linux_cfgs = sorted({c for (c, p) in per_cfg if p == "L"})
    for c in GATE_REQUIRED:
        d = per_cfg.get((c, "L"))
        if not d:
            add(f"{c}: T1/T2 x3, same checksum", "MISSING", "no flashes")
        else:
            good = d["ok"] >= 3 and len(d["cks"]) == 1 and d["bad"] == 0
            add(f"{c}: T1/T2 x3, same checksum", "OK" if good else "MISSING",
                f"{d['ok']} clean flashes, {len(d['cks'])} checksum(s), {d['bad']} with problems")
        tests = ext_ok.get((c, "L"), set())
        missing = [t for t in GATE_EXTRAS if t not in tests]
        add(f"{c}: extra tests ({', '.join(GATE_EXTRAS)})", "OK" if not missing else "MISSING",
            "all" if not missing else "missing: " + ", ".join(missing))
    for c in linux_cfgs:
        if c in GATE_REQUIRED:
            continue
        d = per_cfg[(c, "L")]
        add(f"{c}: T1 and T2 at least once", "OK" if d["ok"] >= 1 and d["bad"] == 0 else "MISSING",
            f"{d['ok']} clean flashes")
    if not any(c.lower().startswith(("sd", "microsd")) for c in linux_cfgs):   # also the old SD-A / SD-B codes
        add("microSD: T1 and T2 at least once", "MISSING", "no microSD results")
    win = [(c, d) for (c, p), d in per_cfg.items() if p == "W"]
    add("Windows: one flash from this tree", "OK" if any(d["ok"] for c, d in win) else "MISSING",
        ", ".join(f"{c}: {d['ok']} clean" for c, d in win) or "no W results")
    add("Windows: one flash from the GUI", "MANUAL", "cannot be inferred from the files")
    add("pytest passes", "MANUAL", "python3 -m pytest -q tests")
    add("VERSION, CHANGELOG and README consistent", "MANUAL", "check by hand before publishing")
    failed = [r["id"] for r in mat if r["verdict"] == "FAIL"]
    print("=== RELEASE GATE (summary of what is in results/; it is not an approval) ===")
    mark = {"OK": "[OK]     ", "MISSING": "[MISSING]", "MANUAL": "[MANUAL] "}
    for state, txt, det in rows:
        print(f"{mark[state]} {txt}" + (f"  -> {det}" if det else ""))
    if failed:
        print("\nNOTE: tests with verdict FAIL in the matrix: " + ", ".join(failed))
    n_m = sum(1 for s, _, _ in rows if s == "MISSING")
    print(f"\nAutomatic items pending: {n_m}  |  manual checks: {sum(1 for s, _, _ in rows if s == 'MANUAL')}")
    return 0


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__)
        return 2
    if args[0] == "--gate":
        return gate()
    if args[0] in ("--zip", "--pack"):
        return package(args[1] if len(args) > 1 else None)
    if args[0] == "--pauses":
        return pauses(args[1]) if len(args) > 1 else 2
    if args[0] not in ("--matrix", "--matriz"):
        ID = args[0]
        if not os.path.exists(os.path.join(DIR, f"flash_{ID}.txt")):
            print(f"{DIR}/flash_{ID}.txt does not exist")
            return 1
        a = analyze(ID)
        t = text(a)
        with open(os.path.join(DIR, f"summary_{ID}.txt"), "w", encoding="utf-8") as f:
            f.write(t + "\n")
        print(t)
    matrix()
    return 0


if __name__ == "__main__":
    sys.exit(main())
