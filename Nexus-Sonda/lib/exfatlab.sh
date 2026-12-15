#!/usr/bin/env bash
# [EASTER EGG - exfatlab.sh] When I looked at the Nexus a spark lit up inside me: a template is just a frozen memory of a disk that actually booted.
set -euo pipefail
export PATH="/usr/local/sbin:/usr/sbin:/sbin:$PATH"
SUDO="sudo"; [ "$(id -u)" -eq 0 ] && SUDO=""

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JSON_OUT=false
CONFIRM=false
ACTION=""
TARGET=""
NAME=""
TPL_FILE=""
TPL_DIR="${SONDA_TEMPLATES_DIR:-$HOME/.config/nexus-sonda/templates}"

emit_err() {
    if $JSON_OUT; then
        python3 -c 'import json,sys; print(json.dumps({"ok":False,"code":int(sys.argv[1]),"error":sys.argv[2]}))' "$1" "$2"
    else
        echo "ERROR [$1]: $2" >&2
    fi
    exit "$1"
}

while [ $# -gt 0 ]; do
    case "$1" in
        --scan|--rebuild-exfat|--match) ACTION="${1#--}"; TARGET="${2:-}"; shift 2 ;;
        --name) NAME="${2:-}"; shift 2 ;;
        --template) TPL_FILE="${2:-}"; shift 2 ;;
        --templates-dir) TPL_DIR="${2:-}"; shift 2 ;;
        --confirm) CONFIRM=true; shift ;;
        --json) JSON_OUT=true; shift ;;
        -h|--help) echo "Usage: exfatlab.sh --scan <dev|img> --name <tpl> | --rebuild-exfat <dev> --template <json> | --match <img|dev> [--templates-dir <dir>] [--json]"; exit 0 ;;
        *) emit_err 1 "unknown_arg:$1" ;;
    esac
done

[ -n "$ACTION" ] && [ -n "$TARGET" ] || emit_err 1 "missing_args"
[ -e "$TARGET" ] || emit_err 2 "target_not_found:$TARGET"
mkdir -p "$TPL_DIR"

if [ "$ACTION" = "scan" ]; then
    echo "[1/4] Reading partition layout from $TARGET..." >&2
    [ -n "$NAME" ] || emit_err 1 "missing_name"
    SAFE_NAME=$(echo "$NAME" | tr -cd 'a-zA-Z0-9._-')
    [ -n "$SAFE_NAME" ] || emit_err 1 "invalid_name"
    OUT_JSON="$TPL_DIR/${SAFE_NAME}.json"
    OUT_BIN="$TPL_DIR/${SAFE_NAME}-exfat-metadata.bin"
    MNT_TMP=$(mktemp -d /tmp/sonda_molde_XXXXXX)
    cleanup() { $SUDO umount "$MNT_TMP" 2>/dev/null || true; rmdir "$MNT_TMP" 2>/dev/null || true; }
    trap cleanup EXIT

    IRIS_JSON=$(python3 "$SCRIPT_DIR/iris.py" "$TARGET" 2>/dev/null || true)
    if echo "$IRIS_JSON" | grep -q '"PURE_APA_NATIVE'; then
        python3 - "$TARGET" "$SAFE_NAME" "$OUT_JSON" "$IRIS_JSON" "$JSON_OUT" << 'PYPURE'
import hashlib, json, os, sys
target, name, out_json, iris_raw, j_out = sys.argv[1:]
iris = json.loads(iris_raw)
h = hashlib.sha256()
with open(target, "rb") as f:
    for ch in iter(lambda: f.read(1048576), b""):
        h.update(ch)
tpl = {
    "format": "nexus-sonda-exfatlab-v1",
    "layout": "pure_apa",
    "name": name,
    "source_name": os.path.basename(target),
    "partition3": {"start": 0, "size": 0, "type": "0", "sectorsize": 512},
    "exfat": {"label": "", "cluster_bytes": 0, "folders": [], "non_empty_detected": []},
    "apa_summary": {"partitions_count": iris.get("apa_partitions_count", 0), "end_sector": iris.get("apa_end_sector_est", 0)},
    "hashes": {"system_sha256": h.hexdigest(), "metadata_bin": "", "metadata_sha256": ""}
}
with open(out_json, "w", encoding="utf-8") as f:
    json.dump(tpl, f, indent=2)
