#!/bin/bash
# [EASTER EGG - goldendisk.sh] "If I have learned anything today, it is because I have stood on the shoulders of Giants." — Nexus Sonda variant on newton/gravity (v0.9.8-rc3)
set -euo pipefail
sudo() { [ "${EUID:-$(id -u)}" -eq 0 ] && "$@" || command sudo "$@"; }
if [ "${NEXUS_INHIBITED:-0}" != "1" ] && command -v systemd-inhibit >/dev/null 2>&1; then
    export NEXUS_INHIBITED=1
    exec systemd-inhibit --what=idle:sleep:handle-lid-switch --who="Nexus Sonda" --why="Flashing PSBBN drive" "$0" "$@"
fi
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
IRIS="${SCRIPT_DIR}/iris.py"
DTR="${SCRIPT_DIR}/dtr.py"
PROFILES_DIR="${ROOT_DIR}/share/profiles"

# Exit codes: 0=OK, 2=Aborted/NoConfirm, 3=Geom/Profile, 4=DD, 5=Part/Format, 6=OSProtected
ACTION=""; IMG=""; DEV=""; PROFILE="auto"; CONFIRM=0; OUT="human"; VERIFY_MODE="strict"; DRY_RUN=0

emit_json_ok() {
    python3 -c 'import json, sys
d = {"schema_version": 1, "status": "ok"}
for kv in sys.argv[1:]:
    k, _, v = kv.partition("=")
    if v == "__true__": d[k] = True
    elif v == "__false__": d[k] = False
    elif v != "": d[k] = v
print(json.dumps(d))' "$@"
}

emit_err() {
    local code="$1" raw="$2"
    local human
    human=$(python3 -c 'import sys
r=sys.argv[1]; k,_,v=r.partition(":")
m={
  "unknown_arg": f"Unknown argument: {v}.",
  "missing_action": "No action specified (--flash-clean, --update-sys, or --fix-checksum).",
  "invalid_verify_mode": f"Invalid verification mode: {v} (use strict or fast).",
  "confirmation_required_use_--confirm": "Safety confirmation required: add --confirm to execute.",
  "device_not_found": f"Target block device not found: {v}.",
  "not_a_whole_disk": f"Target must be a whole disk, not a partition ({v}).",
  "device_read_only": f"Target device is write-protected / read-only ({v}).",
  "image_not_found": f"Source image file not found: {v}.",
  "iris_detect_failed": "Iris failed to inspect the source image.",
  "unknown_or_non_apa_image": "Image does not contain a valid PlayStation 2 APA structure.",
  "profile_mismatch": f"Image profile does not match selected profile ({v.replace("_"," ")}).",
  "cannot_read_target_size": f"Unable to determine capacity of target drive {v}.",
  "target_too_small": f"Target drive is smaller than the source image ({v.replace("_"," ")}).",
  "unsupported_sector_size": f"Unsupported logical sector size ({v} bytes; 512 bytes required).",
  "umount_busy": f"Cannot unmount busy volume on target drive ({v}). Close open files and retry.",
  "update_requires_hybrid_apa_exfat": f"Non-destructive update requires a Hybrid APA+exFAT layout (found: {v}).",
  "part3_missing": f"Partition 3 not found on target drive ({v}). Run a clean flash first.",
  "part3_not_exfat": f"Partition 3 is not formatted as exFAT (found: {v}).",
  "geom_mismatch": "Partition geometry differs from the source image. Run a clean flash instead.",
  "dd_update_or_verify_failed": "System region write or SHA-256 verification failed.",
  "sfdisk_p3_failed": "Failed to restore Partition 3 entry in MBR.",
  "dd_write_failed": "Raw disk write failed or was interrupted.",
  "verification_failed": "SHA-256 verification failed after writing.",
  "sfdisk_expand_failed": "Failed to expand Partition 3 to full disk capacity.",
  "partition3_not_found": f"Partition 3 device node did not appear after partitioning ({v}).",
  "mkfs_exfat_failed": "Failed to format Partition 3 as exFAT.",
  "mount_part3_failed": "Failed to mount Partition 3 to create PSBBN folders.",
  "invalid_hook_path": f"Blocked unsafe post-flash hook path: {v}.",
}
print(m.get(k, r))' "$raw")
    if [ "$OUT" = "json" ]; then
        python3 -c 'import json,sys; print(json.dumps({"schema_version":1,"status":"error","code":int(sys.argv[1]),"error_code":sys.argv[2],"message":sys.argv[3]}))' "$code" "$raw" "$human"
    else
        printf "[ERROR %s] %s\n" "$code" "$human" >&2
    fi
    exit "$code"
}

while [ $# -gt 0 ]; do
    case "$1" in
        --flash-clean|--flash) ACTION="flash-clean"; shift ;;
        --update-sys|--update) ACTION="update-sys"; shift ;;
        --fix-checksum) ACTION="fix-checksum"; shift ;;
        --img) IMG="${2:-}"; shift 2 ;;
        --dev) DEV="${2:-}"; shift 2 ;;
        --profile) PROFILE="${2:-}"; shift 2 ;;
        --verify) VERIFY_MODE="${2:-}"; shift 2 ;;
        --dry-run) DRY_RUN=1; shift ;;
        --confirm) CONFIRM=1; shift ;;
        --human) OUT="human"; shift ;;
        --json) OUT="json"; shift ;;
        --plain|-q|--quiet) OUT="plain"; shift ;;
        *) emit_err 2 "unknown_arg:$1" ;;
    esac
