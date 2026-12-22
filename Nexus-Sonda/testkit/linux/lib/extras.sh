# shellcheck shell=bash
# Menu option 2: the extra tests that remain on Linux, with the same method and the same files:
#   T3 --update-sys with user data        T4 --fix-checksum is idempotent
#   T5 compressed images and not enough space
#   T6a busy device   T6b Ctrl+C at ~30 %   T6c medium removed
#   T7 three flashes in a row             T8 boot on a PS2 (written down by hand)
# It REWRITES the chosen medium several times. Test media only.
# Results in ./results: extra_ID.txt (report of each test) and extras.csv (one row per test).
# The flashes it makes leave the usual method files (flash_, memory_, iostat_, dmesg_, audit_, summary_).

OMIT=0; HOLD=""; PGID=""; BGPID=""; WATCH=""; SID=""
CLEAN_MNT=()

begin() {      # begin CODE
  T="$1"; ID="$(next_id "$T-$CFG")"; REP="$RES/extra_${ID}.txt"; : > "$REP"
  echo
  rep "=== $ID   ($T)   start $(date -Is)   session ${SID:-none}"
}
end_test() {
  local f w v
  f="$(grep -c '^ *\[FAIL\]' "$REP")"; w="$(grep -c '^ *\[WARN\]' "$REP")"
  v="$(verdict_of "$REP")"
  [[ "${OMIT:-0}" -eq 1 ]] && v="SKIPPED"; OMIT=0
  rep "  end: $(date -Is)"
  rep "VERDICT $ID: $v  (failures=$f, warnings=$w)"
  [[ -e "$RES/extras.csv" ]] || echo "id,test,verdict,failures,warnings,date" > "$RES/extras.csv"
  echo "$ID,$T,$v,$f,$w,$(date -Is)" >> "$RES/extras.csv"
}

hsec0() { $SUDO dd if="/dev/$DEV" bs=512 count=1 iflag=direct status=none 2>/dev/null | sha256sum | cut -c1-16; }
hhead() { $SUDO dd if="/dev/$DEV" bs=1M count=8 iflag=direct status=none 2>/dev/null | sha256sum | cut -c1-16; }
hp3()   { $SUDO dd if="$P3" bs=1M count=16 iflag=direct status=none 2>/dev/null | sha256sum | cut -c1-16; }
p3line() { $SUDO sfdisk -d "/dev/$DEV" 2>/dev/null | grep "^$P3 "; }
stored() { sonda --detect "/dev/$DEV" 2>/dev/null | grep -o 'Stored: 0x[0-9a-fA-F]*' | head -1 | cut -d' ' -f2 | tr 'A-F' 'a-f'; }
wait_p3() { local i; for i in $(seq 1 15); do [[ -b "$P3" ]] && return 0; sleep 1; done; return 1; }

mnt_p3() {       # mount partition 3 on a temporary directory -> MNT
  MNT="$(mktemp -d /tmp/nsmnt.XXXXXX)"; CLEAN_MNT+=("$MNT")
  wait_p3 || return 1
  $SUDO mount "$P3" "$MNT"
}
umnt_p3() { sync; $SUDO umount "$MNT" 2>/dev/null; }

session_start() {   # continuous monitors for the whole session (they also cover the phases without a flash)
  SID="$(next_id "SES-$CFG")"
  info_file "$SID"
  run_diag "$SID"
  mon_start "$SID"
  echo "Session monitors running ($SID): memory, dmesg and iostat from start to end."
}
session_stop() { [[ -n "$SID" ]] && mon_stop "$SID"; }

audit_extra() {   # audit_extra ID : the T2 audit of the method, plus a line in the report
  audit_run "$1"
  rep "  method summary: $RES/summary_$1.txt (${AUDIT_VERDICT:-no summary})"
  if [[ "$AUDIT_VERDICT" == "FAIL" ]]; then
    bad "the method summary of $1 says FAIL (see $RES/summary_$1.txt and $RES/audit_$1.txt)"
  fi
}