print(json.dumps({"ok": True, "template": out_json, "layout": "pure_apa", "folders_count": 0}) if j_out == "true" else f"Template saved (Pure APA Native): {out_json}")
PYPURE
        exit 0
    fi
    INFO=$(python3 - "$TARGET" << 'PYINFO'
import json, os, stat, subprocess, sys
tgt = sys.argv[1]
try:
    if stat.S_ISBLK(os.stat(tgt).st_mode):
        raw = subprocess.check_output(["lsblk", "-b", "-J", "-o", "PATH,START,SIZE,PARTTYPE,LOG-SEC", tgt], text=True)
        devs = json.loads(raw).get("blockdevices", [])
        kids = devs[0].get("children", []) if devs else []
        if len(kids) >= 3:
            p3 = kids[2]
            sec = int(p3.get("log-sec") or 512)
            st = int(p3["start"])
            sz = int(p3["size"]) // sec
            tp = (p3.get("parttype") or "0x7").replace("0x", "")
            print(f"{st} {sz} {tp} {sec}")
            sys.exit(0)
    raw = subprocess.check_output(["sfdisk", "-J", tgt], text=True)
    t = json.loads(raw)["partitiontable"]
    ps = {x["node"].rstrip()[-1]: x for x in t.get("partitions", [])}
    p3 = ps.get("3")
    if p3:
        print(f"{p3['start']} {p3['size']} {p3.get('type', '7')} {t.get('sectorsize', 512)}")
        sys.exit(0)
except Exception:
    pass
sys.exit(1)
PYINFO
) || emit_err 3 "no_part3_mbr"
    P3_START=$(echo "$INFO" | awk '{print $1}')
    P3_SIZE=$(echo "$INFO" | awk '{print $2}')
    P3_TYPE=$(echo "$INFO" | awk '{print $3}')
    SEC_SZ=$(echo "$INFO" | awk '{print $4}')
    OFF_BYTES=$((P3_START * SEC_SZ))

    if [ -b "$TARGET" ]; then
        PART3=$(lsblk -rno PATH,TYPE "$TARGET" | awk '$2=="part"{print $1}' | sed -n '3p')
        [ -b "$PART3" ] || emit_err 3 "part3_block_missing"
        CUR_MNT=$(lsblk -rno MOUNTPOINT "$PART3" | head -n1)
        if [ -n "$CUR_MNT" ]; then
            SCAN_DIR="$CUR_MNT"
        else
            $SUDO mount -o ro "$PART3" "$MNT_TMP" || emit_err 4 "mount_ro_failed"
            SCAN_DIR="$MNT_TMP"
        fi
        $SUDO dd if="$PART3" of="$OUT_BIN" bs=512 count=40192 status=none 2>/dev/null || rm -f "$OUT_BIN"
        VOL_LBL=$($SUDO blkid -o value -s LABEL "$PART3" 2>/dev/null || echo "PS2")
        CLUST_SZ=$($SUDO dump.exfat "$PART3" 2>/dev/null | awk -F: '/Cluster size/{gsub(/ /,"",$2); print $2}' || echo "32768")
    else
        $SUDO mount -o "ro,loop,offset=$OFF_BYTES" "$TARGET" "$MNT_TMP" || emit_err 4 "loop_mount_ro_failed"
        SCAN_DIR="$MNT_TMP"
        dd if="$TARGET" of="$OUT_BIN" bs=512 skip="$P3_START" count=40192 status=none 2>/dev/null || rm -f "$OUT_BIN"
        VOL_LBL=$(blkid -p -o value -s LABEL -O "$OFF_BYTES" "$TARGET" 2>/dev/null || echo "PS2")
        CLUST_SZ="32768"
    fi

    echo "[2/4] Scanning exFAT folders and extracting metadata..." >&2
    python3 - "$TARGET" "$SAFE_NAME" "$SCAN_DIR" "$OUT_JSON" "$OUT_BIN" "$P3_START" "$P3_SIZE" "$P3_TYPE" "$SEC_SZ" "$VOL_LBL" "$CLUST_SZ" "$JSON_OUT" << 'PYEOF'
