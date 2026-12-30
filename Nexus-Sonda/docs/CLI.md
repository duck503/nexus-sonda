# Nexus Sonda — CLI Reference

Headless operation, scripting and CI usage of `nexus-sonda` on **Linux** and **Windows 11**.
For embedding the backend in your own frontend, see the [Developer & Integrator Guide](DEVELOPERS.md).
For Windows-specific safety rules and the hardware-free test bench, see [WINDOWS.md](WINDOWS.md).

| | |
| :--- | :--- |
| **Entry point** | `bin/nexus-sonda` (Linux/AppImage) · `bin/nexus-sonda.py` · `nexus-sonda.exe` (Windows, GUI build) · `nexus-sonda-cli.exe` (Windows, console build: use it from terminals and scripts) |
| **Machine output** | `--json` (Contract **v2**, `"schema_version": 2`) · `--plain` (`KEY=value`) · `--human` (default) |
| **Safety switches** | `--dry-run` (zero writes) · `--confirm` (mandatory for any write) |
| **Platform status** | Linux: stable · Windows 11: **experimental** (see [WINDOWS.md](WINDOWS.md)) |

> Conventions used below: `$` is a normal-user shell on Linux, `#` a root shell, `PS>` an **elevated** PowerShell.
> `/dev/sdX` and `\\.\PhysicalDriveN` are placeholders — **always** confirm the target with `--list-disks` first.

---

## 1. Command overview

```text
nexus-sonda [--gui]                                   Graphical interface (default with no arguments and no TTY)
nexus-sonda --list-disks [--include-system] [--json]  Enumerate eligible physical drives
nexus-sonda --detect <image|device> [--json|--plain]  Fast layout / profile detection (read-only)
nexus-sonda --flash-clean   --img F --dev D ...       Clean flash + expand Partition 3 + exFAT format
nexus-sonda --update-sys    --img F --dev D ...       Non-destructive system update (keeps Partition 3 data)
nexus-sonda --fix-checksum  --dev D ...               Repair the APA header checksum only
nexus-sonda --lorri <image|device> [--reference F]    Look at a hybrid Nexus drive; repairs a zeroed header only with --confirm-name D (experimental)
nexus-sonda --diag D [--bench-mib N] [--out F]        Read-only diagnostic report (JSON, no serial numbers) for hardware reports
nexus-sonda --launch-definitive                       Clone/update and run PSBBN Definitive (Linux only)
nexus-sonda --version | --help
```

Aliases kept for compatibility: `--flash`, `--flash-nexus`, `--flash-custom` → `--flash-clean`;
`--update`, `--update-nexus`, `--update-custom` → `--update-sys`; `--fix-nexus`, `--fix-definitive` → `--fix-checksum`
(the alias also pre-selects the profile).

### Options

| Option | Applies to | Description |
| :--- | :--- | :--- |
| `--img <file>` | flash, update | Source image: `.img`, `.img.xz`, `.zip`, `.tar.gz`, `.7z` (exactly one image per archive) |
| `--dev <device>` | all writes | **Whole disk** (`/dev/sdX`, `/dev/nvme0n1`, `\\.\PhysicalDriveN`). Partitions are rejected |
| `--profile <p>` | flash, update, fix | `auto` (default) · `nexus` · `definitive` · `custom` |
| `--tpl <file>` | `--profile custom` | exFAT directory template (`.json` or `.bin`); takes precedence over the folders of an integrated image |
| `--verify <mode>` | flash, update | `strict` (default, full SHA-256 read-back) · `fast` (head + tail windows; a pure APA `.zip` is streamed, so its tail window is not compared: use `strict` when that matters) |
| `--dry-run` | all | Validate everything, write nothing, and say what would be written (in `--json`: `destroys_existing_data`, `will_write_bytes`, `partition3_untouched`, `image_bytes`; in the terminal: a short explanation) |
| `--confirm` | all writes | Required in non-interactive mode; without it the tool exits `2` |
| `--json` / `--plain` / `--human` | all | Output format (`--plain` also accepts `-q`, `--quiet`) |
| `--include-system` | `--list-disks` | Also list OS-protected drives (never writable) |

Compressed images behave the same from the command line and from the GUI. A pure APA `.zip` is streamed (nothing is extracted); a pure APA `.xz`, `.tar.gz` or `.7z` is extracted like any of them. A **hybrid** image (APA + exFAT) in `.zip`, `.xz`, `.tar.gz` or `.7z` is first extracted to a temporary file next to the archive (or in `SONDA_TMPDIR`; it needs the free space of the extracted image, `exit 3 insufficient_temp_space` otherwise), flashed from there and removed afterwards. In `--dry-run` nothing is extracted. For a hybrid `.zip` the size checks below run **before** extracting; for `.xz`, `.tar.gz` and `.7z` they run after (the extracted size is not known before).

