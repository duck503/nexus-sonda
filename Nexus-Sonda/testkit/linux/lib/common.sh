# shellcheck shell=bash
# Shared helpers of the Nexus Sonda Linux test kit. Sourced by probar_linux.sh; not meant to be run alone.
#
# Safety rules that every menu option relies on:
#   * only disks that are USB or SD (mmcblk) and are NOT backing the running system are offered;
#   * the tester must type the disk name to confirm anything that writes;
#   * a mounted partition of the chosen disk is unmounted first, never anything else.

RES="${RES:-results}"
SUDO=""
[[ ${EUID:-$(id -u)} -ne 0 ]] && SUDO="sudo"

CFG=""; DEV=""; IMG=""; P3=""
declare -A MON_STATE=()      # id -> "pid_memory pid_iostat dmesg_pidfile"
LIVE_PIDF=""

sonda() { python3 -u bin/nexus-sonda.py "$@"; }

# ------------------------------------------------------------------ report helpers
# rep/ok/bad/warn/note write to the screen and to the report file named in $REP.
rep()  { printf '%s\n' "$*" | tee -a "$REP"; }
ok()   { rep "  [OK]     $1"; }
bad()  { rep "  [FAIL]   $1"; }
warn() { rep "  [WARN]   $1"; }
note() { rep "  [NOTE]   $1"; }
chk()  { local d="$1"; shift; if "$@"; then ok "$d"; else bad "$d"; fi; }
eq()   { [[ "$1" == "$2" ]]; }

# verdict_of REPORT -> prints "OK", "OK with warnings" or "FAIL" counted from the report lines
verdict_of() {
  local f w
  f="$(grep -c '^ *\[FAIL\]' "$1")"; w="$(grep -c '^ *\[WARN\]' "$1")"
  if [[ "$f" -gt 0 ]]; then echo "FAIL"; elif [[ "$w" -gt 0 ]]; then echo "OK with warnings"; else echo "OK"; fi
}

# ------------------------------------------------------------------ disks and safety
is_block_dev() { [[ -b "/dev/$1" ]]; }

# system_disks: whole disks that back /, /boot, /boot/efi or /home (also through LVM, LUKS or RAID).
system_disks() {
  local m src
  for m in / /boot /boot/efi /home; do
    src="$(findmnt -n -o SOURCE "$m" 2>/dev/null | head -1)"
    src="${src%%[*}"                       # btrfs subvolumes show up as /dev/x[/@]
    [[ -b "$src" ]] || continue
    lsblk -nso NAME,TYPE "$src" 2>/dev/null | awk '$2=="disk"{print $1}' | sed 's/^[^a-zA-Z0-9]*//'
  done | sort -u
}

# list_candidates: names of USB or SD disks that are not system disks
list_candidates() {
  local line sys n tran
  sys=" $(system_disks | tr '\n' ' ') "
  while IFS= read -r line; do
    [[ "$line" =~ NAME=\"([^\"]*)\"\ TRAN=\"([^\"]*)\"\ TYPE=\"([^\"]*)\" ]] || continue
    n="${BASH_REMATCH[1]}"; tran="${BASH_REMATCH[2]}"
    [[ "${BASH_REMATCH[3]}" == "disk" ]] || continue
    [[ "$sys" == *" $n "* ]] && continue
    if [[ "$tran" == "usb" || "$n" == mmcblk* ]]; then echo "$n"; fi
  done < <(lsblk -dn -P -o NAME,TRAN,TYPE 2>/dev/null)
}

part3_of() { case "$1" in *[0-9]) echo "/dev/${1}p3" ;; *) echo "/dev/${1}3" ;; esac; }

sudo_check() { [[ -n "$SUDO" ]] && { sudo -v || return 1; }; return 0; }

# choose_config: sets CFG (HDD, SSD, microSD or a custom code). The adapter is recorded by itself in info_<ID>.txt.
choose_config() {
  local n
  echo "What kind of medium is this?"
  echo "  1) HDD   (mechanical disk)"
  echo "  2) SSD"
  echo "  3) microSD / SD card"
  echo "  4) other"
  read -rp "Number [1-4]: " n
  case "$n" in
    1) CFG=HDD ;; 2) CFG=SSD ;; 3) CFG=microSD ;;
    4) read -rp "Code (letters, digits and dash): " CFG ;;
    *) echo "Not a valid option."; return 1 ;;
  esac
  [[ "$CFG" =~ ^[A-Za-z0-9-]+$ ]] || { echo "Not a valid code."; return 1; }
}