import hashlib, json, os, sys
target, name, scan_dir, out_json, out_bin, p3_start, p3_size, p3_type, sec_sz, label, clust, j_out = sys.argv[1:]
p3_start, p3_size, sec_sz = int(p3_start), int(p3_size), int(sec_sz)
folders, non_empty = [], []
for root, dirs, files in os.walk(scan_dir):
    dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "System Volume Information")
    rel = os.path.relpath(root, scan_dir)
    if rel != ".":
        folders.append(rel)
        vis_f = [x for x in files if not x.startswith(".")]
        if vis_f:
            non_empty.append(f"{rel} ({len(vis_f)})")
if non_empty:
    sys.stderr.write(f"[AVISO] ¡Eeehh, que no está vacía! Sonda espera carpetas vacías; se ignorarán archivos en: {chr(44).join(non_empty[:5])}\n")
    sys.stderr.flush()

h_sys = hashlib.sha256()
rem = p3_start * sec_sz; tot = rem; done = 0
with open(target, "rb") as f:
    while rem > 0:
        chunk = f.read(min(1048576, rem))
        if not chunk: break
        h_sys.update(chunk)
        rem -= len(chunk); done += len(chunk)
        if tot > 0 and done % (256 * 1048576) == 0:
            sys.stderr.write(f"\r[3/4] Hashing system sectors: {int(done * 100 / tot)}% ({done // 1048576}/{tot // 1048576} MB)")
            sys.stderr.flush()
sys.stderr.write("\n[4/4] Finalizing template JSON...\n"); sys.stderr.flush()

bin_sha = ""
if os.path.isfile(out_bin):
    hb = hashlib.sha256()
    with open(out_bin, "rb") as f:
        for ch in iter(lambda: f.read(1048576), b""): hb.update(ch)
    bin_sha = hb.hexdigest()

tpl = {
    "format": "nexus-sonda-exfatlab-v1",
    "name": name,
    "source_name": os.path.basename(target),
    "partition3": {"start": p3_start, "size": p3_size, "type": p3_type, "sectorsize": sec_sz},
    "exfat": {"label": label or "PS2", "cluster_bytes": int(clust) if str(clust).isdigit() else 32768, "folders": folders, "non_empty_detected": non_empty},
    "hashes": {"system_sha256": h_sys.hexdigest(), "metadata_bin": os.path.basename(out_bin) if bin_sha else "", "metadata_sha256": bin_sha}
}
with open(out_json, "w", encoding="utf-8") as f:
    json.dump(tpl, f, indent=2)
print(json.dumps({"ok": True, "template": out_json, "folders_count": len(folders), "label": tpl["exfat"]["label"]}) if j_out == "true" else f"Template saved: {out_json} ({len(folders)} folders)")
PYEOF
    exit 0
fi

