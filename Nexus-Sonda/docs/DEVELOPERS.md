# Nexus Sonda — Developer & Integrator Guide (Contract v2)

Nexus Sonda ships a cross-platform (Linux & Windows 11), non-interactive backend that third-party frontends, launchers and
installers can invoke **without re-implementing** MBR/APA logic, exFAT formatting, sector-aligned I/O or OS-drive safety checks.

* Machine-readable output follows **Contract v2** (`"schema_version": 2`).
* `lib/dtr.py` keeps its **v1** output for backward compatibility.
* The contract is additive: new fields may appear; existing fields, exit codes and progress line prefixes do not change within a major contract version.
* Windows support is **experimental**; the contract is identical on both platforms. See [WINDOWS.md](WINDOWS.md).

---

## 1. Architecture

```text
bin/nexus-sonda(.py)  ─►  lib/goldendisk.py  ─►  lib/iris.py      (read-only inspection, APA checksum)
        │                        │            └►  lib/ssr/        (raw I/O, MBR, exFAT, platform safety)
        │                        └────────────►  lib/dtr.py       (bounded streaming write + SHA-256 verify)
        └─► gui/ (Tkinter)  — a client of the same CLI/API, no private backend
```

| Module | Role | Interface |
| :--- | :--- | :--- |
| `bin/nexus-sonda.py` | Unified entry point; routes discovery, diagnostics and write actions; elevates (sudo / UAC) | CLI |
| `lib/goldendisk.py` | Pre-flight safety, Partition 3 expansion, exFAT format, profile layouts, APA finalization | CLI |
| `lib/iris.py` | Read-only MBR/APA/exFAT inspector; APA checksum validation and repair | Python API + CLI |
| `lib/dtr.py` | Bounded `8 MiB` streaming writer/verifier (`write`, `verify`, `geom`) | Python API + CLI (v1) |
| `lib/ssr/rawdev.py` | Sector-aligned raw device: `PosixRawDevice`, `Win32RawDevice` | Python API |
| `lib/ssr/platform_posix.py`, `platform_win.py` | OS-drive protection, bus-safety checks, volume lock/dismount, I/O priority | Python API |
| `lib/ssr/mbr.py`, `exfat.py`, `disks.py` | MBR editing, exFAT formatter, drive enumeration | Python API |

All of `lib/ssr/` is MIT-licensed and importable on its own.

---

## 2. Integration workflow

