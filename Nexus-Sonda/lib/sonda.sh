#!/bin/bash
# [EASTER EGG - sonda.sh] Explaining to a rubber duck why sudo asked for a password inside /dev/null while I stared at an empty terminal for twenty minutes with my cold cup of tea.
set -euo pipefail
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
IRIS="${SCRIPT_DIR}/iris.py"
GOLDENDISK="${SCRIPT_DIR}/goldendisk.sh"
ROOT_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
VAR_SRC="${ROOT_DIR}/var/source"
RAW_VERSION="$(tr -d "\r\n" < "${ROOT_DIR}/VERSION" 2>/dev/null || echo 0.5.0)"
VERSION="$(printf "%s" "$RAW_VERSION" | cut -d"|" -f1 | xargs)"
CODENAME="$(printf "%s" "$RAW_VERSION" | cut -s -d"|" -f2 | xargs)"

show_help() {
    printf "Nexus Sonda v%s — Universal PSBBN Disk, Flashing & Diagnostics CLI\n\n" "$VERSION"
    printf "USAGE:\n  nexus-sonda [COMMAND] [OPTIONS]\n\n"
    printf "LEVEL 1 — READ-ONLY DIAGNOSTICS (IRIS):\n"
    printf "  --detect <image|dev>             Fast profile, MBR & APA detection\n"
    printf "  --inspect <image|dev>            Full APA/MBR structural inspection\n"
    printf "  --gui                            Launch graphical interface (default)\n"
    printf "  --install-desktop                Install desktop menu shortcut & icon\n"
    printf "  -V, --version                    Show version\n"
    printf "  -h, --help                       Show this technical help\n\n"
    printf "LEVEL 2 — UNIVERSAL DISK FLASHING & UPDATES (requires sudo + --confirm):\n"
    printf "  --flash --img <file> --dev /dev/sdX [--profile auto] --confirm\n"
    printf "  --update --img <file> --dev /dev/sdX [--profile auto] --confirm\n"
    printf "  --fix-checksum --dev /dev/sdX [--profile auto] --confirm\n"
    printf "  --launch-definitive              Clone/update & run official PSBBN Definitive\n\n"
    printf "COMPATIBILITY ALIASES:\n"
    printf "  --flash-nexus | --flash-custom | --update-nexus | --update-custom | --fix-nexus | --fix-definitive\n\n"
    printf "GLOBAL FLAGS:\n  --verify <strict|fast>                   Verification mode (default: strict)\n"
    printf "  --dry-run                                Validate target & profile without writing\n"
    printf "  --json | --plain | --quiet | --confirm   Non-interactive & machine output\n\n"
    printf "Full guide: docs/CLI.md\n"
}

CMD=""; IMG=""; DEV=""; PROFILE="auto"; CONFIRM=0; OUT="human"; VERIFY_MODE="strict"; DRY_RUN=0
die() {
    local code="$1" msg="$2"
    if [ "$OUT" = "json" ]; then
        python3 -c 'import json,sys; print(json.dumps({"schema_version":1,"status":"error","code":int(sys.argv[1]),"message":sys.argv[2]}))' "$code" "$msg"
    else
        printf "[ERROR %s] %s
" "$code" "$msg" >&2
    fi
    exit "$code"
}

while [ $# -gt 0 ]; do
    case "$1" in
        -V|--version) echo "Nexus Sonda v${VERSION}${CODENAME:+ — $CODENAME}"; exit 0 ;;
        -h|--help) show_help; exit 0 ;;
        --detect) CMD="detect"; shift ;;
        --inspect) CMD="inspect"; shift ;;
        --flash) CMD="flash"; shift ;;
        --update) CMD="update"; shift ;;
        --fix-checksum) CMD="fix-checksum"; shift ;;
        --fix-nexus) CMD="fix-checksum"; PROFILE="nexus"; shift ;;
        --flash-nexus) CMD="flash"; PROFILE="nexus"; shift ;;
        --update-nexus) CMD="update"; PROFILE="nexus"; shift ;;
        --flash-custom) CMD="flash"; PROFILE="custom"; shift ;;
        --update-custom) CMD="update"; PROFILE="custom"; shift ;;
        --fix-definitive) CMD="fix-checksum"; PROFILE="definitive"; shift ;;
        --profile) [ $# -ge 2 ] || die 2 "Option --profile requires a value (auto, nexus, definitive, custom)."; PROFILE="$2"; shift 2 ;;
        --gui) CMD="gui"; shift ;;
        --install-desktop) CMD="install-desktop"; shift ;;
        --launch-definitive) CMD="launch-definitive"; shift ;;
        --img) [ $# -ge 2 ] || die 2 "Option --img requires a file path."; IMG="$2"; shift 2 ;;
        --dev) [ $# -ge 2 ] || die 2 "Option --dev requires a block device (e.g. /dev/sdX)."; DEV="$2"; shift 2 ;;
        --verify) [ $# -ge 2 ] || die 2 "Option --verify requires strict or fast."; VERIFY_MODE="$2"; shift 2 ;;
        --dry-run) DRY_RUN=1; shift ;;
        --confirm) CONFIRM=1; shift ;;
        --json) OUT="json"; shift ;;
        --plain|-q|--quiet) OUT="plain"; shift ;;
        --*) die 2 "Unknown option: '$1'. Run 'nexus-sonda --help' to see valid flags." ;;
        *) [ -z "$DEV" ] && [ -b "$1" -o -b "/dev/$1" ] && DEV="$1" || { [ -z "$IMG" ] && IMG="$1" || die 2 "Unexpected extra argument: '$1'."; }; shift ;;
    esac