done

case "$VERIFY_MODE" in
    strict|fast) ;;
    *) emit_err 2 "invalid_verify_mode:$VERIFY_MODE" ;;
esac

validate_target_disk() {
    [ -n "$DEV" ] && [ -b "$DEV" ] || emit_err 3 "device_not_found:${DEV:-none}"
    DEV=$(readlink -f "$DEV")
    local info dtype dro
    info=$(lsblk -dn -o TYPE,RO "$DEV" 2>/dev/null | head -n1)
    dtype=$(echo "$info" | awk "{print \$1}")
    dro=$(echo "$info" | awk "{print \$2}")
    [ "$dtype" = "disk" ] || emit_err 3 "not_a_whole_disk:${DEV}:${dtype:-unknown}"
    [ "${dro:-0}" = "0" ] || emit_err 6 "device_read_only:${DEV}"
    local res
    if ! res=$("${SCRIPT_DIR}/osdetect.sh" --plain "$DEV" 2>&1); then
        emit_err 6 "${res#\[BLOCKED\] }"
    fi
}

[ -n "$ACTION" ] || emit_err 2 "missing_action"
[ "$DRY_RUN" -eq 1 ] || [ "$CONFIRM" -eq 1 ] || emit_err 2 "confirmation_required_use_--confirm"
validate_target_disk

if [ "$ACTION" = "fix-checksum" ]; then
    if [ "$DRY_RUN" -eq 1 ]; then
        [ "$OUT" = "json" ] && emit_json_ok "action=fix-checksum" "dry_run=__true__" "profile=$PROFILE" "device=$DEV" || echo "[DRY-RUN OK] Ready to fix checksum on $DEV ($PROFILE)"
        exit 0
    fi
    python3 "$IRIS" --fix-checksum --profile "$PROFILE" --"$OUT" "$DEV"
    exit $?
fi

[ -n "$IMG" ] && [ -f "$IMG" ] || emit_err 3 "image_not_found:$IMG"
IRIS_OUT=$(python3 "$IRIS" --detect --plain "$IMG") || emit_err 3 "iris_detect_failed"
DET_PROF=$(echo "$IRIS_OUT" | awk -F= '$1=="PROFILE"{print $2}')
ARCH_TYPE=$(echo "$IRIS_OUT" | awk -F= '$1=="ARCHITECTURE"{print $2}')
[ "$ARCH_TYPE" = "UNKNOWN_OR_NON_APA" ] && emit_err 3 "unknown_or_non_apa_image"
[ "$PROFILE" != "custom" ] && [ "$PROFILE" != "auto" ] && [ "$DET_PROF" != "$PROFILE" ] && emit_err 3 "profile_mismatch:expected_${PROFILE}_got_${DET_PROF}"

