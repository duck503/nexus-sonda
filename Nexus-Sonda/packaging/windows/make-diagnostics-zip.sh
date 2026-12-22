#!/usr/bin/env bash
# Assembles Nexus-Sonda-v<version>-windows-diagnostics.zip: the two Windows executables plus the Windows test kit.
# One script for everything, so the CI workflow and a maintainer on a laptop produce the same zip.
#
#   packaging/windows/make-diagnostics-zip.sh EXE_DIR [OUT_DIR]
#
# EXE_DIR must hold nexus-sonda.exe and nexus-sonda-cli.exe (the ones to be tested or published; this script
# never builds or modifies them). OUT_DIR defaults to ./dist. Run it from anywhere.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
EXE_DIR="${1:?usage: make-diagnostics-zip.sh EXE_DIR [OUT_DIR]}"
OUT_DIR="${2:-${ROOT_DIR}/dist}"

# absolute paths: the zip is created from inside a temporary folder, so relative ones would break
EXE_DIR="$(cd "$EXE_DIR" && pwd)"
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"

ver="$(cut -d'|' -f1 "${ROOT_DIR}/VERSION" | tr -d '[:space:]')"
[ -n "$ver" ] || { echo "ERROR: empty VERSION" >&2; exit 1; }

files=(
  "${EXE_DIR}/nexus-sonda.exe"
  "${EXE_DIR}/nexus-sonda-cli.exe"
  "${ROOT_DIR}/testkit/windows/probar_windows.ps1"
  "${ROOT_DIR}/testkit/windows/PROBAR_TESTER.bat"
  "${ROOT_DIR}/testkit/windows/TESTERS_WINDOWS.md"
  "${ROOT_DIR}/testkit/summarize.py"
  "${ROOT_DIR}/LICENSE"
)
for f in "${files[@]}"; do
  [ -f "$f" ] || { echo "ERROR: missing $f" >&2; exit 1; }
done

stage="$(mktemp -d "${TMPDIR:-/tmp}/nexus-sonda-diag.XXXXXX")"
trap 'rm -rf "$stage"' EXIT
cp -- "${files[@]}" "$stage/"

out="${OUT_DIR}/Nexus-Sonda-v${ver}-windows-diagnostics.zip"
rm -f -- "$out"
(cd "$stage" && zip -q -X "$out" -- *)
echo "[OK] ${out}"
unzip -l "$out" | tail -n +4 | head -n -2
