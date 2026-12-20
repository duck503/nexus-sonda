#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT_DIR"

RAW_VER=$(tr -d "\r\n" < "${ROOT_DIR}/VERSION" 2>/dev/null | cut -d"|" -f1 | xargs || echo 0.5.0)
VER_TAG="v${RAW_VER#v}"

export WINEPREFIX="${WINEPREFIX:-$HOME/.wine-nexus-sonda}"
export WINEDEBUG="-all"

if ! command -v wine >/dev/null 2>&1; then
    echo "[ERROR] Wine no esta instalado. Instalalo con: sudo apt update && sudo apt install -y wine64"
    exit 1
fi

if ! wine python --version >/dev/null 2>&1; then
    echo "[1/3] Configurando Python 3.12 para Windows dentro de Wine ($WINEPREFIX)..."
    mkdir -p /tmp/sonda-wine-setup
    PY_URL="https://"
    PY_URL="${PY_URL}www.python.org/ftp/python/3.12.8/python-3.12.8-amd64.exe"
    curl -fL "$PY_URL" -o /tmp/sonda-wine-setup/python-installer.exe
    # Verificacion de integridad: fija PY_SHA256 con el hash publicado por python.org
    # (o calculado por ti sobre una descarga verificada con la firma GPG/Sigstore).
    PY_GOT="$(sha256sum /tmp/sonda-wine-setup/python-installer.exe | cut -d' ' -f1)"
    if [ -n "${PY_SHA256:-}" ]; then
        if [ "$PY_GOT" != "$PY_SHA256" ]; then
            echo "ERROR: SHA-256 del instalador de Python no coincide ($PY_GOT)." >&2
            rm -rf /tmp/sonda-wine-setup; exit 1
        fi
    elif [ "${ALLOW_UNPINNED:-0}" != "1" ]; then
        echo "ERROR: define PY_SHA256=<hash> (hash obtenido: $PY_GOT) o ALLOW_UNPINNED=1 bajo tu riesgo." >&2
        rm -rf /tmp/sonda-wine-setup; exit 1
    fi
    wine /tmp/sonda-wine-setup/python-installer.exe /quiet InstallAllUsers=1 PrependPath=1 Include_test=0
    rm -rf /tmp/sonda-wine-setup
fi

echo "[2/3] Verificando PyInstaller, Pillow y certifi en Wine..."
wine python -m pip install --quiet --upgrade pip pyinstaller pillow certifi

echo "[3/3] Compilando dist/nexus-sonda.exe desde Linux..."
wine python -m PyInstaller --clean --noconfirm packaging/windows/nexus-sonda.spec

if [ -f "dist/nexus-sonda.exe" ]; then
    WIN_ZIP="dist/Nexus-Sonda-${VER_TAG}-windows-x86_64.zip"
    STAGE_DIR=$(mktemp -d /tmp/nh_win_zip.XXXXXX)
    cp -f "dist/nexus-sonda.exe" "${STAGE_DIR}/"
    [ -f "dist/nexus-sonda-cli.exe" ] && cp -f "dist/nexus-sonda-cli.exe" "${STAGE_DIR}/"
    [ -f "${ROOT_DIR}/LICENSE" ] && cp -f "${ROOT_DIR}/LICENSE" "${STAGE_DIR}/"
    [ -d "${ROOT_DIR}/share/licenses" ] && cp -f "${ROOT_DIR}/share/licenses/"* "${STAGE_DIR}/" 2>/dev/null || true
    if [ -f "${ROOT_DIR}/PORTADA.md" ]; then
        cp -f "${ROOT_DIR}/PORTADA.md" "${STAGE_DIR}/README.md"
    elif [ -f "${ROOT_DIR}/docs/README.md" ]; then
        cp -f "${ROOT_DIR}/docs/README.md" "${STAGE_DIR}/README.md"
    fi
    rm -f "$WIN_ZIP"
    (cd "$STAGE_DIR" && zip -r "${ROOT_DIR}/${WIN_ZIP}" . >/dev/null)
    rm -rf "$STAGE_DIR"

    (
        cd dist
        shopt -s nullglob
        files=(nexus-sonda.exe)
        if [ -f nexus-sonda-cli.exe ]; then files+=(nexus-sonda-cli.exe); fi
        files+=(Nexus-Sonda-${VER_TAG}*.AppImage Nexus-Sonda-${VER_TAG}*.zip)
        if [ ${#files[@]} -gt 0 ]; then
            { sha256sum "${files[@]}" | grep -v "\-old" || true; } > SHA256SUMS.txt
        fi
    )
    echo "=========================================="
    echo "[OK] Ejecutable (GUI):     $ROOT_DIR/dist/nexus-sonda.exe"
    [ -f dist/nexus-sonda-cli.exe ] && echo "[OK] Ejecutable (consola): $ROOT_DIR/dist/nexus-sonda-cli.exe"
    echo "[OK] Paquete ZIP Windows: $ROOT_DIR/$WIN_ZIP"
    echo "[OK] Hashes unificados en dist/SHA256SUMS.txt:"
    cat dist/SHA256SUMS.txt
    ls -lh dist/nexus-sonda.exe "$WIN_ZIP"
else
    echo "[ERROR] No se genero dist/nexus-sonda.exe"
    exit 1
fi