Third-party frontends (Python, Node/Electron, C#, C++, shell) should follow three stages. **Never skip stage 2.**

```text
  1. DISCOVER   --list-disks, --detect / --inspect        read-only
  2. SIMULATE   same command + --dry-run                   zero writes
  3. EXECUTE    same command + --confirm  (+ --json)       destructive
```

### Stage 1 — Discovery (read-only)

```bash
nexus-sonda --list-disks --json
nexus-sonda --detect sample.zip --json
```

`--list-disks` hides OS drives; `--include-system` only *displays* them, they stay non-writable. On Windows every write action additionally probes the drive's bus and refuses unsafe ones (exit `6`; `unsafe_bus_type:<n>`, `unsafe_fixed_scsi_bus:1`, `bus_query_failed:<winerr>`).
Each entry carries `path`, `size_bytes`, `size_human`, `model`, `transport`, `removable`, `is_system`.

### Stage 2 — Pre-flight (`--dry-run`)

Validates the device (whole disk, writable, `512`-byte logical sectors), OS protection, bus safety, capacity, profile and geometry.

```bash
nexus-sonda --flash-clean --img sample.zip --dev /dev/sdX --verify fast --dry-run --json
```

On success the object has `"dry_run": true` and the fields the real run would report (`action`, `profile`, `device`, `verify_mode`, `architecture`).

### Stage 3 — Execution

```bash
nexus-sonda --flash-clean --img sample.img --dev /dev/sdX --verify strict --confirm --json
nexus-sonda --update-sys  --img sample.img --dev /dev/sdX --verify fast   --confirm --json
nexus-sonda --flash-clean --profile custom --tpl share/profiles/nexus.json --img sample.img --dev /dev/sdX --confirm --json
```

On Windows replace `/dev/sdX` with `\\.\PhysicalDriveN`; the executable elevates itself through UAC.

---

## 3. JSON v2 schema & progress stream

With `--json`, **progress is line-oriented on `stderr`** and **exactly one JSON object is printed on `stdout`** at the end.

### `stderr` protocol

| Line | Meaning |
| :--- | :--- |
| `STEP:EXTRACT_IMG` | Decompressing the source image |
| `PROGRESS:<pct>%\|<done>/<total> MB` | Write progress (integer percent) |
| `VERIFY_PROGRESS:<pct>%\|<done>/<total> MB` | Progress of the full read-back, only with `--verify strict` (integer percent, at most 101 lines, first `0%`, last `100%`). A separate prefix on purpose: `PROGRESS:` always means writing. Added in 0.6; ignore unknown prefixes |
| `VERIFYING_HASH` | Read-back verification started |
| `STEP:EXPAND_FORMAT` | Expanding Partition 3 and formatting exFAT |
| `IO_EVENT:retry:<read\|write\|flush>:err=<winerr>:...` / `IO_EVENT:stall:<kind>:<secs>s:...` | Diagnostic lines (Windows): a transient I/O error was retried, or one operation took 1 s or more. At most 40 per run; ignore unknown lines |
| `IO_EVENT:slow_chunk:off_mib=<n>:total=<s>:src_read=<s>:hash=<s>:write=<s>:slowest_call=<s>` | One 8 MiB window of the write loop took 1 s or more; shows whether the time went into reading the source image, hashing or writing to the device (all platforms; at most 40 `IO_EVENT` lines per run) |
| `STEP:VERIFY_REOPEN` | Optional second verification through a fresh handle (`SONDA_VERIFY_REOPEN=1`; ignore unknown `STEP:` values) |
| `STEP:FINAL_AUDIT` | Final read-only audit of the written drive (added in 0.6; see the contract rule below) |
| `STEP:IMAGE_LAYOUT:<n>` | An integrated image carried its own folder layout (`<n>` folders); it is used instead of the profile layout (0.5.0-rc3; ignore unknown `STEP:` values) |
| `STEP:FOLDERS_APA` | Creating folders and finalizing the APA header |
| `STEP:VERIFY_DL`, `STEP:EXTRACT_DL` | Release download phases (`fetch_release.py`) |

Parsers must **ignore unknown lines**. Do not parse human-mode text.

**Contract rule (v2, additive changes):** new `STEP:` tokens, new JSON fields and new `<identifier>` values inside `error_code` may be added in any minor release without changing `schema_version`. Existing tokens, fields, exit codes and meanings never change within v2. A consumer must therefore ignore unknown `STEP:` lines and unknown JSON fields, and branch on the numeric exit code first.

### `stdout` — success (exit `0`)

| Field | Type | Notes |
| :--- | :--- | :--- |
| `schema_version` | int | `2` |
| `status` | string | `"ok"` |
| `action` | string | `flash-clean`, `update-sys`, `fix-checksum` |
| `profile` | string | `nexus`, `definitive`, `custom` |
| `device` | string | Target whole disk |
| `layout` | string | `"pure_apa"` for pure-APA images (flash only) |
| `part3` | string | Partition 3 node when applicable (on Windows: the physical drive) |
| `checksum` | string | Finalized APA header checksum (hex) |
| `verify_mode` | string | `fast` or `strict` |
| `image_sha256` | string | SHA-256 of the source image stream |
| `disk_sha256` | string | `"fast_verified"` or the full digest in `strict` mode |
| `dry_run` | bool | Present and `true` for simulations |
| `destroys_existing_data` | bool | Simulations only. `false` for `update-sys`, `true` for `flash-clean` |
| `will_write_bytes` | int | Simulated `update-sys` only: bytes of the system area that would be written (never Partition 3) |
| `partition3_untouched` | bool | Simulated `update-sys` only: always `true` |
| `partition3_start_sector`, `partition3_sectors` | int | Simulated `update-sys` only: where the drive's Partition 3 is |
| `image_bytes` | int | Simulated `flash-clean` only: size of the image that would be written |

### `stdout` — error (exit ≠ 0)

```json
{"schema_version": 2, "status": "error", "code": 4,
 "error_code": "dd_update_or_verify_failed:RuntimeError:verification_failed:off_43003904_of_67108864",
 "message": "System region write or SHA-256 verification failed."}
```

* `code` — integer exit code. Branch on this first.
* `error_code` — `<identifier>[:<detail>]`. The identifier is stable; the detail is diagnostic.
* `message` — human-readable, **not** a stable API.

### Exit codes

| Code | Category | Typical causes |
| :---: | :--- | :--- |
| `0` | Success | Operation or `--dry-run` completed |
| `1` | Not found | `iris.py`: target does not exist |
| `2` | CLI / confirmation | Unknown flag, bad `--verify`, missing action, missing `--confirm` |
| `3` | Validation / geometry | Image missing, non-APA header, multi-file archive, profile mismatch, target too small, geometry mismatch, image shorter than the system region |
| `4` | I/O / verification | Write error, mismatch in `strict`/`fast`, truncated image, device lost during write |
| `5` | Partition / format | Partition 3 expansion or exFAT formatting failure |
| `6` | Safety block | Active OS drive, unsafe bus, read-only media, busy volume, missing privileges |

### Diagnostic details you may see in `error_code` (exit `4`)

| Detail | Meaning |
| :--- | :--- |
| `head_off_<n>` / `tail_off_<n>` | `fast` verification found a mismatch at byte offset `n` in the head/tail window |
| `off_<n>_of_<total>` | `strict` verification: first mismatching byte offset |
| `short_read_off_<n>` | Disk returned fewer bytes than requested during verification |
| `image_truncated:wrote_<x>_of_<y>` | Source stream ended before the expected byte count |
| `win32_write_failed:<w>/<n>:off=<o>:err=<winerr>` | Windows write failed at offset `o` with Win32 error `winerr` |
| `win32_device_lost:off=<o>:err=<winerr>` | Device stopped responding after a transient error; the write was aborted |

A device-lost/`1167` abort deliberately **does not** seal Sector 0, so a half-written disk is not mistaken for a bootable one.

---

## 4. Python API

Add `lib/` to `sys.path`:

```python
import sys; sys.path.insert(0, "lib")
import iris, ssr

for d in ssr.list_physical_disks(include_system=False):
    print(d["path"], d["size_human"], d["transport"])

info = iris.inspect_target("sample.img.xz")           # read-only
print(info["architecture"], info["profile"], info.get("part3_has_data"))
```

Raw device (sector-aligned, bounded `8 MiB` buffer):

```python
from ssr.rawdev import open_raw_device

with open_raw_device("/dev/sdX", write=False) as dev:     # \\.\PhysicalDriveN on Windows
    first = dev.read_at(0, 512)
```

Rules for callers that write through `rawdev` directly:
* offsets and lengths are multiples of `512`; one call ≤ `8 MiB`;
* on Windows, write calls are split into `64 KiB` transfers, flushed every `SONDA_FLUSH_MIB` MiB (default `8`);
* only transient Win32 errors (`21`, `121`, `1110`, `1117`) are retried (delays `0.35 s`, `1 s`, `2.5 s`, re-seeking to the absolute offset); `1167`/`55` and unknown errors abort immediately;
* Sector 0 is written **last**, at close, and only if no write failed. For a full flash an aborted run leaves the header zeroed (non-bootable). `--update-sys` opens the device with `keep_head=True` and calls `mark_complete()` when it finishes: if it does not complete, the **original** header is written back instead, so the partition table and the data in Partition 3 survive an interruption.

---

## 5. Declarative distribution profiles

Add a PSBBN distribution without touching core code: place `share/profiles/<id>.json` with `id`, `title`, `repo`, `editions`,
and `data_partition` (`label`, `cluster_bytes`, `folders`). Optional post-flash hooks live in `share/profiles/hooks/` and are
path-validated (`invalid_hook_path` is returned for anything outside it).

---

## 6. Testing without hardware

```bash
python3 -m pytest -q tests          # engine, i18n consistency, Win32 raw-I/O simulation
```

* `tests/test_engine.py` — `dtr.py`, `iris.py`, `goldendisk.py` safety gates on dummy images.
* `tests/test_rawdev_win32_sim.py` — `Win32RawDevice` against an in-memory fake `kernel32` (fragmentation, flush cadence, retry policy, `1167` abort, Sector 0 behaviour). Runs on Linux.
* `tests/test_exfat_tree.py` — the exFAT folder reader (FAT chains, multi-cluster directories, large volumes), the Iris folder signal and the GUI decision for hybrid images.
* `tests/test_rex.py`, `tests/test_rex_windows.py` — REX (see section 8); need `exfatprogs` (`mkfs.exfat`, `fsck.exfat`) for the image tests and skip them without it. The second file simulates on Linux what changes on Windows (aligned raw reads, no `os.pread`, administrator, no unmount).
* `tests/test_min_python_syntax.py`, `tests/test_tab_busy.py` — the sources must run on the minimum Python we declare (3.10 and later; the binaries ship 3.12) and on the newest one: no f-strings that only 3.12 accepts, and the tabs must not trust attributes that Tk itself defines (Python 3.13 added `busy` to every widget). Running the GUI from source needs Python 3.10+ with Tk (`python3-tk`).
* `tests/test_lorri.py` — `lorri` (`lib/lorri.py`): system-disk guard, read-only by default, zero-header repair on sparse disk files.
* `tests/test_no_inheritance.py` — guard: the flash never reads the old volume of the target drive for its label or folders.
* `tests/test_i18n.py` — identical keys and placeholders in `en/es/pt`, every `tr()` key defined.
* `testkit/linux/probar_linux.sh` — **Linux only, real media**: the same kind of guided test (menu: flash test, extra tests, pause study, GUI audit). It never offers a system disk and asks for the disk name before writing. Not part of the automatic suite.
* `testkit/windows/probar_windows.ps1` — **Windows only, real media**: guided hardware test (offers only USB/SD disks, never the system disk, and requires typing `ERASE <n>`). Not part of the automatic suite; see [docs/TESTING.md](TESTING.md). For development without physical media use a **VHD** created with `diskpart` ([docs/WINDOWS.md](WINDOWS.md) §4).

### Comparing with another PS2 tool (optional, Linux)

`apa_chain.py` (a developer helper that may live outside the repository) lists the APA chain of a disk or image and names the strict rule it breaks
(`strict_rules`). If you want to compare its verdict with `hdl_dump`, build that tool yourself (it is not part of Nexus Sonda; see
`share/licenses/THIRD_PARTY_NOTICES.md`): `make RELEASE=yes` in its repository needs no PS2SDK, and `sudo ./hdl_dump toc /dev/sdX` is read-only (for an
image, use `sudo losetup -f --show image.img` first). It answers *APA partition is broken* (exit code 107) when a checksum, a size, a start or a link is wrong.

> Policy: development tests on Windows run on a `.vhd`, never on a physical card or disk. A passing simulation does **not** prove behaviour with a given USB bridge.

### How much to re-test after a change

The **core** is everything on the write path: `lib/goldendisk.py`, `lib/iris.py` (the flash calls it as a subprocess to fix the checksum), `lib/ssr/*`, `lib/dtr.py`, `lib/exfat.py`, `lib/mbr.py`. Before changing a shared module, search for **who calls it**: a small change can affect more than it seems.

| Level | What changed | What to run |
|-------|--------------|-------------|
| 1 | Documentation, tests, loose texts | CI only |
| 2 | GUI, packaging (`.spec`, `hiddenimports`), build environment (Wine, PyInstaller, Python) | Build, then `--version`, `--dry-run`, open the GUI and one flash and one update on a VHD |
| 3 | **Any** change in the core, even one line | The complete VHD matrix (flash, fix-checksum, update `fast` and `strict`) |
| 4 | Behaviour of the write path (head handling, how the disk is opened, write order) | Full hardware validation, as for 0.5.0 |

Before any release, test the whole GUI and the normal functions by hand, whatever the level.

---

## 7. Compatibility policy

| Surface | Stability |
| :--- | :--- |
| CLI flags, exit codes, JSON v2 fields, `STEP:`/`PROGRESS:` prefixes | Stable within Contract v2 |
| `error_code` identifiers (before the first `:`) | Stable; new ones may be added |
| `error_code` details, `message`, human-mode output | Not stable |
| `lib/ssr` Python API | Semver-minor additive; internal helpers start with `_` |
| Windows write path | **Experimental** until promoted (see CHANGELOG) |

---

## 8. Building an integrated image with REX (Linux and Windows)

An **integrated image** is an APA image whose own exFAT (Partition 3) sits inside the image and carries the folder layout you want on the
target drive. When Iris finds **at least one folder** in that exFAT, Nexus Sonda needs no JSON/BIN template and asks the user nothing: it
flashes the image and re-creates the volume with the same label and folders. A file does **not** count as a signal, and the volume label is
ignored. If the exFAT has no folders (empty or only files), the user is asked for the Nexus profile or a JSON/BIN template.

Precedence for the layout of the re-created volume: `--tpl` > the folders of the image > the built-in profile layout. Nothing is inherited from
the old volume of the target drive (neither folders nor label): flashing erases it, and the new volume has exactly the layout above. Files are never copied. The cluster size always comes from the profile.
`--detect` reports the signal as `part3_has_folders`; a flash reports where the layout came from as `folders_source`
(`template` / `image` / `profile`) and emits `STEP:IMAGE_LAYOUT:<n>` when the image supplied it.

**REX** (`devkit/rex.py`, in the source repository; it is not part of the executables, the AppImages or the portable zip) builds such an image from a drive or image that already has APA + an expanded exFAT with folders. It keeps the APA
region and the folders and trims the exFAT to the last cluster in use (a 50 GiB exFAT becomes about 2 MiB). Linux and Windows; it needs Python 3.10+
and, to double-check its output, `fsck.exfat` (`exfatprogs`; on Windows, where it does not exist, the internal check still runs and `fsck` is reported as `not_run`).

```bash
python3 devkit/rex.py                              # interactive: choose a drive, confirm, done (needs a terminal)
sudo python3 devkit/rex.py /dev/sdX --image my_image.img
python devkit\rex.py \\.\PhysicalDriveN --image my_image.img     # Windows, administrator terminal
python3 devkit/rex.py source.img --image my_image.img --blob layout.bin    # also a bare exFAT usable as --tpl
```

* **Safety.** The source is opened read-only; nothing is ever written to it. The output must be a regular file that does not exist yet, is
  written to `<output>.part` and renamed when finished, and may not live on the drive being read. A mounted source is refused.
* **Interactive mode** lists only non-system drives, checks with Iris that the drive is a hybrid APA + exFAT system, and, if any of its
  partitions is mounted, asks *"To continue, the selected drive must be unmounted. Unmount it now?"* before running a plain `umount` on those
  partitions (never forced, never other drives). Nothing is read until you confirm. When run with `sudo`, the output file is handed back to the
  user who ran `sudo`.
* **Windows' own folders.** `System Volume Information` and `$RECYCLE.BIN` at the root of the exFAT (what Windows leaves on a volume it has mounted) are never copied to the image; a folder with the same name deeper in the tree is kept.
* **Files.** By default only folders are kept; `--keep-files` keeps files too (capped by `--max-blob-mib`, default 512).
* **Checks.** REX verifies its own output (folders, bitmap, boot checksum) and runs `fsck.exfat -n` on it, then recalculates the APA checksum
  of the image for the detected profile.
* **Windows.** Run it with Python from an **administrator** terminal: `python devkit\rex.py` (interactive) or
  `python devkit\rex.py \\.\PhysicalDriveN --image my_image.img`. The drive is read through the same sector-aligned reader the flash uses, read-only;
  nothing is unmounted (the interactive mode only reminds you not to write to the drive meanwhile), and the output may not be on any volume of the drive being read.
  **What REX needs on Windows** (nothing to install with `pip`; it uses only the Python standard library):
  Python 3.10 or newer from python.org (it includes `ctypes` and `lzma`), and this minimum of the repository, keeping the folder layout:
  `devkit\rex.py`, `lib\iris.py` and the whole `lib\ssr\` folder. The rest of `lib\` (the flash engine, the GUI) is not needed. A test copies exactly that minimum
  and checks that REX starts.
  A regular image file works without administrator rights. The same source gives the same image on both systems (the tests compare their SHA-256).

Test the result before distributing it: `python3 lib/iris.py --detect --json my_image.img` must show `HYBRID_APA_EXFAT` and
`part3_has_folders: true`, and a flash on a sacrificial drive must end with the folders you expect.

