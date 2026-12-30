#!/usr/bin/env bash
# Build the Nexus Sonda AppImages from this repository. Non-interactive, so it can run in CI.
#
#   packaging/linux/build-appimage.sh system     -> dist/Nexus-Sonda-v<VERSION>-System-x86_64.AppImage
#   packaging/linux/build-appimage.sh portable   -> dist/Nexus-Sonda-v<VERSION>-Portable-x86_64.AppImage
#
# The AppDir contents, the .desktop file and AppRun are exactly the ones the maintainer's interactive
# packaging script has always produced; what changed is that every downloaded tool is pinned to an exact
# version and verified against a SHA-256 before it is used, and the Portable Python comes from an
# explicit lock file (packaging/linux/portable-python.lock) instead of "whatever is newest today".
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
OUT_DIR="${OUT_DIR:-${ROOT_DIR}/dist}"
CACHE_DIR="${CACHE_DIR:-${ROOT_DIR}/build/appimage-cache}"

# ---- pinned tools (update together with a review of the new release) -------------------------------
APPIMAGETOOL_URL="https://github.com/AppImage/appimagetool/releases/download/1.9.1/appimagetool-x86_64.AppImage"
APPIMAGETOOL_SHA256="ed4ce84f0d9caff66f50bcca6ff6f35aae54ce8135408b3fa33abfc3cb384eb0"
RUNTIME_URL="https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-x86_64"
RUNTIME_SHA256="2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d"
MICROMAMBA_URL="https://github.com/mamba-org/micromamba-releases/releases/download/2.10.0-1/micromamba-linux-64"
MICROMAMBA_SHA256="73ffc9f5294c552c6abf3c647a014e3076a19e6dccd01286302e923a1cba9d1d"
PORTABLE_LOCK="${ROOT_DIR}/packaging/linux/portable-python.lock"

case "${1:-}" in
    system|System)     MODE="System" ;;
    portable|Portable) MODE="Portable" ;;
    *) echo "usage: $0 system|portable" >&2; exit 2 ;;
esac

RAW_VER=$(tr -d '\r\n' < "${ROOT_DIR}/VERSION" | cut -d'|' -f1 | tr -d '[:space:]')
[ -n "$RAW_VER" ] || { echo "[ERROR] empty VERSION" >&2; exit 1; }
VER_TAG="v${RAW_VER#v}"
mkdir -p "$OUT_DIR" "$CACHE_DIR"

# fetch URL SHA256 DEST : download once, verify, refuse anything that does not match
fetch() {
    local url="$1" sha="$2" dest="$3"
    if [ -f "$dest" ] && echo "${sha}  ${dest}" | sha256sum -c --status -; then return 0; fi
    echo "[*] Downloading ${url##*/}" >&2
    curl -fL --retry 3 -sS -o "${dest}.part" "$url"
    if ! echo "${sha}  ${dest}.part" | sha256sum -c --status -; then
        echo "[ERROR] SHA-256 mismatch for ${url}" >&2
        rm -f "${dest}.part"
        exit 1
    fi
    mv -f "${dest}.part" "$dest"
}

get_appimagetool() {
    local tool="${CACHE_DIR}/appimagetool-1.9.1-x86_64.AppImage"
    fetch "$APPIMAGETOOL_URL" "$APPIMAGETOOL_SHA256" "$tool"
    chmod +x "$tool"
    echo "$tool"
}

get_runtime() {
    local rt="${CACHE_DIR}/runtime-x86_64-20251108"
    fetch "$RUNTIME_URL" "$RUNTIME_SHA256" "$rt"
    echo "$rt"
}

get_portable_python() {
    local py_dir="${CACHE_DIR}/python-standalone"
    local mm="${CACHE_DIR}/micromamba-2.10.0-1"
    if [ ! -x "${py_dir}/bin/python3" ]; then
        echo "[*] Creating the portable Python 3.12 + Tk environment from the lock file..." >&2
        fetch "$MICROMAMBA_URL" "$MICROMAMBA_SHA256" "$mm"
        chmod +x "$mm"
        rm -rf "$py_dir"
        MAMBA_ROOT_PREFIX="${CACHE_DIR}/mamba-root" "$mm" create -y -p "$py_dir" --file "$PORTABLE_LOCK" >/dev/null
    fi
    echo "$py_dir"
}