ensure_profile() {     # the medium must hold a valid Nexus Sonda profile; if not, flash it first
  [[ -n "$(stored)" ]] && return 0
  rep "  The medium has no valid Nexus Sonda profile: flashing it first."
  local pid; pid="$(next_id "PRE-$CFG")"
  flash_run "$pid" --flash-clean --img "$IMG" --dev "/dev/$DEV" --confirm
  [[ "$FRC" -eq 0 ]] || { bad "the preliminary flash failed (exit $FRC)"; return 1; }
  umount_all
}

# ---- flash in the background with its own process group (so Ctrl+C can be sent to it)
flash_bg() {     # flash_bg ID -> RAW, PGID, BGPID
  local id="$1"
  RAW="$RES/ctrlc_${id}.txt"; local pf="$RES/.pgid_${id}"; rm -f "$pf"
  info_file "$id"; mon_start "$id"
  # Background commands of a script ignore SIGINT; the launcher restores it before exec.
  ( ${SUDO:+sudo -n} python3 -c 'import os,signal,sys
signal.signal(signal.SIGINT, signal.SIG_DFL)
try:
    os.setsid()
except OSError:          # sudo already made us a group leader: setsid gives EPERM and our own group is enough
    try: os.setpgid(0, 0)
    except OSError as e: sys.stderr.write("LAUNCHER: could not create a process group: %s\n" % e); sys.exit(97)
open(sys.argv[1], "w").write(str(os.getpid()))
os.execvp(sys.argv[2], sys.argv[2:])' "$pf" python3 -u bin/nexus-sonda.py --flash-clean --img "$IMG" --dev "/dev/$DEV" --confirm > "$RAW" 2>&1 < /dev/null ) &
  BGPID=$!
  PGID=""; local i
  for i in $(seq 1 50); do [[ -s "$pf" ]] && { PGID="$(cat "$pf")"; break; }; sleep 0.1; done
}
wait_pct() {  # wait_pct "3[0-9]" : wait for that range of write progress (shows the progress)
  local i l
  for i in $(seq 1 1800); do
    l="$(tr '\r' '\n' < "$RAW" | grep 'Writing drive' | tail -1)"
    [[ $((i % 4)) -eq 0 && -n "$l" ]] && printf '\r  progress: %-60s' "$l"
    grep -q "Writing drive: $1%" <<<"$l" && { echo; return 0; }
    if ! kill -0 "$BGPID" 2>/dev/null; then
      echo
      rep "  The background flash ended before reaching ${1}%. First lines of its output:"
      head -5 "$RAW" | sed 's/^/     /' | tee -a "$REP"
      return 1
    fi
    sleep 0.5
  done
  return 1
}
wait_end() {  # wait_end SECONDS -> 0 if it finished in time (sets BGRC and TFIN)
  local s0 i; s0="$(date +%s.%N)"
  for i in $(seq 1 $(( $1 * 2 ))); do
    if ! kill -0 "$BGPID" 2>/dev/null; then
      wait "$BGPID"; BGRC=$?; TFIN="$(awk -v a="$s0" -v b="$(date +%s.%N)" 'BEGIN{printf "%.1f", b-a}')"; return 0
    fi
    sleep 0.5
  done
  return 1
}
kill_group() { [[ -n "$PGID" ]] && $SUDO kill -KILL -- "-$PGID" 2>/dev/null; }

recover() {    # a normal flash after an interruption: it must work
  local rid; rid="$(next_id "$1-$CFG")"
  rep "  Recovery: normal flash ($rid)"
  umount_all
  flash_run "$rid" --flash-clean --img "$IMG" --dev "/dev/$DEV" --confirm
  chk "the following flash ends with exit 0 (exit $FRC)" eq "$FRC" 0
  chk "the following flash reaches [OK]" grep -q '\[OK\]' "$RES/flash_${rid}.txt"
  audit_extra "$rid"
}

# ------------------------------------------------------------------ T4
t4() {
  begin T4
  ensure_profile || { end_test; return; }
  umount_all
  local prof; prof="$(sonda --detect "/dev/$DEV" 2>/dev/null | sed -n 's/^APA Profile: \([a-z]*\).*/\1/p' | head -1)"
  if [[ "$prof" != "nexus" && "$prof" != "definitive" ]]; then bad "could not detect the profile (nexus or definitive): '$prof'"; end_test; return; fi
  rep "  detected profile: $prof"
  local s0 h0 s1 h1 s2 h2 rc1 rc2 rc0
  s0="$(stored)"; h0="$(hsec0)"
  rep "  before:  stored checksum=$s0  sector0=$h0"
  sonda --fix-checksum --dev "/dev/$DEV" --confirm > "$RES/fixchecksum0_$ID.txt" 2>&1; rc0=$?
  rep "  without --profile: exit=$rc0 ($(head -1 "$RES/fixchecksum0_$ID.txt" | cut -c1-100))"
  if [[ "$rc0" -ne 0 ]]; then
    note "without --profile the tool does not choose a profile for you (exit $rc0): deliberate design, Iris imposes none"
    chk "by refusing without --profile it writes nothing (sector 0 untouched)" eq "$(hsec0)" "$h0"
  fi
  sonda --fix-checksum --profile "$prof" --dev "/dev/$DEV" --confirm > "$RES/fixchecksum1_$ID.txt" 2>&1; rc1=$?
  s1="$(stored)"; h1="$(hsec0)"
  rep "  1st run with --profile $prof: exit=$rc1  checksum=$s1  sector0=$h1"
  sonda --fix-checksum --profile "$prof" --dev "/dev/$DEV" --confirm > "$RES/fixchecksum2_$ID.txt" 2>&1; rc2=$?
  s2="$(stored)"; h2="$(hsec0)"
  rep "  2nd run with --profile $prof: exit=$rc2  checksum=$s2  sector0=$h2"
  chk "both runs with an explicit profile end with exit 0" eq "$rc1$rc2" "00"
  chk "the checksum does not change on a healthy medium" eq "$s0$s1$s2" "$s0$s0$s0"
  chk "sector 0 does not change (idempotent)" eq "$h0$h1$h2" "$h0$h0$h0"
  [[ -n "$s0" ]] || bad "could not read the stored checksum"
  end_test
}

# ------------------------------------------------------------------ T3
t3() {
  begin T3
  ensure_profile || { end_test; return; }
  umount_all
  if ! mnt_p3; then bad "could not mount $P3 (no exFAT support: exfat or exfat-fuse module)"; end_test; return; fi
  local marks; marks="$(pwd)/$RES/marks_${ID}.sha"
  $SUDO sh -c 'echo "test $1" > "$2/marker.txt"; mkdir -p "$2/data"' sh "$(date -Is) $RANDOM" "$MNT"
  local i; for i in 1 2 3; do head -c 1048576 /dev/urandom | $SUDO tee "$MNT/data/f$i.bin" > /dev/null; done
  $SUDO sh -c 'cd "$1" && sha256sum marker.txt data/*.bin' sh "$MNT" > "$marks"
  rep "  user data created on partition 3: $(wc -l < "$marks") files"
  umnt_p3; umount_all
  local H0 L0 S0 s_before
  H0="$(hp3)"; L0="$(p3line)"; S0="$(hsec0)"; s_before="$(stored)"
  rep "  before: partition 3 (16 MiB)=$H0  checksum=$s_before"
  local uid; uid="$(next_id "T3u-$CFG")"
  flash_run "$uid" --update-sys --img "$IMG" --dev "/dev/$DEV" --confirm
  chk "--update-sys ends with exit 0 (exit $FRC)" eq "$FRC" 0
  chk "--update-sys reaches [OK]" grep -q '\[OK\]' "$RES/flash_${uid}.txt"
  umount_all
  local H1 L1 S1
  H1="$(hp3)"; L1="$(p3line)"; S1="$(hsec0)"
  rep "  after: partition 3 (16 MiB)=$H1  sector0 before/after=$S0/$S1"
  chk "the partition-3 entry of the partition table does not change" eq "$L0" "$L1"
  if [[ "$H0" == "$H1" ]]; then ok "the first 16 MiB of partition 3 do not change at byte level"
  else warn "the first 16 MiB of partition 3 DO change at byte level (before $H0, after $H1)"; fi
  if ! mnt_p3; then bad "could not mount $P3 again"; else
    chk "the user data is intact (sha256)" $SUDO sh -c 'cd "$1" && sha256sum -c --quiet "$2"' sh "$MNT" "$marks"
    chk "marker.txt is still in place" $SUDO test -f "$MNT/marker.txt"
    umnt_p3
  fi
  umount_all
  audit_extra "$uid"
  rep "  independent check: $RES/audit_${uid}.txt"
  end_test
}

# ------------------------------------------------------------------ T6a
t6a() {
  begin T6a
  ensure_profile || { end_test; return; }
  umount_all
  if ! mnt_p3; then bad "could not mount $P3"; end_test; return; fi
  ( cd "$MNT" && exec sleep 900 ) & HOLD=$!
  sleep 1
  rep "  a process (pid $HOLD) has its working directory inside $MNT"
  local H0 L0; H0="$(hhead)"; L0="$($SUDO sfdisk -d "/dev/$DEV" 2>/dev/null | md5sum | cut -c1-12)"
  local rid; rid="$(next_id "T6ax-$CFG")"
  flash_run "$rid" --flash-clean --img "$IMG" --dev "/dev/$DEV" --confirm
  kill "$HOLD" 2>/dev/null; HOLD=""
  chk "ends with exit 6 (exit $FRC)" eq "$FRC" 6
  chk "the message says umount_busy or device_busy" grep -qE 'umount_busy|device_busy|busy volume|in use' "$RES/flash_${rid}.txt"
  chk "nothing was written at the start of the medium" eq "$H0" "$(hhead)"
  chk "the partition table does not change" eq "$L0" "$($SUDO sfdisk -d "/dev/$DEV" 2>/dev/null | md5sum | cut -c1-12)"
  chk "the flash leaves no .gd_ext_* temporaries next to the image" test -z "$(find "$(dirname "$IMG")" -maxdepth 1 -name '.gd_ext_*' 2>/dev/null)"
  umnt_p3; umount_all
  end_test
}

# ------------------------------------------------------------------ T6b
t6b() {
  begin T6b
  umount_all
  local rid; rid="$(next_id "T6bx-$CFG")"
  rep "  flash in the background; Ctrl+C (SIGINT) is sent when it reaches ~30 %"
  [[ -n "$SUDO" ]] && sudo -v
  flash_bg "$rid"
  [[ -n "$PGID" ]] || { bad "could not start the flash"; head -5 "$RAW" 2>/dev/null | sed "s/^/     /" | tee -a "$REP"; mon_stop "$rid"; end_test; return; }
  if ! wait_pct "3[0-9]"; then
    bad "the flash did not reach 30 % (see $RAW)"; kill_group; mon_stop "$rid"; end_test; return
  fi
  $SUDO kill -INT -- "-$PGID"
  rep "  Ctrl+C sent at $(date +%T.%3N)"
  if wait_end 60; then ok "the process stops after Ctrl+C in ${TFIN} s (exit $BGRC)"
  else bad "the process did NOT stop within 60 s"; kill_group; wait "$BGPID" 2>/dev/null; fi
  mon_stop "$rid"
  local txt; txt="$(tr '\r' '\n' < "$RAW")"
  chk "it does not end in [OK]" test -z "$(grep -F '[OK]' <<<"$txt")"
  chk "the exit code is not 0" test "${BGRC:-1}" -ne 0
  if grep -q 'Traceback' <<<"$txt"; then warn "a Python traceback is shown (ugly, but not dangerous by itself)"; else ok "no traceback"; fi
  chk "no .gd_ext_* temporaries are left next to the image" test -z "$(find "$(dirname "$IMG")" -maxdepth 1 -name '.gd_ext_*' 2>/dev/null)"
  local left; left="$(pgrep -fa 'bin/nexus-sonda\.py|goldendisk\.py')"
  if [[ -z "$left" ]]; then ok "no Nexus Sonda processes are left"; else bad "Nexus Sonda processes are left:"; rep "$left" | cut -c1-160; fi
  rep "  output saved in $RAW"
  recover T6br
  end_test
}

# ------------------------------------------------------------------ T6c
t6c() {
  begin T6c
  rep "  Modes: m) you remove the card/cable   s) simulated (sysfs delete, the kernel drops it)"
  local mode; read -rp "  Mode [m/s]: " mode
  [[ "$mode" == "m" || "$mode" == "s" ]] || { rep "  cancelled"; return; }
  umount_all
  local rid; rid="$(next_id "T6cx-$CFG")"
  [[ -n "$SUDO" ]] && sudo -v
  flash_bg "$rid"
  [[ -n "$PGID" ]] || { bad "could not start the flash"; head -5 "$RAW" 2>/dev/null | sed "s/^/     /" | tee -a "$REP"; mon_stop "$rid"; end_test; return; }
  if ! wait_pct "3[0-9]"; then bad "it did not reach 30 %"; kill_group; mon_stop "$rid"; end_test; return; fi
  if [[ "$mode" == "m" ]]; then
    printf '\a'; echo; echo "  >>>>  NOW (the write is around 30 %): REMOVE THE CARD OR UNPLUG THE CABLE  <<<<"
  else
    echo 1 | $SUDO tee "/sys/block/$DEV/device/delete" > /dev/null
  fi
  rep "  device dropped at $(date +%T.%3N) (mode $mode)"
  if wait_end 120; then ok "the tool ends by itself in ${TFIN} s (it does not hang)"
  else bad "the tool is still alive 120 s after the removal (hung)"; kill_group; wait "$BGPID" 2>/dev/null; fi
  mon_stop "$rid"
  chk "it ends with an error (exit $BGRC)" test "${BGRC:-0}" -ne 0
  chk "it does not say [OK]" test -z "$(tr '\r' '\n' < "$RAW" | grep -F '[OK]')"
  rep "  final code and message:"; tr '\r' '\n' < "$RAW" | grep -E 'ERROR|Error|error' | tail -3 | sed 's/^/     /' | tee -a "$REP"
  if [[ "$mode" == "m" ]]; then read -rp "  Plug the card back in and press Enter: " _
  else for s in /sys/class/scsi_host/host*/scan; do echo '- - -' | $SUDO tee "$s" > /dev/null; done; fi
  local i; for i in $(seq 1 30); do [[ -b "/dev/$DEV" ]] && break; sleep 1; done
  if [[ -b "/dev/$DEV" ]]; then
    ok "the medium comes back as /dev/$DEV"
    recover T6cr
  else
    warn "the medium does not come back as $DEV: check lsblk and flash again with the new name (T7 does that)"
  fi
  end_test
}

# ------------------------------------------------------------------ T5
create_variant() {   # create_variant ext
  local ext="$1" f tool
  f="$IMG.$ext"
  [[ -e "$f" ]] && return 0
  local sz free; sz="$(stat -c %s "$IMG")"; free="$(df --output=avail -B1 "$(dirname "$IMG")" | tail -1)"
  echo "  $f does not exist. Creating it takes a few minutes and uses up to $(( sz / 1048576 )) MiB (free: $(( free / 1048576 )) MiB)."
  local r; read -rp "  Create it now? [y/N]: " r; [[ "$r" == "y" || "$r" == "Y" ]] || return 1
  [[ "$free" -gt "$sz" ]] || { echo "  Not enough space."; return 1; }
  case "$ext" in
    xz)     command -v xz >/dev/null && xz -T0 -k -c "$IMG" > "$f" ;;
    tar.gz) tar czf "$f" -C "$(dirname "$IMG")" "$(basename "$IMG")" ;;
    7z)     tool="$(command -v 7z || command -v 7zz || command -v 7za)"
            [[ -n "$tool" ]] && "$tool" a "$f" "$IMG" > /dev/null ;;
  esac
  [[ -s "$f" ]] || { rm -f "$f"; echo "  Could not create $f (is the tool missing?)"; return 1; }
}
watch_temp() {   # logs .gd_ext_* next to the image and in /tmp
  local f
  while :; do
    for f in "$(dirname "$IMG")"/.gd_ext_* /tmp/.gd_ext_*; do
      [[ -e "$f" ]] && echo "$(date +%T) $f $(stat -c '%s' "$f" 2>/dev/null || echo ?) ${f##*/}"
    done
    sleep 1
  done
}
settle_cache() {   # wait for dirty pages to drop below 100 MB so we do not measure what another operation left
  sync
  local i d
  for i in $(seq 1 120); do
    d="$(awk '/^Dirty:/{print $2}' /proc/meminfo)"
    [[ "${d:-0}" -lt 102400 ]] && return 0
    sleep 1
  done
  return 1
}
t5_variant() {
  local ext="$1"
  local code; case "$ext" in xz) code=T5x ;; tar.gz) code=T5t ;; *) code=T5z ;; esac
  begin "$code"
  local f="$IMG.$ext"
  if [[ ! -e "$f" ]] && ! create_variant "$ext"; then rep "  variant .$ext not available: TEST SKIPPED (it does not count as passed)"; OMIT=1; end_test; return; fi
  umount_all
  settle_cache || warn "Dirty did not drop below 100 MB before starting (the measurement may include leftovers of creating the archive)"
  local rid; rid="$(next_id "${T}r-$CFG")"
  local W="$RES/tempfiles_${rid}.txt"
  watch_temp > "$W" 2>/dev/null & WATCH=$!
  flash_run "$rid" --flash-clean --img "$f" --dev "/dev/$DEV" --confirm
  kill "$WATCH" 2>/dev/null; WATCH=""
  chk "ends with exit 0 (exit $FRC)" eq "$FRC" 0
  chk "reaches [OK]" grep -q '\[OK\]' "$RES/flash_${rid}.txt"
  chk "the .gd_ext_* temporary shows up next to the image" grep -q "$(dirname "$IMG")/.gd_ext_" "$W"
  chk "/tmp is not used to extract" test -z "$(grep ' /tmp/.gd_ext_' "$W")"
  chk "the temporary is gone when it ends" test -z "$(find "$(dirname "$IMG")" /tmp -maxdepth 1 -name '.gd_ext_*' 2>/dev/null)"
  local dmax wmax
  dmax="$(awk -F, 'NR>1 && $2+0>m{m=$2+0} END{print m+0}' "$RES/memory_${rid}.csv")"
  wmax="$(awk -F, 'NR>1 && $3+0>m{m=$3+0} END{print m+0}' "$RES/memory_${rid}.csv")"
  rep "  memory: Dirty max ${dmax} kB, Writeback max ${wmax} kB"
  chk "Dirty and Writeback stay below 512 MB" test "$dmax" -lt 524288 -a "$wmax" -lt 524288
  local r; read -rp "  While it was flashing, did the desktop respond well? [y / n / note]: " r
  note "desktop: ${r:-no answer}"
  audit_extra "$rid"
  end_test
}
t5_space() {
  begin T5sp
  local f="$IMG.xz"
  [[ -e "$f" ]] || { rep "  $f is needed (create the xz variant first): TEST SKIPPED (it does not count as passed)"; OMIT=1; end_test; return; }
  ensure_profile || { end_test; return; }
  umount_all
  local mb; mb=$(( $(stat -c %s "$f") / 1048576 )); [[ $mb -gt 200 ]] && mb=200; [[ $mb -lt 1 ]] && mb=1
  local TM; TM="$(mktemp -d /tmp/nstmp.XXXXXX)"; CLEAN_MNT+=("$TM")
  $SUDO mount -t tmpfs -o "size=${mb}m" tmpfs "$TM" || { bad "could not mount the tmpfs"; end_test; return; }
  rep "  tmpfs of ${mb} MiB on $TM (smaller than twice the compressed image)"
  local H0 L0; H0="$(hhead)"; L0="$($SUDO sfdisk -d "/dev/$DEV" 2>/dev/null | md5sum | cut -c1-12)"
  local rid; rid="$(next_id "T5spr-$CFG")"
  SONDA_TMPDIR="$TM" flash_run "$rid" --flash-clean --img "$f" --dev "/dev/$DEV" --confirm
  chk "ends with exit 3 (exit $FRC)" eq "$FRC" 3
  chk "the message says insufficient_temp_space" grep -qiE 'insufficient.temp.space|Not enough free space' "$RES/flash_${rid}.txt"
  chk "nothing was written at the start of the medium" eq "$H0" "$(hhead)"
  chk "the partition table does not change" eq "$L0" "$($SUDO sfdisk -d "/dev/$DEV" 2>/dev/null | md5sum | cut -c1-12)"
  $SUDO umount "$TM" 2>/dev/null; rmdir "$TM" 2>/dev/null
  end_test
}
t5() { t5_variant xz; t5_variant tar.gz; t5_variant 7z; t5_space; }