Before a clean flash of a hybrid image, the engine also checks that Partition 3 fits: with the same function that will later expand it, it verifies that the drive holds the image **plus at least 20 MiB** for the exFAT volume. If not, it exits with code 3 and `error_code` `target_too_small_for_part3:need_<bytes>_dev_<bytes>` (the minimum size in bytes and the size of the drive); nothing has been written. The minimum depends on the image: it is the end of the image's system area plus 20 MiB, so a larger image needs a larger drive. In `--dry-run` this check also runs, except for `.xz`, `.tar.gz` and `.7z`, which a dry-run does not extract.

Before a clean flash opens the drive, the engine reads the profile and the `--tpl` template. If either is missing (template) or damaged, it exits with code 3 and `error_code` `profile_unreadable:<name>`, `template_not_found:<file>` or `template_unreadable:<file>`; nothing has been written.

---

## 2. Step-by-step workflow

### Step 1 — Discover and inspect (read-only, zero risk)

```bash
# Linux
./bin/nexus-sonda --list-disks --json
./bin/nexus-sonda --detect sample.img.xz
python3 ./lib/iris.py --inspect --json sample.zip        # full MBR/APA/exFAT structure
```

```powershell
# Windows 11 (elevated PowerShell)
PS> .\nexus-sonda-cli.exe --list-disks --json
PS> .\nexus-sonda-cli.exe --detect .\sample.img.xz
```

> `nexus-sonda.exe` is the windowed (GUI) build: started from a terminal it prints nothing unless its output is redirected. `nexus-sonda-cli.exe` is the same program attached to the console; use it for interactive work and scripts.

`--detect`/`--inspect` report `architecture` (`HYBRID_APA_EXFAT` or `PURE_APA_NATIVE`), `profile`, and, for hybrid images,
`part3_present`, `part3_has_data`, `part3_has_folders`, `part3_label`. Scripts should **warn or back up user files** when `part3_has_data` is true
before running `--flash-clean`, which formats Partition 3. `part3_has_folders` (added in 0.5.0-rc3) is true when the exFAT index contains at least one
folder (the volume label, loose files and hidden/system folders do not count): it is the signal that an image brings its own folder layout. Inside compressed images (`.zip`, `.xz`, `.7z`, `.tar.gz`) Iris only sees the first sector (enough to tell pure APA from hybrid), so these fields stay false;
the GUI decompresses hybrid archives to a temporary file and runs Iris again on the extracted `.img`.

### Step 2 — Dry run (zero writes)

Runs the whole validation pipeline — device exists and is a whole disk, not write-protected, logical sector size `512`,
OS-drive protection, bus safety (Windows), capacity, profile match, partition geometry — without unmounting or writing:

```bash
sudo ./bin/nexus-sonda --flash-clean --img sample.img --dev /dev/sdX --verify fast   --dry-run --json
sudo ./bin/nexus-sonda --update-sys  --img sample.img --dev /dev/sdX --verify strict --dry-run --json
```

```powershell
PS> .\nexus-sonda-cli.exe --flash-clean --img .\sample.img --dev \\.\PhysicalDrive3 --verify fast --dry-run --json
```

### Step 3 — Execute (`--confirm`)

> **Warning.** Raw disk operations erase data and require `sudo`/Administrator. On Windows the CLI re-launches itself through UAC.
> Test first on a virtual disk (see [WINDOWS.md](WINDOWS.md)); never use the only copy of your data as a test target.

```bash
# A. Clean flash, fast verification (head + tail windows)
sudo ./bin/nexus-sonda --flash-clean --img sample.img --dev /dev/sdX --verify fast --confirm

# B. Clean flash, strict full SHA-256 read-back (default), machine-readable
sudo ./bin/nexus-sonda --flash-clean --img sample.img --dev /dev/sdX --verify strict --confirm --json

# C. Non-destructive system update (preserves Partition 3 exFAT user data)
sudo ./bin/nexus-sonda --update-sys --img sample.img --dev /dev/sdX --verify fast --confirm

# D. Custom exFAT directory layout
sudo ./bin/nexus-sonda --flash-clean --profile custom --tpl share/profiles/nexus.json \
     --img sample.img --dev /dev/sdX --confirm

# E. Repair the APA header checksum only
sudo ./bin/nexus-sonda --fix-checksum --dev /dev/sdX --confirm
```

### Step 4 — A drive whose header was lost (`--lorri`, experimental)

