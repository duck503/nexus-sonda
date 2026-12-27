# shellcheck shell=bash
# Menu option 1: flash test. Diag (read-only) -> monitors -> flash with a timestamp on every line
# -> independent audit (T2) -> summary -> zip. Replaces the old steps 01 to 04 (two terminals) by one run.

run_flash_test() {
  choose_target || return 1
  local ID; ID="$(next_id "$CFG")"
  echo "Test: $ID   (config $CFG, Linux, /dev/$DEV, image $IMG)"
  confirm_wipe "This will ERASE the WHOLE of /dev/$DEV and write the image $IMG (test media only)." || return 1
  sudo_check || return 1
  umount_all

  info_file "$ID"
  run_diag "$ID"
  live_open
  echo
  flash_run "$ID" --flash-clean --img "$IMG" --dev "/dev/$DEV" --confirm
  live_close
  echo
  echo "Flash finished (exit $FRC). Auditing (read-only)..."
  audit_run "$ID"
  echo "  audit verdict: ${AUDIT_VERDICT:-no summary}"
  python3 "$SUMMARIZE" "$ID"
  python3 "$SUMMARIZE" --zip "$ID"
  echo
  echo "Test $ID closed. Upload the zip that was just created in $RES/ (it contains no serial numbers)."
}