# ------------------------------------------------------------------ T7
t7() {
  begin T7
  umount_all
  local i rid cks=() tots=()
  for i in 1 2 3; do
    rid="$(next_id "T7r-$CFG")"
    rep "  flash $i of 3 ($rid)"
    flash_run "$rid" --flash-clean --img "$IMG" --dev "/dev/$DEV" --confirm
    chk "flash $i: exit 0 (exit $FRC)" eq "$FRC" 0
    audit_extra "$rid"
    cks+=("$(grep -o 'Checksum: 0x[0-9a-fA-F]*' "$RES/flash_${rid}.txt" | head -1 | cut -d' ' -f2)")
    tots+=("$(grep -o 'END exit=[0-9]* total=[0-9.]*' "$RES/flash_${rid}.txt" | grep -o 'total=[0-9.]*' | cut -d= -f2)")
  done
  rep "  checksums: ${cks[*]}"
  rep "  total times (s): ${tots[*]}"
  chk "the three checksums are identical and not empty" test -n "${cks[0]}" -a "${cks[0]}" = "${cks[1]}" -a "${cks[1]}" = "${cks[2]}"
  local spread; spread="$(printf '%s\n' "${tots[@]}" | awk 'NR==1{mn=mx=$1} {if($1<mn)mn=$1; if($1>mx)mx=$1} END{if(mn>0)printf "%.0f", (mx-mn)/mn*100; else print 999}')"
  rep "  difference between the fastest and the slowest: ${spread} %"
  [[ "$spread" -gt 25 ]] && warn "time difference above 25 % (provisional threshold)"
  end_test
}