if [ "$ACTION" = "rebuild-exfat" ]; then
    $CONFIRM || emit_err 2 "confirmation_required_use_--confirm"
    [ -b "$TARGET" ] || emit_err 2 "target_must_be_block_device"
    [ -x "$SCRIPT_DIR/osdetect.sh" ] && "$SCRIPT_DIR/osdetect.sh" --plain "$TARGET" >/dev/null || emit_err 6 "os_protected_device:$TARGET"
    [ -f "$TPL_FILE" ] || emit_err 2 "template_not_found:$TPL_FILE"
    for mp in $(lsblk -rno MOUNTPOINT "$TARGET" | awk 'NF'); do $SUDO umount -l "$mp" 2>/dev/null || true; done
    META=$(python3 -c "import json,sys; d=json.load(open(sys.argv[1])); p=d['partition3']; e=d['exfat']; print(p['start'], p.get('type','7'), e.get('cluster_bytes',32768), e.get('label','PS2'))" "$TPL_FILE")
    P3_START=$(echo "$META" | awk '{print $1}')
    P3_TYPE=$(echo "$META" | awk '{print $2}')
    CLUST_B=$(echo "$META" | awk '{print $3}')
    VOL_LBL=$(echo "$META" | awk '{print $4}')
    DEV_SEC=$(($($SUDO blockdev --getsize64 "$TARGET") / 512))
    MAX_MBR=4294967295
    NEW_SZ=$(( (DEV_SEC > MAX_MBR ? MAX_MBR : DEV_SEC) - P3_START ))
    [ "$NEW_SZ" -gt 40960 ] || emit_err 3 "disk_too_small_for_template"

    PART3=$(lsblk -rno PATH,TYPE "$TARGET" | awk '$2=="part"{print $1}' | sed -n '3p')
    if [ -b "$PART3" ]; then
        echo "${P3_START},${NEW_SZ},${P3_TYPE}" | $SUDO sfdisk --no-reread -N 3 "$TARGET" >/dev/null || emit_err 5 "sfdisk_rebuild_failed"
    else
        echo "${P3_START},${NEW_SZ},${P3_TYPE}" | $SUDO sfdisk --no-reread -a "$TARGET" >/dev/null || emit_err 5 "sfdisk_append_failed"
    fi
    $SUDO partprobe "$TARGET" 2>/dev/null || true; sleep 1
    PART3=$(lsblk -rno PATH,TYPE "$TARGET" | awk '$2=="part"{print $1}' | sed -n '3p')
    [ -b "$PART3" ] || emit_err 3 "part3_block_missing"
    $SUDO mkfs.exfat -c "$((CLUST_B / 1024))K" -L "$VOL_LBL" "$PART3" >/dev/null || emit_err 5 "mkfs_exfat_failed"
    [ -x "$BALIZA" ] && $SUDO "$BALIZA" --fix-checksum "$TARGET" >/dev/null || true

    MNT_TMP=$(mktemp -d /tmp/sonda_rebuild_XXXXXX)
    trap '$SUDO umount "$MNT_TMP" 2>/dev/null || true; rmdir "$MNT_TMP" 2>/dev/null || true' EXIT
    $SUDO mount "$PART3" "$MNT_TMP" || emit_err 4 "mount_rebuild_failed"
    python3 -c 'import json,os,sys; d=json.load(open(sys.argv[1])); [os.makedirs(os.path.join(sys.argv[2], f), exist_ok=True) for f in d["exfat"].get("folders",[])]' "$TPL_FILE" "$MNT_TMP"
    sync -f "$MNT_TMP"
    $JSON_OUT && echo '{"ok":true,"action":"rebuild-exfat"}' || echo "exFAT rebuilt and expanded successfully."
    exit 0
fi

if [ "$ACTION" = "match" ]; then
    python3 - "$TARGET" "$TPL_DIR" "$JSON_OUT" << 'PYEOF'
import glob, hashlib, json, os, subprocess, sys
target, tpl_dir, j_out = sys.argv[1:]
try:
    t = json.loads(subprocess.check_output(["sfdisk", "-J", target], text=True))["partitiontable"]
    ps = {x["node"][-1]: x for x in t.get("partitions", [])}
    p3_start = int(ps["3"]["start"]) if "3" in ps else -1
    sec_sz = int(t.get("sectorsize", 512))
except Exception:
    p3_start, sec_sz = -1, 512

sys_sha = ""
if p3_start > 0:
    h = hashlib.sha256()
    rem = p3_start * sec_sz
    with open(target, "rb") as f:
        while rem > 0:
            ch = f.read(min(1048576, rem))
            if not ch: break
            h.update(ch); rem -= len(ch)
    sys_sha = h.hexdigest()

for jf in sorted(glob.glob(os.path.join(tpl_dir, "*.json"))):
    try:
        d = json.load(open(jf, encoding="utf-8"))
        if d.get("format") != "nexus-sonda-exfatlab-v1": continue
        if d["hashes"].get("system_sha256") == sys_sha and d["partition3"].get("start") == p3_start:
            missing = []
            mbin = d["hashes"].get("metadata_bin", "")
            if mbin and not os.path.isfile(os.path.join(tpl_dir, mbin)):
                missing.append(mbin)
            res = {"ok": True, "matched": True, "template": jf, "name": d["name"], "missing_files": missing}
            print(json.dumps(res) if j_out == "true" else f"Matched template: {d['name']} (missing={missing})")
            sys.exit(0)
    except Exception:
        continue

res = {"ok": True, "matched": False, "template": "", "missing_files": []}
print(json.dumps(res) if j_out == "true" else "No matching template found.")
PYEOF
fi