EXT_TMP_DIR=""
cleanup_ext_tmp() {
    if [ -n "${EXT_TMP_DIR:-}" ] && [ -d "$EXT_TMP_DIR" ]; then
        rm -rf "$EXT_TMP_DIR" 2>/dev/null || true
    fi
}
trap cleanup_ext_tmp EXIT

case "${IMG,,}" in
    *.zip|*.xz|*.tar.gz|*.tgz|*.7z)
        if [ "$DRY_RUN" -eq 0 ]; then
            [ "$OUT" = "human" ] && echo "[0.5/4] Extracting compressed image..." >&2 || echo "STEP:EXTRACT_IMG" >&2
            EXT_TMP_DIR=$(mktemp -d /tmp/gd_ext.XXXXXX)
            IMG=$(sudo ionice -c 3 nice -n 19 python3 - "$IMG" "$EXT_TMP_DIR" << 'PYEXT'
import lzma, os, subprocess, sys, tarfile, zipfile
from pathlib import Path

src_p, dst_dir = sys.argv[1], Path(sys.argv[2])
low = src_p.lower()

def stream_write(fobj, out_path):
    w_pos = since_sync = 0
    with open(out_path, "wb") as dst:
        while True:
            chunk = fobj.read(4194304)
            if not chunk:
                break
            dst.write(chunk)
            since_sync += len(chunk)
            if since_sync >= 16777216:
                dst.flush()
                os.fsync(dst.fileno())
                try: os.posix_fadvise(dst.fileno(), w_pos, since_sync, os.POSIX_FADV_DONTNEED)
                except Exception: pass
                w_pos += since_sync
                since_sync = 0
        dst.flush()
        os.fsync(dst.fileno())
        try: os.posix_fadvise(dst.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        except Exception: pass

def pick_one(names):
    files = [n for n in names if not n.endswith("/") and not n.startswith("__MACOSX/") and not os.path.basename(n).startswith("._")]
    if len(files) != 1 or not files[0].lower().endswith(".img"):
        sys.exit(1)
    return files[0]

if zipfile.is_zipfile(src_p):
    with zipfile.ZipFile(src_p) as zf:
        mem = pick_one(zf.namelist())
        out_f = dst_dir / os.path.basename(mem)
        with zf.open(mem) as f_in:
            stream_write(f_in, out_f)
elif low.endswith((".img.xz", ".xz")):
    out_f = dst_dir / Path(src_p).stem
    if not str(out_f).lower().endswith(".img"):
        out_f = dst_dir / "extracted.img"
    with open(src_p, "rb") as raw_in, lzma.open(raw_in, "rb") as f_in:
        stream_write(f_in, out_f)
elif low.endswith((".tar.gz", ".tgz")):
    with tarfile.open(src_p, "r:gz") as tf:
        mems = {m.name: m for m in tf.getmembers() if m.isfile()}
        mem = mems[pick_one(list(mems.keys()))]
        out_f = dst_dir / os.path.basename(mem.name)
        with tf.extractfile(mem) as f_in:
            stream_write(f_in, out_f)
elif low.endswith(".7z"):
    out_l = subprocess.check_output(["7z", "l", "-ba", src_p], text=True)
    mem = pick_one([l.split()[-1] for l in out_l.splitlines() if l.strip()])
    out_f = dst_dir / os.path.basename(mem)
    proc = subprocess.Popen(["7z", "e", "-so", src_p, mem], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    stream_write(proc.stdout, out_f)
    proc.stdout.close()
    if proc.wait() != 0:
        sys.exit(1)
else:
    sys.exit(1)
print(str(out_f))
PYEXT
            ) || emit_err 3 "iris_detect_failed"
            [ -f "$IMG" ] || emit_err 3 "image_not_found:$IMG"
        fi
        ;;
esac

IMG_BYTES=$(stat -c%s "$IMG")
DEV_BYTES=$(lsblk -b -dn -o SIZE "$DEV" 2>/dev/null | tr -d "[:space:]")
[ -z "$DEV_BYTES" ] && DEV_BYTES=$(sudo blockdev --getsize64 "$DEV" 2>/dev/null || echo 0)
[ "${DEV_BYTES:-0}" -le 0 ] && emit_err 3 "cannot_read_target_size:$DEV"
[ "$DEV_BYTES" -lt "$IMG_BYTES" ] && emit_err 3 "target_too_small:img_${IMG_BYTES}_dev_${DEV_BYTES}"
SEC_SZ=$(sudo blockdev --getss "$DEV" 2>/dev/null || echo 512)
[ "${SEC_SZ:-512}" -eq 512 ] || emit_err 3 "unsupported_sector_size:${SEC_SZ}"

PART3=$(lsblk -J -o PATH,PARTN "$DEV" 2>/dev/null | python3 -c "import json,sys; cs=json.load(sys.stdin).get('blockdevices',[{}])[0].get('children',[]); print(next((c['path'] for c in cs if str(c.get('partn'))=='3'),''))" 2>/dev/null || true)
if [ -z "$PART3" ]; then
    [[ "$DEV" =~ [0-9]$ ]] && PART3="${DEV}p3" || PART3="${DEV}3"
fi

if [ "$ACTION" = "update-sys" ]; then
    [ "$ARCH_TYPE" = "HYBRID_APA_EXFAT" ] || emit_err 3 "update_requires_hybrid_apa_exfat:${ARCH_TYPE:-unknown}"
    [ -b "$PART3" ] || emit_err 3 "part3_missing:$PART3"
    FS_T=$(sudo blkid -o value -s TYPE "$PART3" 2>/dev/null || true)
    [ "$FS_T" = "exfat" ] || emit_err 3 "part3_not_exfat:${FS_T:-unknown}"
    G_JSON=$(python3 "$DTR" geom --img "$IMG" --dev "$DEV" 2>/dev/null) || emit_err 3 "geom_mismatch"
    S_SEC=$(echo "$G_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["p3_start"])')
    P3_SZ=$(echo "$G_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["p3_size"])')
    P3_TP=$(echo "$G_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["p3_type"])')
    UPD_BYTES=$((S_SEC * 512))
    if [ "$DRY_RUN" -eq 1 ]; then
        [ "$OUT" = "json" ] && emit_json_ok "action=update-sys" "dry_run=__true__" "profile=$DET_PROF" "device=$DEV" "part3=$PART3" "verify_mode=$VERIFY_MODE" || echo "[DRY-RUN OK] Ready to update system on $DEV ($DET_PROF | verify=$VERIFY_MODE)"
        exit 0
    fi
fi

if [ "$DRY_RUN" -eq 1 ]; then
    [ "$OUT" = "json" ] && emit_json_ok "action=flash-clean" "dry_run=__true__" "profile=$DET_PROF" "architecture=$ARCH_TYPE" "device=$DEV" "verify_mode=$VERIFY_MODE" || echo "[DRY-RUN OK] Ready to flash $DEV ($DET_PROF | $ARCH_TYPE | verify=$VERIFY_MODE)"
    exit 0
fi

while IFS= read -r mline; do
    mp=$(echo "$mline" | awk "{print \$1}")
    mm=$(echo "$mline" | awk "{print \$2}")
    if [ -n "$mm" ]; then
        sudo umount "$mp" 2>/dev/null || emit_err 6 "umount_busy:${mp}:${mm}"
    fi
done < <(lsblk -ln -o PATH,MOUNTPOINT "$DEV" 2>/dev/null | tail -n +2)
sudo udevadm settle 2>/dev/null || true

if [ "$ACTION" = "update-sys" ]; then
    W_JSON=$(sudo ionice -c 3 nice -n 19 python3 -u "$DTR" write --img "$IMG" --dev "$DEV" --bytes "$UPD_BYTES" --no-progress) || emit_err 4 "dd_update_or_verify_failed"
    IMG_SHA=$(echo "$W_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["image_sha256"])')
    V_JSON=$(sudo ionice -c 3 nice -n 19 python3 -u "$DTR" verify --img "$IMG" --dev "$DEV" --bytes "$UPD_BYTES" --mode "$VERIFY_MODE" --img-sha "$IMG_SHA") || emit_err 4 "dd_update_or_verify_failed"
    DEV_SHA=$(echo "$V_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["disk_sha256"])')
    echo "${S_SEC},${P3_SZ},${P3_TP}" | sudo sfdisk --no-reread -N 3 "$DEV" >/dev/null || emit_err 5 "sfdisk_p3_failed"
    sudo partprobe "$DEV" 2>/dev/null || true; sudo udevadm settle 2>/dev/null || true
    APA_PROF="$PROFILE"
    [ "$APA_PROF" = "custom" -o "$APA_PROF" = "auto" ] && [ "$DET_PROF" = "nexus" -o "$DET_PROF" = "definitive" ] && APA_PROF="$DET_PROF"
    if [ "$APA_PROF" = "nexus" ] || [ "$APA_PROF" = "definitive" ]; then
        CSUM=$(python3 "$IRIS" --fix-checksum --profile "$APA_PROF" --plain "$DEV" | awk -F= '$1=="CHECKSUM"{print $2}')
    else
        CSUM=$(python3 "$IRIS" --detect --plain "$DEV" | awk -F= '$1=="STORED"{print $2}')
    fi
    if [ "$OUT" = "json" ]; then
        emit_json_ok "action=update-sys" "profile=$PROFILE" "device=$DEV" "checksum=$CSUM" "verify_mode=$VERIFY_MODE" "image_sha256=$IMG_SHA" "disk_sha256=$DEV_SHA"
    elif [ "$OUT" = "plain" ]; then
        printf "STATUS=ok\nACTION=update-sys\nPROFILE=%s\nDEVICE=%s\nCHECKSUM=%s\nVERIFY_MODE=%s\nIMAGE_SHA256=%s\n" "$PROFILE" "$DEV" "$CSUM" "$VERIFY_MODE" "$IMG_SHA"
    else
        echo "[OK] Updated $DEV ($PROFILE) | Checksum: $CSUM | Verify: $VERIFY_MODE"
    fi
    exit 0
fi

W_JSON=$(sudo ionice -c 3 nice -n 19 python3 -u "$DTR" write --img "$IMG" --dev "$DEV") || emit_err 4 "dd_write_failed"
IMG_SHA=$(echo "$W_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["image_sha256"])')

[ "$OUT" = "human" ] && echo "[1.5/4] Verifying written disk (${VERIFY_MODE})..." >&2 || echo "VERIFYING_HASH" >&2
V_JSON=$(sudo ionice -c 3 nice -n 19 python3 -u "$DTR" verify --img "$IMG" --dev "$DEV" --bytes "$IMG_BYTES" --mode "$VERIFY_MODE" --img-sha "$IMG_SHA") || emit_err 4 "verification_failed"
DEV_SHA=$(echo "$V_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["disk_sha256"])')

if [[ "$ARCH_TYPE" == PURE_APA_NATIVE* ]]; then
    APA_PROF="$PROFILE"
    [ "$APA_PROF" = "custom" -o "$APA_PROF" = "auto" ] && [ "$DET_PROF" = "nexus" -o "$DET_PROF" = "definitive" ] && APA_PROF="$DET_PROF"
    if [ "$APA_PROF" = "nexus" ] || [ "$APA_PROF" = "definitive" ]; then
        CSUM=$(python3 "$IRIS" --fix-checksum --profile "$APA_PROF" --plain "$DEV" | awk -F= '$1=="CHECKSUM"{print $2}')
    else
        CSUM=$(python3 "$IRIS" --detect --plain "$DEV" | awk -F= '$1=="STORED"{print $2}')
    fi
    if [ "$OUT" = "json" ]; then
        emit_json_ok "action=flash-clean" "profile=$PROFILE" "layout=pure_apa" "device=$DEV" "checksum=$CSUM" "verify_mode=$VERIFY_MODE" "image_sha256=$IMG_SHA" "disk_sha256=$DEV_SHA"
    elif [ "$OUT" = "plain" ]; then
        printf "STATUS=ok\nPROFILE=%s\nLAYOUT=pure_apa\nDEVICE=%s\nCHECKSUM=%s\nVERIFY_MODE=%s\nIMAGE_SHA256=%s\n" "$PROFILE" "$DEV" "$CSUM" "$VERIFY_MODE" "$IMG_SHA"
    else
        echo "[OK] Flashed $DEV ($PROFILE | Pure APA Native) | Checksum: $CSUM | Image SHA256: $IMG_SHA"
    fi
    exit 0
fi

[ "$OUT" = "human" ] && echo "[2/4] Expanding partition 3 and formatting exFAT (32K)..." >&2 || echo "STEP:EXPAND_FORMAT" >&2
P3_START=$(sudo sfdisk -J "$DEV" 2>/dev/null | python3 -c 'import json,sys; ps=json.load(sys.stdin)["partitiontable"]["partitions"]; print(next(int(x["start"]) for x in ps if x["node"].endswith("3")))' 2>/dev/null || echo 0)
MAX_MBR_SEC=4294967295
if [ "$P3_START" -gt 0 ] && [ "$((DEV_BYTES / 512))" -gt "$MAX_MBR_SEC" ]; then
    echo ",$((MAX_MBR_SEC - P3_START))" | sudo sfdisk --no-reread -N 3 "$DEV" >/dev/null || emit_err 5 "sfdisk_expand_failed"
else
    echo ", +" | sudo sfdisk --no-reread -N 3 "$DEV" >/dev/null || emit_err 5 "sfdisk_expand_failed"
fi
sudo partprobe "$DEV" 2>/dev/null || true; sudo udevadm settle 2>/dev/null || true; sleep 1
[ -b "$PART3" ] || emit_err 5 "partition3_not_found:$PART3"

EFF_PROF="$PROFILE"
[ "$EFF_PROF" = "auto" -o "$EFF_PROF" = "custom" ] && [ "$DET_PROF" = "nexus" -o "$DET_PROF" = "definitive" ] && EFF_PROF="$DET_PROF"
PROF_FILE="${PROFILES_DIR}/${EFF_PROF}.json"
INHERIT_META=$(python3 -c 'import os,subprocess,sys
part,has_json=sys.argv[1],sys.argv[2]=="1"
if has_json or not os.path.exists(part): sys.exit(0)
lbl=subprocess.run(["blkid","-o","value","-s","LABEL",part],capture_output=True,text=True).stdout.strip()
mnt=subprocess.check_output(["mktemp","-d","/tmp/gd_inh.XXXXXX"],text=True).strip()
dirs=[]
try:
    if subprocess.run(["mount","-o","ro",part,mnt],stderr=subprocess.DEVNULL).returncode==0:
        for r,ds,_ in os.walk(mnt):
            ds[:]=[d for d in ds if not d.startswith(".") and d!="System Volume Information"]
            rel=os.path.relpath(r,mnt)
            if rel!=".": dirs.append(rel)
        subprocess.run(["umount",mnt],stderr=subprocess.DEVNULL)
finally:
    os.rmdir(mnt)
print(f"{lbl}|{\" \".join(sorted(dirs))}")' "$PART3" "$([ -f "$PROF_FILE" ] && echo 1 || echo 0)" 2>/dev/null || true)
INH_LBL=$(echo "$INHERIT_META" | cut -d"|" -f1)
INH_DIRS=$(echo "$INHERIT_META" | cut -d"|" -f2)
FS_LABEL="${INH_LBL:-$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); dp=d.get("data_partition") or d.get("exfat") or {}; print(dp.get("label","nexus"))' "$PROF_FILE" 2>/dev/null || echo "nexus")}"
FOLDERS="${INH_DIRS:-$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); dp=d.get("data_partition") or d.get("exfat") or {}; print(" ".join(dp.get("folders") or ["DVD","CD","POPS","VCD","ART","APPS","CFG","CHT","THM","VMC"]))' "$PROF_FILE" 2>/dev/null || echo "DVD CD POPS VCD ART APPS CFG CHT THM VMC")}"

sudo umount "$PART3" 2>/dev/null || true
sudo ionice -c 3 nice -n 19 mkfs.exfat -c 32K -L "$FS_LABEL" "$PART3" >/dev/null || emit_err 5 "mkfs_exfat_failed"

[ "$OUT" = "human" ] && echo "[3/4] Creating PSBBN folders and verifying APA checksum..." >&2 || echo "STEP:FOLDERS_APA" >&2
MNT_TMP=$(mktemp -d /tmp/gd_mnt.XXXXXX)
cleanup_mnt() {
    if [ -n "${MNT_TMP:-}" ] && [ -d "$MNT_TMP" ]; then
        sync -f "$MNT_TMP" 2>/dev/null || true
        sudo umount "$MNT_TMP" 2>/dev/null || true
        rmdir "$MNT_TMP" 2>/dev/null || true
    fi
}
trap cleanup_mnt EXIT
sudo mount "$PART3" "$MNT_TMP" || emit_err 5 "mount_part3_failed"
for d in $FOLDERS; do sudo mkdir -p "${MNT_TMP}/${d}"; done
HOOK=$(python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); dp=d.get("data_partition") or d.get("exfat") or {}; print(dp.get("post_hook",""))' "$PROF_FILE" 2>/dev/null || true)
if [ -n "$HOOK" ]; then
    REAL_PROF=$(realpath "$PROFILES_DIR")
    REAL_HOOK=$(realpath -m "${PROFILES_DIR}/${HOOK}")
    case "$REAL_HOOK" in
        "${REAL_PROF}/"*) [ -f "$REAL_HOOK" ] && sudo python3 "$REAL_HOOK" "$MNT_TMP" ;;
        *) emit_err 3 "invalid_hook_path:$HOOK" ;;
    esac
fi
cleanup_mnt
trap - EXIT

APA_PROF="$PROFILE"
[ "$APA_PROF" = "custom" -o "$APA_PROF" = "auto" ] && [ "$DET_PROF" = "nexus" -o "$DET_PROF" = "definitive" ] && APA_PROF="$DET_PROF"
if [ "$APA_PROF" = "nexus" ] || [ "$APA_PROF" = "definitive" ]; then
    CSUM=$(python3 "$IRIS" --fix-checksum --profile "$APA_PROF" --plain "$DEV" | awk -F= '$1=="CHECKSUM"{print $2}')
else
    CSUM=$(python3 "$IRIS" --detect --plain "$DEV" | awk -F= '$1=="STORED"{print $2}')
fi

if [ "$OUT" = "json" ]; then
    emit_json_ok "action=flash-clean" "profile=$PROFILE" "device=$DEV" "part3=$PART3" "checksum=$CSUM" "verify_mode=$VERIFY_MODE" "image_sha256=$IMG_SHA" "disk_sha256=$DEV_SHA"
elif [ "$OUT" = "plain" ]; then
    printf "STATUS=ok\nPROFILE=%s\nDEVICE=%s\nPART3=%s\nCHECKSUM=%s\nVERIFY_MODE=%s\nIMAGE_SHA256=%s\n" "$PROFILE" "$DEV" "$PART3" "$CSUM" "$VERIFY_MODE" "$IMG_SHA"
else
    echo "[OK] Flashed $DEV ($PROFILE) | Checksum: $CSUM | Image SHA256: $IMG_SHA"
fi