# ------------------------------------------------------------------ T8
t8() {
  begin T8
  local last="" f
  while IFS= read -r f; do
    if grep -qE '(END|FIN) exit=0' "$f" && grep -qE '\[OK\] (Flashed|Updated)' "$f"; then last="$f"; break; fi
  done < <(find "$RES" -maxdepth 1 -name 'flash_*.txt' -printf '%T@ %p\n' 2>/dev/null | sort -rn | cut -d' ' -f2-)
  rep "  Last flash that ended well: ${last:-none}. It is the one the card holds; boot it on the real PS2."
  echo "  Try booting several times with THIS same flash (without re-flashing). If one fails,"
  echo "  you can take the disk out and put it back: write it down as one more attempt."
  local n k p r
  read -rp "  How many boot attempts have you made? (0 = not yet): " n
  if ! [[ "$n" =~ ^[0-9]+$ ]] || [[ "$n" -eq 0 ]]; then warn "PS2 boot still pending"; end_test; return; fi
  read -rp "  How many booted correctly?: " k
  if ! [[ "$k" =~ ^[0-9]+$ ]] || [[ "$k" -gt "$n" ]]; then bad "invalid attempt data (attempts=$n, correct=$k)"; end_test; return; fi
  read -rp "  Did it boot on the FIRST attempt? [y/n]: " p
  read -rp "  Did you take the disk or the cable out and in between attempts? [y/n]: " r
  note "attempts=$n correct=$k first_attempt=$p reconnected_between_attempts=$r"
  if   [[ "$k" -eq "$n" ]]; then ok "the PS2 booted in $k of $n attempts"
  elif [[ "$k" -gt 0 ]];    then warn "intermittent boot on the PS2: $k of $n (the content is the same; suspect connection or power, not proven)"
  else bad "the PS2 did not boot in any of the $n attempts"
  fi
  if [[ "$k" -lt "$n" ]]; then
    read -rp "  What did you see on the screen when it failed?: " r; note "screen: $r"
    note "to rule out data: sha256 of sector 0 now = $(hsec0)"
  fi
  end_test
}