done

ask_confirm() {
    [ -n "$DEV" ] || die 2 "Missing target device (--dev /dev/sdX)."
    [ "$DRY_RUN" -eq 1 ] && return 0
    [ "$CONFIRM" -eq 1 ] && return 0
    [ "$OUT" != "human" ] && die 2 "Flag --confirm is required in non-interactive mode (--json / --plain)."
    echo "[DISCLAIMER] Raw disk write on ${DEV}. All existing data on ${DEV} will be erased."
    read -r -p "Type YES in uppercase to confirm: " ans
    [ "$ans" = "YES" ] && CONFIRM=1 || die 2 "Operation aborted: user did not type YES."
}

case "$CMD" in
    detect) [ -n "${IMG:-$DEV}" ] || die 2 "Missing image or device path for --detect."; python3 "$IRIS" --detect --"$OUT" "${IMG:-$DEV}" ;;
    inspect) [ -n "${IMG:-$DEV}" ] || die 2 "Missing image or device path for --inspect."; python3 "$IRIS" --inspect --"$OUT" "${IMG:-$DEV}" ;;
    fix-checksum) ask_confirm; EXTRA_GD=(); [ "$DRY_RUN" -eq 1 ] && EXTRA_GD+=(--dry-run) || EXTRA_GD+=(--confirm); "$GOLDENDISK" --fix-checksum --profile "$PROFILE" --dev "$DEV" "${EXTRA_GD[@]}" --"$OUT" ;;
    flash) [ -n "$IMG" ] || die 2 "Missing source image (--img file.img) for --flash."; ask_confirm; EXTRA_GD=(--verify "$VERIFY_MODE"); [ "$DRY_RUN" -eq 1 ] && EXTRA_GD+=(--dry-run) || EXTRA_GD+=(--confirm); "$GOLDENDISK" --flash-clean --profile "$PROFILE" --img "$IMG" --dev "$DEV" "${EXTRA_GD[@]}" --"$OUT" ;;
    update) [ -n "$IMG" ] || die 2 "Missing source image (--img file.img) for --update."; ask_confirm; EXTRA_GD=(--verify "$VERIFY_MODE"); [ "$DRY_RUN" -eq 1 ] && EXTRA_GD+=(--dry-run) || EXTRA_GD+=(--confirm); "$GOLDENDISK" --update-sys --profile "$PROFILE" --img "$IMG" --dev "$DEV" "${EXTRA_GD[@]}" --"$OUT" ;;
    launch-definitive)
        mkdir -p "$VAR_SRC"; REPO_DIR="${SONDA_DEF_DIR:-${VAR_SRC}/PSBBN-Definitive-English-Patch}"
        if [ -d "$REPO_DIR/.git" ]; then git -C "$REPO_DIR" pull --ff-only; else GH_REPO=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["repo"])' "${ROOT_DIR}/share/profiles/definitive.json"); GH_HOST="github.com"; git clone --depth 1 "https://${GH_HOST}/${GH_REPO}.git" "$REPO_DIR"; fi
        ENTRY=$(find "$REPO_DIR" -maxdepth 2 -name "*.sh" | head -n 1)
        [ -n "$ENTRY" ] && { chmod +x "$ENTRY"; cd "$REPO_DIR" && exec bash "$ENTRY"; } || { echo "[ERROR] Official script not found" >&2; exit 1; } ;;
    gui|"")
        exec python3 "${ROOT_DIR}/gui/launcher.py" ;;
    install-desktop)
        TARGET="${APPIMAGE:-${ROOT_DIR}/bin/nexus-sonda}"
        mkdir -p "${HOME}/.local/share/applications" "${HOME}/.local/share/icons/hicolor/256x256/apps"
        ICON_SRC="${ROOT_DIR}/nexus-sonda.png"; [ -f "$ICON_SRC" ] || ICON_SRC="${ROOT_DIR}/share/icons/nexus-sonda-icon.png"; cp -f "$ICON_SRC" "${HOME}/.local/share/icons/hicolor/256x256/apps/nexus-sonda.png"
        printf "[Desktop Entry]\nType=Application\nName=Nexus Sonda\nComment=PSBBN Disk & Diagnostics Tool\nExec=\"%s\"\nIcon=nexus-sonda\nCategories=Utility;System;\nTerminal=false\nStartupWMClass=nexus-sonda\n" "$TARGET" > "${HOME}/.local/share/applications/nexus-sonda.desktop"
        update-desktop-database "${HOME}/.local/share/applications" 2>/dev/null || true
        echo "[OK] Lanzador instalado en menú de aplicaciones apuntando a: $TARGET" ;;
    *) echo "Usage: nexus-sonda [--gui] [--inspect <img|dev>] [--flash --img file.img --dev /dev/sdX --confirm] [--update ...] [--fix-checksum ...] [--json|--plain]" >&2; exit 1 ;;
esac
