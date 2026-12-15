#!/bin/bash
set -euo pipefail

OUT="human"; DEV=""
while [ $# -gt 0 ]; do
    case "$1" in
        --json) OUT="json"; shift ;;
        --plain|-q|--quiet) OUT="plain"; shift ;;
        *) [ -z "$DEV" ] && DEV="$1"; shift ;;
    esac
done

[ -n "$DEV" ] && [ ! -b "$DEV" ] && [ -b "/dev/$DEV" ] && DEV="/dev/$DEV"
if [ -z "$DEV" ] || [ ! -b "$DEV" ]; then
    [ "$OUT" = "json" ] && printf '{"schema_version":1,"status":"blocked","code":6,"reason":"invalid_block_device","device":"%s"}\n' "$DEV" || echo "[BLOCKED] invalid_block_device: $DEV" >&2
    exit 6
fi

CHK=$(python3 -c '
import json, subprocess, sys
dev = sys.argv[1]
data = json.loads(subprocess.check_output(["lsblk", "-J", "-o", "PATH,TYPE,RO,MOUNTPOINTS"], text=True)).get("blockdevices", [])
def find_dev(nodes):
    for n in nodes:
        if n.get("path") == dev: return n
        f = find_dev(n.get("children", []))
        if f: return f
    return None
def walk(n):
    yield n
    for c in n.get("children", []): yield from walk(c)

tgt = find_dev(data)
if not tgt or tgt.get("type") != "disk": print("not_disk"); sys.exit(0)
if str(tgt.get("ro")) in ("1", "True", "true"): print("read_only"); sys.exit(0)

desc = list(walk(tgt))
desc_paths = {n.get("path") for n in desc if n.get("path")}
swaps = set()
try:
    out_sw = subprocess.check_output(["swapon", "--show", "--noheadings", "--raw", "--output=NAME"], text=True)
    swaps = {l.strip() for l in out_sw.splitlines() if l.strip()}
except Exception:
    pass
if desc_paths & swaps:
    print("active_swap:" + ",".join(sorted(desc_paths & swaps))); sys.exit(0)

for n in desc:
    mps = [m for m in (n.get("mountpoints") or []) if m]
    if any(m in ("/", "/boot", "/boot/efi", "/home", "/var", "/usr") or m == "[SWAP]" for m in mps):
        print("active_os_mount:" + ",".join(mps)); sys.exit(0)
print("OK")
' "$DEV")

if [ "$CHK" != "OK" ]; then
    [ "$OUT" = "json" ] && printf '{"schema_version":1,"status":"blocked","code":6,"reason":"%s","device":"%s"}\n' "$CHK" "$DEV" || echo "[BLOCKED] $CHK ($DEV)" >&2
    exit 6
fi

for p in $(lsblk -ln -o PATH,FSTYPE "$DEV" | tail -n +2 | awk '$2 ~ /^(ntfs|vfat|ext4|ext3|btrfs|xfs|apfs|hfsplus)$/ {print $1}'); do
    mnt=$(findmnt -rn -S "$p" -o TARGET 2>/dev/null || true); tmp=""
    if [ -z "$mnt" ]; then
        tmp=$(mktemp -d /tmp/osdet.XXXXXX)
        sudo -n mount -o ro "$p" "$tmp" </dev/null 2>/dev/null && mnt="$tmp" || { rmdir "$tmp" 2>/dev/null || true; tmp=""; }
    fi
    if [ -n "$mnt" ]; then
        os_tag=""
        [ -d "$mnt/Windows/System32" ] || [ -d "$mnt/EFI/Microsoft" ] && os_tag="windows"
        [ -f "$mnt/etc/os-release" ] || [ -d "$mnt/boot/grub" ] && os_tag="linux"
        [ -d "$mnt/System/Library/CoreServices" ] && os_tag="macos"
        [ -n "$tmp" ] && { sudo -n umount "$tmp" </dev/null 2>/dev/null || true; rmdir "$tmp" 2>/dev/null || true; }
        if [ -n "$os_tag" ]; then
            [ "$OUT" = "json" ] && printf '{"schema_version":1,"status":"blocked","code":6,"reason":"os_found_%s","partition":"%s"}\n' "$os_tag" "$p" || echo "[BLOCKED] OS ($os_tag) on $p" >&2
            exit 6
        fi
    fi
done

[ "$OUT" = "json" ] && printf '{"schema_version":1,"status":"safe","code":0,"device":"%s"}\n' "$DEV" || echo "[OK] Safe target: $DEV"
