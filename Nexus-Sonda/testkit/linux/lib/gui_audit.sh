# shellcheck shell=bash
# Menu option 4: audit after a flash done with the GUI. READ-ONLY on the medium.
# Same T2 checks as the CLI audit (partition table, fsck.exfat -n, --detect) plus an independent
# full read-back against the image, the USB link speed and the kernel-log alerts.

run_gui_audit() {
  local ID EXPECTED="" ANS FAILS=0 WARNS=0
  choose_config || return 1
  choose_disk || return 1
  ID="$(next_id "$CFG-GUI")"
  REP="$RES/gui_${ID}.txt"; : > "$REP"

  read -rp "Image used by the GUI, for the full read-back [test.img; type 'none' to skip it]: " IMG
  IMG="${IMG:-test.img}"; [[ "$IMG" == "none" ]] && IMG=""
  [[ -z "$IMG" || -f "$IMG" ]] || { echo "Cannot find $IMG."; return 1; }
  read -rp "Expected checksum from a CLI flash of the SAME image on the SAME medium, like 0x078ec687 (Enter to skip): " EXPECTED
  [[ -z "$EXPECTED" || "$EXPECTED" =~ ^0x[0-9a-fA-F]+$ ]] || { echo "The checksum must look like 0x078ec687."; return 1; }
  sudo_check || return 1

  read -rp "Have you ALREADY flashed this medium with the GUI? [y/N]: " ANS
  if [[ "$ANS" != "y" && "$ANS" != "Y" ]]; then
    info_file "$ID"; run_diag "$ID"
    mon_start "$ID"; live_open
    echo
    echo "Monitors are running for $ID. Now flash /dev/$DEV with the GUI (untick 'quick check' for a full verification)."
    read -rp "Press Enter here when the GUI flash has finished ([OK] or error): " _
    live_close; mon_stop "$ID"
  fi

  local MOUNTED; MOUNTED="$(lsblk -no MOUNTPOINT "/dev/$DEV" 2>/dev/null | grep -v '^$' | head -3)"
  {
    echo "=== CHECK AFTER A GUI FLASH: $ID   $(date -Is)"
    echo "device: /dev/$DEV   $(lsblk -dno MODEL,SIZE "/dev/$DEV" 2>/dev/null)"
    [[ -n "$MOUNTED" ]] && echo "WARNING: partitions are mounted ($MOUNTED); unmount them and repeat for a more reliable check."
  } | tee -a "$REP"

  local FSCK RC_FSCK CMP_OUT="" CMP_RC=-1 DET RC_DET STORED SPEED ALERTS DM p
  rep ""; rep "== sfdisk -d /dev/$DEV"
  $SUDO sfdisk -d "/dev/$DEV" 2>&1 | sed 's/^device:.*//' | tee -a "$REP"
  rep ""; rep "== sector 0 (sha256, first 16 hex)"
  $SUDO dd if="/dev/$DEV" bs=512 count=1 status=none 2>/dev/null | sha256sum | cut -c1-16 | tee -a "$REP"
  rep ""; rep "== fsck.exfat -n $P3"
  FSCK="$($SUDO fsck.exfat -n "$P3" 2>&1)"; RC_FSCK=$?
  rep "$FSCK"; rep "[exit=$RC_FSCK]"

  rep ""; rep "== full read-back against the image (independent of the GUI verification mode)"
  if [[ -n "$IMG" && -f "$IMG" && "$IMG" == *.img ]]; then
    local ISIZE T0; ISIZE=$(stat -c %s "$IMG")
    rep "image: $IMG ($ISIZE bytes); the first 4096 bytes are skipped (sector 0 is sealed after writing)"
    $SUDO blockdev --flushbufs "/dev/$DEV" 2>/dev/null
    T0=$(date +%s)
    CMP_OUT="$($SUDO cmp -i 4096 -n $((ISIZE - 4096)) "$IMG" "/dev/$DEV" 2>&1)"; CMP_RC=$?
    rep "${CMP_OUT:-(no differences)}"; rep "[exit=$CMP_RC]  ($(( $(date +%s) - T0 )) s)"
  else
    rep "(no usable .img given; the full read-back was skipped)"
  fi

  rep ""; rep "== nexus-sonda --detect /dev/$DEV"
  DET="$($SUDO python3 bin/nexus-sonda.py --detect "/dev/$DEV" 2>&1)"; RC_DET=$?
  rep "$DET"; rep "[exit=$RC_DET]"
  STORED="$(grep -o 'Stored: 0x[0-9a-fA-F]*' <<<"$DET" | head -1 | cut -d' ' -f2)"

  rep ""; rep "== USB link speed of the medium (480 = USB 2.0, 5000 or more = USB 3.x)"
  SPEED="not a USB device or it could not be read"
  p="$(readlink -f "/sys/block/$DEV/device" 2>/dev/null)"
  while [[ -n "$p" && "$p" != "/" ]]; do
    if [[ -f "$p/speed" && -f "$p/idVendor" ]]; then SPEED="$(cat "$p/speed") Mb/s"; break; fi
    p="$(dirname "$p")"
  done
  rep "$SPEED"

  rep ""; rep "== dmesg of the last 45 minutes (link alerts or resets)"
  DM="$(dmesg -T --since "$(date -d '45 min ago' '+%Y-%m-%d %H:%M:%S')" 2>/dev/null || dmesg -T 2>/dev/null | tail -300)"
  ALERTS="$(grep -Ei 'iuCRC|\breset\b|offline|I/O error|uas.*(reset|error|abort|timeout|disconnect)|Aborted Command' <<<"$DM" | tail -8)"
  rep "${ALERTS:-(none)}"

  rep ""; rep "== verdict"
  chk "fsck.exfat is clean (exit $RC_FSCK)" eq "$RC_FSCK" 0
  if   [[ $CMP_RC -eq 0 ]]; then ok "full read-back: the image matches the medium byte for byte"
  elif [[ $CMP_RC -eq 1 ]]; then bad "full read-back: there are differences ($CMP_OUT)"
  elif [[ $CMP_RC -gt 1 ]]; then bad "full read-back: cmp could not read ($CMP_OUT)"
  else note "no full read-back (no image given)"; fi
  chk "--detect has no errors (exit $RC_DET)" eq "$RC_DET" 0
  grep -q "valid" <<<"$DET" || bad "--detect does not report the profile as valid"
  if [[ -n "$EXPECTED" ]]; then
    if [[ "${STORED,,}" == "${EXPECTED,,}" ]]; then ok "stored checksum $STORED = expected"
    else bad "stored checksum '$STORED' differs from the expected $EXPECTED"; fi
  else
    note "no expected checksum; stored = $STORED"
  fi
  [[ -n "$ALERTS" ]] && warn "there are alert lines in dmesg: review them"
  [[ -n "$MOUNTED" ]] && warn "partitions were mounted during the check"

  FAILS="$(grep -c '^ *\[FAIL\]' "$REP")"; WARNS="$(grep -c '^ *\[WARN\]' "$REP")"
  if [[ $FAILS -gt 0 ]]; then rep "VERDICT GUI $ID: FAIL (failures=$FAILS, warnings=$WARNS)"
  elif [[ $WARNS -gt 0 ]]; then rep "VERDICT GUI $ID: OK with warnings (warnings=$WARNS)"
  else rep "VERDICT GUI $ID: OK"; fi
  echo; echo "Saved in $REP. To keep the GUI's own log too, copy its log panel to $RES/guilog_${ID}.txt"
}