stage_files() {
    local dest="$1"
    mkdir -p "$dest"
    for item in VERSION bin lib gui share docs LICENSE launch-windows.bat; do
        [ -e "${ROOT_DIR}/${item}" ] && cp -Rf "${ROOT_DIR}/${item}" "$dest/"
    done
    [ -d "${ROOT_DIR}/share/licenses" ] && cp -f "${ROOT_DIR}/share/licenses/"* "$dest/" 2>/dev/null || true
    [ -f "${ROOT_DIR}/share/icons/nexus-sonda-icon.png" ] && cp -f "${ROOT_DIR}/share/icons/nexus-sonda-icon.png" "$dest/nexus-sonda.png" || true
    if [ -f "${ROOT_DIR}/PORTADA.md" ]; then
        cp -f "${ROOT_DIR}/PORTADA.md" "$dest/README.md"
        for l in es pt; do [ -f "${ROOT_DIR}/PORTADA.${l}.md" ] && cp -f "${ROOT_DIR}/PORTADA.${l}.md" "$dest/README.${l}.md"; done
    elif [ -f "${ROOT_DIR}/docs/README.md" ]; then
        cp -f "${ROOT_DIR}/docs/README.md" "$dest/README.md"
    fi
    find "$dest" -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
    chmod +x "${dest}/bin/"* "${dest}/lib/"*.sh 2>/dev/null || true
}

build_appimage() {
    local tool runtime tmp appdir out pydir
    tool=$(get_appimagetool)
    runtime=$(get_runtime)
    tmp=$(mktemp -d /tmp/nh_appdir.XXXXXX)
    appdir="${tmp}/Nexus-Sonda.AppDir"
    out="${OUT_DIR}/Nexus-Sonda-${VER_TAG}-${MODE}-x86_64.AppImage"
    rm -f "$out"
    stage_files "$appdir"

    if [ "$MODE" = "Portable" ]; then
        pydir=$(get_portable_python)
        cp -Rf "$pydir" "${appdir}/python"
    fi

    cat << 'DESKTOP' > "${appdir}/nexus-sonda.desktop"
[Desktop Entry]
Type=Application
Name=Nexus Sonda
Comment=PSBBN Disk & Diagnostics Tool
Exec=nexus-sonda
Icon=nexus-sonda
Categories=Utility;System;
Terminal=false
StartupWMClass=nexus-sonda
DESKTOP

    cat << 'APPRUN' > "${appdir}/AppRun"
#!/bin/bash
SELF="$(readlink -f "$0")"
HERE="${SELF%/*}"
export APPIMAGE="${APPIMAGE:-$0}"
RT="/tmp/nexus-sonda-runtime-${UID}"
rm -rf "$RT" && mkdir -p "$RT"
cp -Rf "${HERE}/VERSION" "${HERE}/bin" "${HERE}/lib" "${HERE}/gui" "${HERE}/share" "${HERE}/docs" "${HERE}/nexus-sonda.png" "$RT/" 2>/dev/null || true
if [ -d "${HERE}/python" ] && ! python3 -c "import tkinter" >/dev/null 2>&1; then
    export PYTHONHOME="${HERE}/python"
    export PATH="${HERE}/python/bin:${PATH}"
    export TCL_LIBRARY="${HERE}/python/lib/tcl8.6"
    export TK_LIBRARY="${HERE}/python/lib/tk8.6"
    [ -d /etc/fonts ] && export FONTCONFIG_PATH="/etc/fonts"
fi
"${RT}/bin/nexus-sonda" "$@"
rc=$?; rm -rf "$RT"; exit $rc
APPRUN
    chmod +x "${appdir}/AppRun"

    ARCH=x86_64 APPIMAGE_EXTRACT_AND_RUN=1 "$tool" --runtime-file "$runtime" "$appdir" "$out" >/dev/null
    chmod +x "$out"
    rm -rf "$tmp"
    echo "[OK] AppImage (${MODE}): $out"
}

build_appimage
