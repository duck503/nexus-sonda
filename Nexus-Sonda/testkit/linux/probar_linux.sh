#!/usr/bin/env bash
# Nexus Sonda - Linux test kit (one entry point).
#
#   bash testkit/linux/probar_linux.sh [--live]
#
# Run it from anywhere: it moves to the project folder (the one with bin/nexus-sonda.py) and writes to ./results.
#   --live   also opens a second console that only DISPLAYS iostat (it records nothing; closing it is harmless)
#
# Menu:
#   1  Flash test        diag (read-only) -> monitors -> flash -> independent audit -> summary -> zip
#   2  Extra tests       T3 to T8 (update-sys, fix-checksum, compressed images, interruptions, 3 flashes, PS2 boot)
#   3  Pause study       raw dd in several write patterns, in a fixed order with rests (does not use Nexus Sonda to write)
#   4  GUI audit         monitors while you flash with the GUI, then a read-only check of the result
#
# Options 1 to 3 ERASE the chosen medium. Use only a microSD card, USB stick or disk you can lose.
# Only USB or SD disks that are not part of the running system are offered, and you must type the disk name.
# Needs: bash, python3, sudo, lsblk, dd, sfdisk, fsck.exfat (exfatprogs), sha256sum; optional: iostat (sysstat), smartctl.
set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/../.." && pwd)"
LIVE=0
export LIVE
for a in "$@"; do
  case "$a" in
    --live) LIVE=1 ;;
    -h|--help) sed -n 2,20p "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "Unknown option: $a"; exit 2 ;;
  esac
done

if [[ -f bin/nexus-sonda.py ]]; then ROOT="$(pwd)"; fi
[[ -f "$ROOT/bin/nexus-sonda.py" ]] || { echo "Cannot find bin/nexus-sonda.py. Run this from the project folder."; exit 1; }
cd "$ROOT" || exit 1

SUMMARIZE="$ROOT/testkit/summarize.py"
[[ -f "$SUMMARIZE" ]] || SUMMARIZE="$HERE/../summarize.py"
[[ -f "$SUMMARIZE" ]] || { echo "Cannot find testkit/summarize.py."; exit 1; }

RES="results"
# Results written by older versions of the kit lived in ./resultados: keep using that folder if it is the only one.
if [[ ! -d results && -d resultados ]]; then RES="resultados"; fi
export NS_RESULTS="$RES"
mkdir -p "$RES"

# shellcheck source=lib/common.sh
source "$HERE/lib/common.sh"
# shellcheck source=lib/flash.sh
source "$HERE/lib/flash.sh"
# shellcheck source=lib/extras.sh
source "$HERE/lib/extras.sh"
# shellcheck source=lib/pauses.sh
source "$HERE/lib/pauses.sh"
# shellcheck source=lib/gui_audit.sh
source "$HERE/lib/gui_audit.sh"

cleanup() {
  extras_cleanup 2>/dev/null
  mon_stop_all
  live_close
}
trap cleanup EXIT
trap 'exit 130' INT TERM

missing=""
for c in sfdisk fsck.exfat lsblk dd sha256sum stdbuf python3; do command -v "$c" > /dev/null || missing="$missing $c"; done
[[ -n "$missing" ]] && echo "WARNING: missing:$missing (some checks will fail)"
command -v iostat > /dev/null || echo "NOTE: iostat is missing (sudo apt install sysstat); the tests go on without it."

while :; do
  echo
  echo "=== Nexus Sonda - Linux test kit ==="
  echo "  1) Flash test            (ERASES the medium: flash + audit + summary)"
  echo "  2) Extra tests T3-T8     (ERASES the medium several times)"
  echo "  3) Pause study           (ERASES the medium: raw dd runs, B A B by default)"
  echo "  4) GUI audit             (record while you flash with the GUI, then read-only check)"
  echo "  0) Quit"
  read -rp "Option: " opt
  case "$opt" in
    1) run_flash_test ;;
    2) run_extras ;;
    3) run_pause_study ;;
    4) run_gui_audit ;;
    0|q|Q) break ;;
    *) echo "Not a valid option." ;;
  esac
done
echo "Bye. Results are in ./$RES (upload the zips that were created there)."
