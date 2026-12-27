# shellcheck shell=bash
# Menu option 3: pause study.
#
# Question it answers: do the 1-second SSD pauses depend on HOW the data is written, or on the drive's state?
# It writes the raw image with plain dd in several patterns, in a fixed order, with rests in between, and records
# iostat, temperature and SMART attributes. Nothing here changes Nexus Sonda; it only measures the medium.
#
#   A  bs=8M  oflag=direct          large direct writes, no flush after each block
#   B  bs=8M  oflag=direct,dsync   one flush per 8 MiB (the pattern Nexus Sonda uses on Linux)
#   C  bs=64k oflag=direct,dsync   small write-through blocks (the pattern Nexus Sonda uses on Windows; slow)
#
# Default order B A B with 10 minutes of rest: the same pattern twice, with the other one in between, so a
# difference caused by the ORDER of the runs can be told apart from a difference caused by the pattern.
# WARNING: the medium ends up holding a raw copy of the image, not a valid Nexus Sonda flash.
# Flash it normally (option 1) afterwards.

pause_variant_args() {
  case "$1" in
    A) echo "bs=8M oflag=direct" ;;
    B) echo "bs=8M oflag=direct,dsync" ;;
    C) echo "bs=64k oflag=direct,dsync" ;;
  esac
}

smart_ok() { grep -qE 'ID#|SMART/Health Information' <<<"$1"; }   # SATA table or NVMe health log
smart_attrs() {    # SMART attributes only (no serial number); nothing if smartctl or the bridge cannot do it
  command -v smartctl >/dev/null 2>&1 || return 1
  local out t
  out="$($SUDO smartctl -A "/dev/$DEV" 2>/dev/null)"
  if ! smart_ok "$out"; then
    # USB bridges: plain SAT first, then the NVMe bridges (Realtek, JMicron, ASMedia)
    for t in sat sntrealtek sntjmicron sntasmedia; do
      out="$($SUDO smartctl -A -d "$t" "/dev/$DEV" 2>/dev/null)"
      smart_ok "$out" && break
    done
  fi
  smart_ok "$out" || return 1
  printf '%s\n' "$out"
}
smart_temp() {     # temperature in Celsius, or empty (SATA attribute table or NVMe "Temperature:" line)
  smart_attrs | awk '/^Temperature:/ {print $2; found=1; exit} /Temperature_Celsius|Airflow_Temperature_Cel|Temperature_Internal/ {t=$10} END{if(!found && t!="") print t}'
}

pause_rest() {     # pause_rest SECONDS
  local s="$1" i
  [[ "$s" -gt 0 ]] || return 0
  for ((i = s; i > 0; i--)); do
    (( i % 30 == 0 || i == s )) && printf '\r  resting... %4d s left   ' "$i"
    sleep 1
  done
  printf '\r%40s\r' ""
}

run_pause_study() {
  local seq rest SID k v args t0 ddf iof temp temp_end isize dsize pi
  if ! command -v iostat >/dev/null 2>&1; then
    echo "iostat is required for this study (sudo apt install sysstat)."; return 1
  fi
  choose_target || return 1
  [[ "$IMG" == *.img ]] || { echo "This study needs the raw image (.img), not a compressed one."; return 1; }
  isize="$(stat -c %s "$IMG")"; dsize="$($SUDO blockdev --getsize64 "/dev/$DEV" 2>/dev/null || echo 0)"
  [[ "$dsize" -ge "$isize" ]] || { echo "The image ($isize bytes) does not fit on /dev/$DEV ($dsize bytes)."; return 1; }

  read -rp "Order of the runs, letters A, B and C [B A B]: " seq
  seq="$(tr -d ' ' <<<"${seq:-B A B}" | tr '[:lower:]' '[:upper:]')"
  [[ "$seq" =~ ^[ABC]{1,8}$ ]] || { echo "Use between 1 and 8 letters A, B or C."; return 1; }
  read -rp "Rest between runs in seconds [600]: " rest
  rest="${rest:-600}"
  [[ "$rest" =~ ^[0-9]{1,4}$ ]] || { echo "Not a valid number."; return 1; }

  SID="$(next_id "PAU-$CFG")"
  echo
  echo "Study $SID: runs ${seq} on /dev/$DEV with $IMG, ${rest} s of rest between runs."
  [[ "$seq" == *C* ]] && echo "Variant C writes 64 KiB at a time with a flush each: it can take many minutes."
  confirm_wipe "This will overwrite the START of /dev/$DEV with the raw image ${#seq} time(s). Test media only. The medium will NOT be a valid flash afterwards." || return 1
  sudo_check || return 1
  umount_all

  info_file "$SID"
  { echo "study: pause study $seq rest=${rest}s"; } >> "$RES/info_$SID.txt"
  smart_attrs > "$RES/smart_${SID}_before.txt" 2>/dev/null || echo "(smartctl not available for this medium: temperature will be empty)"
  echo "run,variant,start,temp_c,temp_end_c" > "$RES/pauses_${SID}.csv"
  live_open

  for ((k = 1; k <= ${#seq}; k++)); do
    v="${seq:k-1:1}"
    args="$(pause_variant_args "$v")"
    ddf="$RES/pauses_${SID}_r${k}${v}_dd.txt"
    iof="$RES/pauses_${SID}_r${k}${v}_iostat.txt"
    is_block_dev "$DEV" || { echo "/dev/$DEV disappeared. Study stopped."; break; }
    umount_all
    $SUDO blockdev --flushbufs "/dev/$DEV" 2>/dev/null
    temp="$(smart_temp 2>/dev/null)"
    echo; echo "== run $k of ${#seq}: variant $v ($args)  temp=${temp:-n/a} C"
    LC_ALL=C S_TIME_FORMAT=ISO iostat -x -t -y 1 "$DEV" > "$iof" 2>&1 &
    pi=$!
    sleep 2
    t0="$(date +%T)"
    # $args is meant to split into words
    # shellcheck disable=SC2086
    $SUDO env LC_ALL=C dd if="$IMG" of="/dev/$DEV" $args 2> "$ddf"
    local rc=$?
    sync; $SUDO blockdev --flushbufs "/dev/$DEV" 2>/dev/null
    sleep 2
    kill "$pi" 2>/dev/null
    temp_end="$(smart_temp 2>/dev/null)"
    echo "$k,$v,$t0,${temp},${temp_end}" >> "$RES/pauses_${SID}.csv"
    echo "   temp at the end: ${temp_end:-n/a} C"
    tail -1 "$ddf" | sed 's/^/   dd: /'
    if [[ $rc -ne 0 ]]; then echo "dd failed (exit $rc). Study stopped; see $ddf."; break; fi
    if [[ $k -lt ${#seq} ]]; then pause_rest "$rest"; fi
  done
  live_close
  smart_attrs > "$RES/smart_${SID}_after.txt" 2>/dev/null

  echo
  python3 "$SUMMARIZE" --pauses "$SID" | tee "$RES/pauses_${SID}_table.txt"
  python3 "$SUMMARIZE" --zip "$SID"
  echo
  echo "Done. The medium holds a raw image copy: flash it normally with option 1 before using it."
  echo "Compare the SMART files (smart_${SID}_before / _after) and keep UDMA_CRC_Error_Count in mind."
}