# choose_disk: sets DEV and P3 from the list of USB/SD disks that are not system disks
choose_disk() {
  local c=() d i n
  mapfile -t c < <(list_candidates)
  if [[ ${#c[@]} -eq 0 ]]; then
    echo "No USB or SD disk found (internal and system disks are never offered)."
    echo "Plug the TEST medium in and try again."
    return 1
  fi
  echo; echo "USB/SD disks (the system disk is never listed):"
  i=1
  for d in "${c[@]}"; do
    printf '  %d) %-9s %s\n' "$i" "$d" "$(lsblk -dno SIZE,MODEL,TRAN "/dev/$d" 2>/dev/null)"
    i=$((i + 1))
  done
  read -rp "Number of the TEST disk: " n
  [[ "$n" =~ ^[0-9]+$ && "$n" -ge 1 && "$n" -le ${#c[@]} ]] || { echo "Not a valid option."; return 1; }
  DEV="${c[$((n - 1))]}"
  is_block_dev "$DEV" || { echo "/dev/$DEV does not exist."; return 1; }
  P3="$(part3_of "$DEV")"
}

# choose_image: sets IMG (default test.img)
choose_image() {
  read -rp "Image [test.img]: " IMG
  IMG="${IMG:-test.img}"
  [[ -f "$IMG" ]] || { echo "Cannot find the image $IMG."; return 1; }
}

# choose_target [noimage]: configuration + disk (+ image)
choose_target() {
  choose_config || return 1
  choose_disk || return 1
  [[ "${1:-}" == "noimage" ]] || choose_image || return 1
  echo; lsblk -o NAME,MODEL,SIZE,TRAN,MOUNTPOINTS "/dev/$DEV"; echo
}

# confirm_wipe "what will happen": the tester must type the disk name
confirm_wipe() {
  local c
  echo "$1"
  read -rp "Type the disk name ($DEV) to confirm: " c
  [[ "$c" == "$DEV" ]] || { echo "It does not match. Nothing was touched."; return 1; }
}

umount_all() {   # unmount whatever is mounted from the chosen disk (the desktop usually automounts it)
  local m
  for m in $(lsblk -nlo MOUNTPOINT "/dev/$DEV" 2>/dev/null | grep -v '^$'); do $SUDO umount "$m" 2>/dev/null; done
  sleep 1
}

# next_id PREFIX -> PREFIX_L_NN, the first number not used in results/
next_id() {
  local p="$1" n=1 i
  while :; do
    i="$(printf '%s_L_%02d' "$p" "$n")"
    compgen -G "$RES/*_${i}.*" >/dev/null || { echo "$i"; return; }
    n=$((n + 1))
  done
}

# adapter_info: what the bridge between the computer and the medium looks like. Read-only, from sysfs and
# lsusb WITHOUT -v (so no serial number is printed). Prints nothing it cannot find.
adapter_info() {
  local sysd d drv="" vid="" pid="" q="/sys/block/$DEV/queue"
  sysd="$(readlink -f "/sys/block/$DEV/device" 2>/dev/null)" || return 0
  d="$sysd"
  while [[ -n "$d" && "$d" != "/" && "$d" != "/sys" ]]; do
    if [[ -z "$drv" && -L "$d/driver" ]]; then
      case "$(basename "$(readlink -f "$d/driver")")" in uas) drv=uas ;; usb-storage) drv=usb-storage ;; esac
    fi
    if [[ -z "$vid" && -r "$d/idVendor" && -r "$d/idProduct" ]]; then vid="$(<"$d/idVendor")"; pid="$(<"$d/idProduct")"; fi
    d="$(dirname "$d")"
  done
  [[ -n "$vid" ]] && echo "usb_id: $vid:$pid"
  if [[ -n "$vid" ]] && command -v lsusb >/dev/null 2>&1; then
    echo "lsusb: $(lsusb -d "$vid:$pid" 2>/dev/null | head -1 | sed 's/^Bus [0-9]* Device [0-9]*: //')"
  fi
  [[ -n "$drv" ]] && echo "usb_driver: $drv"
  [[ -r "$q/max_sectors_kb" ]] && echo "max_sectors_kb: $(<"$q/max_sectors_kb")"
  [[ -r "$q/max_hw_sectors_kb" ]] && echo "max_hw_sectors_kb: $(<"$q/max_hw_sectors_kb")"
  [[ -r "$q/discard_granularity" ]] && echo "discard_granularity: $(<"$q/discard_granularity")"
  [[ -r "$q/discard_max_bytes" ]] && echo "discard_max_bytes: $(<"$q/discard_max_bytes")"
  local sp; sp="$(lsblk -dno TRAN "/dev/$DEV" 2>/dev/null)"; [[ -n "$sp" ]] && echo "transport: $sp"
  return 0
}

info_file() {   # info_file ID  (no serial numbers)
  { echo "date: $(date -Is)"; echo "kernel: $(uname -r)"; echo "tool: $(cat VERSION 2>/dev/null || echo unknown)"
    echo "image: $IMG"
    echo "model: $(lsblk -dno MODEL "/dev/$DEV" 2>/dev/null | sed 's/[[:space:]]*$//')"
    adapter_info
    lsblk -o NAME,MODEL,SIZE,TRAN,ROTA,RM,FSTYPE,MOUNTPOINTS "/dev/$DEV"; } > "$RES/info_$1.txt" 2>&1
}

run_diag() {    # run_diag ID : --diag is read-only
  echo "Running --diag (read-only)..."
  sonda --diag "/dev/$DEV" --out "$RES/diag_$1.json" > /dev/null 2>&1 || echo "WARNING: --diag failed (not serious, the test goes on)."
}

# ------------------------------------------------------------------ monitors
# mon_start ID: memory sampler, dmesg -W and iostat in the background, written to results/*_ID.*
mon_start() {
  local id="$1" pm pi="" pidf
  pidf="$RES/.dmesg_${id}.pid"
  ( echo "time,Dirty_kB,Writeback_kB,MemAvailable_kB"
    while :; do
      awk -v h="$(date +%T)" '/^Dirty:/{d=$2} /^Writeback:/{w=$2} /^MemAvailable:/{m=$2} END{print h","d","w","m}' /proc/meminfo
      sleep 1
    done ) > "$RES/memory_${id}.csv" &
  pm=$!
  $SUDO sh -c 'echo $$ > "$1"; exec dmesg -TW' sh "$pidf" > "$RES/dmesg_${id}.txt" 2>&1 &
  if command -v iostat >/dev/null 2>&1; then
    LC_ALL=C S_TIME_FORMAT=ISO iostat -x -t -y 1 "$DEV" > "$RES/iostat_${id}.txt" 2>&1 &
    pi=$!
  fi
  MON_STATE[$id]="$pm ${pi:-0} $pidf"
  sleep 2
  if grep -qiE "invalid option|unrecognized option" "$RES/dmesg_${id}.txt" 2>/dev/null; then
    echo "WARNING: your dmesg does not support -W; the dmesg file will not be useful."
  fi
}

mon_stop() {    # mon_stop ID
  local id="$1" pm pi pidf
  [[ -n "${MON_STATE[$id]:-}" ]] || return 0
  read -r pm pi pidf <<< "${MON_STATE[$id]}"
  sleep 1
  [[ "$pm" -gt 0 ]] && kill "$pm" 2>/dev/null
  [[ "$pi" -gt 0 ]] && kill "$pi" 2>/dev/null
  if [[ -s "$pidf" ]]; then $SUDO kill "$(cat "$pidf")" 2>/dev/null; fi
  rm -f "$pidf"
  unset "MON_STATE[$id]"
}

mon_stop_all() { local id; for id in "${!MON_STATE[@]}"; do mon_stop "$id"; done; }

# live_open: optional second console that only DISPLAYS iostat and Dirty pages (records nothing).
# Best effort: it needs a graphical session and one of the usual terminal emulators.
live_open() {
  [[ "${LIVE:-0}" -eq 1 ]] || return 0
  LIVE_PIDF="$RES/.live.pid"
  local cmd t term
  if [[ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]]; then echo "NOTE: no graphical session; --live skipped."; return 0; fi
  if command -v iostat >/dev/null 2>&1; then
    cmd="echo \$\$ > '$LIVE_PIDF'; exec iostat -x -t -y 1 '/dev/$DEV'"
  else
    cmd="echo \$\$ > '$LIVE_PIDF'; exec watch -n1 \"grep -E 'Dirty|Writeback:' /proc/meminfo\""
  fi
  for t in x-terminal-emulator gnome-terminal konsole xfce4-terminal xterm; do
    command -v "$t" >/dev/null 2>&1 || continue
    term="$t"; break
  done
  [[ -n "${term:-}" ]] || { echo "NOTE: no terminal emulator found; --live skipped."; return 0; }
  case "$term" in
    gnome-terminal) gnome-terminal -- bash -c "$cmd" >/dev/null 2>&1 & ;;
    *)              "$term" -e bash -c "$cmd" >/dev/null 2>&1 & ;;
  esac
  echo "Live view opened in a second console ($term). Closing it does not affect the test."
}
live_close() {
  [[ -n "$LIVE_PIDF" && -s "$LIVE_PIDF" ]] && kill "$(cat "$LIVE_PIDF")" 2>/dev/null
  [[ -n "$LIVE_PIDF" ]] && rm -f "$LIVE_PIDF"
  return 0
}

# ------------------------------------------------------------------ flashing and audit
# flash_run ID tool-args... -> FRC (exit code of the tool). Every log line gets a timestamp.
flash_run() {
  local id="$1"; shift
  local out="$RES/flash_${id}.txt"
  [[ -e "$out" ]] && { echo "$out already exists"; FRC=99; return; }
  info_file "$id"; mon_start "$id"
  local t0 t1; t0="$(date +%s.%N)"
  sonda "$@" 2>&1 | stdbuf -oL tr '\r' '\n' | while IFS= read -r l; do printf '%s  %s\n' "$(date +%T.%3N)" "$l"; done | tee "$out"
  FRC="${PIPESTATUS[0]}"
  t1="$(date +%s.%N)"
  awk -v a="$t0" -v b="$t1" -v rc="$FRC" 'BEGIN{printf "END exit=%s total=%.1fs\n", rc, b-a}' | tee -a "$out"
  mon_stop "$id"
}

fsck_with_diagnosis() {   # fsck.exfat -n; if it fails: direct vs cached read of the affected sectors and a second pass after flushing the cache
  local out rc off blk
  out="$($SUDO fsck.exfat -n "$P3" 2>&1)"; rc=$?
  echo "$out"; echo "[exit=$rc]"
  if [[ $rc -ne 0 ]]; then
    off="$(grep -o 'at 0x[0-9a-fA-F]*' <<<"$out" | head -1 | cut -d' ' -f2)"
    if [[ -n "$off" ]]; then
      blk=$(( off / 512 ))
      echo; echo "== CACHED read (kernel cache): 3 sectors from sector $blk of $P3 (offset $off)"
      $SUDO dd if="$P3" bs=512 skip=$blk count=3 status=none 2>&1 | od -Ax -tx1z
      echo; echo "== DIRECT read of the disk (no cache): same sectors"
      $SUDO dd if="$P3" bs=512 skip=$blk count=3 iflag=direct status=none 2>&1 | od -Ax -tx1z
    fi
    echo; echo "== second pass of fsck.exfat -n after blockdev --flushbufs"
    $SUDO blockdev --flushbufs "$P3" 2>&1; $SUDO blockdev --flushbufs "/dev/$DEV" 2>&1
    $SUDO fsck.exfat -n "$P3" 2>&1; echo "[exit2=$?]"
  fi
}

# audit_run ID: independent read-only check (T2) + summary. Writes results/audit_ID.txt
audit_run() {
  local id="$1" o="$RES/audit_$1.txt"
  umount_all
  { echo "== test: $id"; echo "== date: $(date -Is)"
    echo "== mount of $P3: $(findmnt -n -S "$P3" -o TARGET 2>/dev/null || echo 'not mounted')"; echo
    echo "== sfdisk -d /dev/$DEV";   $SUDO sfdisk -d "/dev/$DEV";  echo "[exit=$?]"; echo
    echo "== fsck.exfat -n $P3";     fsck_with_diagnosis; echo
    echo "== nexus-sonda --detect /dev/$DEV"; sonda --detect "/dev/$DEV"; echo "[exit=$?]"
  } > "$o" 2>&1
  python3 "$SUMMARIZE" "$id" > /dev/null 2>&1
  # shellcheck disable=SC2034  # read by the callers
  AUDIT_VERDICT="$(grep -m1 '^VERDICT' "$RES/summary_${id}.txt" 2>/dev/null | sed 's/^VERDICT: *//')"
}