A drive that disappeared in the middle of an update (typically on Windows) can be left with the first 4096 bytes zeroed, so it shows as `UNKNOWN OR NON APA` although Partition 3 is intact. `--lorri` looks at a **hybrid Nexus** drive and repairs only that case. It never opens a system disk, a partition or a read-only disk, and without `--confirm-name` it writes nothing.

```bash
# 1. Look only (read-only; an image file works too)
sudo ./bin/nexus-sonda --lorri /dev/sdX --json
# 2. Check that the header can be rebuilt from the image you flashed (still writes nothing)
sudo ./bin/nexus-sonda --lorri /dev/sdX --reference nexus.img
# 3. Repair: type the exact device name again; a dated copy of the 4096 bytes is saved first
sudo ./bin/nexus-sonda --lorri /dev/sdX --reference nexus.img --confirm-name /dev/sdX --backup-dir ~/lorri-backups
```

```powershell
PS> .\nexus-sonda-cli.exe --lorri \\.\PhysicalDrive3 --reference .\nexus.img --confirm-name \\.\PhysicalDrive3 --backup-dir C:\lorri-backups
```

`state` is one of `ok` (healthy Nexus header, nothing to do), `not_for_lorri` (a header that is not zero, e.g. another edition or a wrong checksum alone, which is `--fix-checksum`), `unrepairable` (it cannot be repaired safely; `reason` says why), `needs_reference`, `needs_confirmation`, `repaired` or `verification_failed` (the original head is in the backup). Exit codes: `0` for every state above, `3` refused, `6` safety block (system disk, unsafe bus, image with `--confirm-name`). After `repaired`, run `--update-sys` again to complete the system region. Without `--backup-dir` the copy goes to `~/nexus-sonda-lorri`, which is root's home under `sudo`, so pass the option. Validated on virtual disks on Windows and on a real microSD on Linux; not yet on a physical drive on Windows.

---

## 3. Output formats

### `--json` (Contract v2)

