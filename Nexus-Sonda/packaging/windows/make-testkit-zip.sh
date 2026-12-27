#!/usr/bin/env bash
# Assembles testkit/windows/Nexus-Sonda-windows-testkit.zip: the Windows tester kit WITHOUT the executables.
# Testers download the kit from the repository and the executables from the release (checking them against SHA256SUMS.txt).
# The zip is rebuilt by lanzadera.sh on every run and is deterministic (fixed timestamps, fixed order): if nothing changed,
# the bytes do not change, so Git shows no difference. tests/test_testkit_zip.py fails if it is out of date.
#
#   packaging/windows/make-testkit-zip.sh [OUT_DIR]        (default: testkit/windows)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT_DIR="${1:-${ROOT_DIR}/testkit/windows}"
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"

# name inside the zip  <-  source
members=(
  "LICENSE:${ROOT_DIR}/LICENSE"
  "PROBAR_TESTER.bat:${ROOT_DIR}/testkit/windows/PROBAR_TESTER.bat"
  "TESTERS_WINDOWS.md:${ROOT_DIR}/testkit/windows/TESTERS_WINDOWS.md"
  "VERSION:${ROOT_DIR}/VERSION"
  "probar_windows.ps1:${ROOT_DIR}/testkit/windows/probar_windows.ps1"
  "summarize.py:${ROOT_DIR}/testkit/summarize.py"
)
stage="$(mktemp -d "${TMPDIR:-/tmp}/nexus-sonda-testkit.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
names=()
for m in "${members[@]}"; do
  name="${m%%:*}"; src="${m#*:}"
  [ -f "$src" ] || { echo "ERROR: missing $src" >&2; exit 1; }
  cp -- "$src" "${stage}/${name}"
  chmod 644 "${stage}/${name}"
  touch -d "2026-01-01 00:00:00" "${stage}/${name}"
  names+=("$name")
done

out="${OUT_DIR}/Nexus-Sonda-windows-testkit.zip"
rm -f -- "$out"
(cd "$stage" && zip -q -X "$out" "${names[@]}")
echo "[OK] ${out}"
unzip -l "$out" | tail -n +4 | head -n -2