# ------------------------------------------------------------------ entry point of option 2
extras_cleanup() {
  [[ -n "$HOLD" ]] && kill "$HOLD" 2>/dev/null
  [[ -n "$WATCH" ]] && kill "$WATCH" 2>/dev/null
  local m
  for m in "${CLEAN_MNT[@]:-}"; do
    [[ -n "$m" && -d "$m" ]] || continue
    mountpoint -q "$m" 2>/dev/null && $SUDO umount "$m" 2>/dev/null
    rmdir "$m" 2>/dev/null
  done
  CLEAN_MNT=()
  session_stop
}

run_extras() {
  local o r
  choose_target || return 1
  confirm_wipe "These tests REWRITE /dev/$DEV several times (test media only)." || return 1
  sudo_check || return 1
  session_start
  while :; do
    echo
    echo "  A) Everything in the recommended order (T4, T3, T6a, T6b, T7, T5; then T6c and T8 if you want)"
    echo "  1) T4  --fix-checksum is idempotent        5) T6b Ctrl+C at ~30 %"
    echo "  2) T3  --update-sys with user data         6) T6c medium removed"
    echo "  3) T5  compressed images and no space      7) T7  three flashes in a row"
    echo "  4) T6a busy device                         8) T8  boot on a PS2 (by hand)"
    echo "  0) Back to the main menu"
    read -rp "Option: " o
    case "$o" in
      A|a) t4; t3; t6a; t6b; t7; t5
           read -rp "T6c (medium removed) now? [y/N]: " r; [[ "$r" == "y" || "$r" == "Y" ]] && t6c
           read -rp "T8 (write down the PS2 boot) now? [y/N]: " r; [[ "$r" == "y" || "$r" == "Y" ]] && t8 ;;
      1) t4 ;; 2) t3 ;; 3) t5 ;; 4) t6a ;; 5) t6b ;; 6) t6c ;; 7) t7 ;; 8) t8 ;;
      0) break ;;
      *) echo "Not a valid option." ;;
    esac
    python3 "$SUMMARIZE" --matrix > /dev/null 2>&1
    echo
    echo "== $RES/extras.csv =="
    if [[ -e "$RES/extras.csv" ]]; then
      if command -v column >/dev/null; then column -s, -t "$RES/extras.csv"; else cat "$RES/extras.csv"; fi
    fi
  done
  extras_cleanup
  echo "Done. Session monitors: $RES/*_${SID}.*  (align them with the start and end times of each extra_*.txt)."
  python3 "$SUMMARIZE" --matrix > /dev/null 2>&1
  python3 "$SUMMARIZE" --zip
  echo "Upload that zip (it has everything: extras.csv, extra_*, ctrlc_*, flash_*, audit_*, monitors)."
}