Progress goes to **stderr**, the single final object to **stdout** (see the [Developer Guide](DEVELOPERS.md#3-json-v2-schema--progress-stream) for all fields).

```json
{"schema_version": 2, "status": "ok", "action": "flash-clean", "profile": "nexus",
 "device": "/dev/sdX", "part3": "/dev/sdX3", "checksum": "…", "verify_mode": "strict",
 "image_sha256": "…64 hex…", "disk_sha256": "…64 hex…", "folders_source": "profile"}
```

`folders_source` (added in 0.5.0-rc3) tells where the exFAT folder layout came from: `template` (`--tpl`), `image` (an integrated image whose own exFAT already contains folders) or `profile` (the built-in layout). An integrated image is an APA image whose MBR places Partition 3 inside the image; its folders and sub-folders (not its files) are read from the verified written copy, before the volume is re-created at full size.

```json
{"schema_version": 2, "status": "error", "code": 3,
 "error_code": "target_too_small:…", "message": "Target drive is smaller than the source image (…)."}
```

### `--plain`

Stable `KEY=value` lines, one per field (`STATUS=ok`, `ACTION=…`, `PROFILE=…`, `DEVICE=…`, `CHECKSUM=…`, `VERIFY_MODE=…`, `IMAGE_SHA256=…`) — convenient for `eval`-free parsing in shell.

---

## 4. Exit codes

| Code | Meaning | Typical `error_code` values |
| :---: | :--- | :--- |
| **0** | Success (or dry-run passed) | — |
| **1** | Target not found (`iris.py` only) | `not_found` |
| **2** | CLI misuse | `unknown_arg`, `missing_action`, `invalid_verify_mode`, `confirmation_required_use_--confirm` |
| **3** | Validation / geometry | `image_not_found`, `unknown_or_non_apa_image`, `profile_mismatch`, `target_too_small`, `target_too_small_for_part3`, `unsupported_sector_size`, `update_requires_hybrid_apa_exfat`, `part3_missing`, `part3_not_exfat`, `geom_mismatch`, `image_shorter_than_system_region` |
| **4** | I/O or verification | `dd_write_failed`, `verify_read_failed:<detail>` (the read-back itself failed), `verification_failed`, `final_audit_failed:<problems>`, `dd_update_or_verify_failed:<type>:<detail>`; detail may carry `head_off_…`, `tail_off_…`, `off_<byte>_of_<total>`, `image_truncated:wrote_X_of_Y`, `win32_device_lost`, `win32_write_failed:…:err=<code>` |
| **5** | Partition / format | `sfdisk_expand_failed`, `sfdisk_p3_failed`, `mkfs_exfat_failed` |
| **6** | Safety block | `device_read_only`, `umount_busy`, `device_busy`, `root_required`, OS drive, unsafe bus, busy volume |

Always branch on the numeric `code` first and treat `error_code` as `<identifier>[:<detail>]`; the detail part is diagnostic and may grow.

---

## 5. Environment variables & settings

| Name | Where | Effect |
| :--- | :--- | :--- |
| `SONDA_XFER_KIB` | environment | Windows only, experimental: KiB per `WriteFile` (16-512, default 64). Raise only on a sacrificial drive; large writes were the original cause of bridge disconnects |
| `SONDA_VERIFY_REOPEN` | environment | `1` re-compares image vs medium through a fresh handle after writing (default `0`) |
| `SONDA_FINAL_CHECK` | environment | `0` disables the final read-back audit (default `1`) |
| `SONDA_TMPDIR` | environment | Directory for temporary extraction of compressed images (default: next to the source image) |
| `SONDA_FLUSH_MIB` | environment | Windows raw writes: flush interval in MiB (default `8`, range `1–64`). Lower it (e.g. `2`) for fragile USB bridges |
| `SONDA_DEF_DIR` | environment | Directory used by `--launch-definitive` (Linux) |
| `DPI_FACTOR` | `settings.conf` | GUI on Windows: `auto` (default), `off`, or a number such as `1.25` |
| `LANG`, `THEME`, `UI_SCALE`, `AUTO_UPDATE_CHECK` | `settings.conf` | GUI preferences. Linux: `~/.config/nexus-sonda/`; Windows: `%APPDATA%\nexus-sonda\`; portable mode: `sonda-portable-data/config/` |

---

## 6. Standalone modules (`lib/`)

| Module | Use | Example |
| :--- | :--- | :--- |
| `iris.py` | Read-only inspector; checksum repair | `python3 lib/iris.py --detect --json sample.img` |
| `goldendisk.py` | Flash / update / fix orchestration | `python3 lib/goldendisk.py --flash-clean --img … --dev … --confirm --json` |
| `dtr.py` | Bounded 8 MiB streaming writer and verifier (legacy contract v1). Sub-commands: `write`, `verify`, `geom` | `python3 lib/dtr.py verify --img sample.img --dev /dev/sdX --bytes 67108864 --mode fast` |
| `lorri.py` | Looks at a hybrid Nexus drive; repairs a zeroed header (same as `--lorri`) | `python3 lib/lorri.py /dev/sdX --json` |
| `apacheck.py` | Read-only: could small APA partitions be fixed without losing data? (nothing is written) | `python3 lib/apacheck.py sample.img --json` |
| `fetch_release.py` | Resolve official release assets (positional modes, no `--help`) | `python3 lib/fetch_release.py --list-assets <owner/repo> .img.xz,.zip` |
| `notrash.sh` | Remove hidden `.Trash-*` folders (*Games Unavailable* fix) | `lib/notrash.sh` |

---

## 7. Scripting examples

**Bash — fail-safe wrapper** (abort on any non-zero code, show the structured error):

```bash
#!/usr/bin/env bash
set -euo pipefail
dev="$1"; img="$2"
out=$(sudo ./bin/nexus-sonda --flash-clean --img "$img" --dev "$dev" --verify strict --dry-run --json) \
  || { echo "dry-run failed: $out" >&2; exit 1; }
read -rp "Type YES to flash $dev: " ans; [ "$ans" = YES ] || exit 1
sudo ./bin/nexus-sonda --flash-clean --img "$img" --dev "$dev" --verify strict --confirm --json
```

**PowerShell — progress and result:**

```powershell
$p = Start-Process .\nexus-sonda.exe -ArgumentList '--flash-clean','--img','.\sample.img','--dev','\\.\PhysicalDrive3','--confirm','--json' `
     -RedirectStandardOutput out.json -RedirectStandardError err.log -Wait -PassThru -Verb RunAs
$r = Get-Content out.json | ConvertFrom-Json
if ($p.ExitCode -ne 0) { "failed: code=$($r.code) $($r.error_code)" }
```

With `--verify strict` the engine also prints `VERIFY_PROGRESS:<pct>%|<done>/<total> MB` while it reads the drive back (a different prefix from the write progress, so existing parsers keep working). `--verify fast` prints none.

**Python — parse the progress stream** (`PROGRESS:<pct>%|<done>/<total> MB` — `dtr.py` may print a space after `%|` — and `STEP:<name>`):

```python
import json, subprocess, sys
cmd = [sys.executable, "lib/goldendisk.py", "--flash-clean", "--img", "sample.img",
       "--dev", "/dev/sdX", "--confirm", "--json"]
p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
for line in p.stderr:
    if line.startswith("PROGRESS:"):
        pct = int(line[9:].split("%")[0]); print("\r%3d%%" % pct, end="")
    elif line.startswith("STEP:"):
        print("\n", line.strip())
result = json.loads(p.stdout.read()); print(result, "exit", p.wait())
```
