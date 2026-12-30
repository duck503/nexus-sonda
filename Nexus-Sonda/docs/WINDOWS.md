# Nexus Sonda on Windows 11 — Status, Safety & Testing

> **Status: EXPERIMENTAL.** The Windows write path has been validated on real hardware (several USB adapters, three microSD cards, two mechanical HDDs and one SSD) as well as on virtual disks and in simulation, but **not** across the full range of USB/SD bridges and solid-state drives in the wild. Linux remains the reference platform for valuable drives.
> A write to the wrong or a failing device can destroy it. Read this page before the first write.

## 1. What works

| Capability                                           | Windows 11     | Notes                                        |
|:---------------------------------------------------- |:--------------:|:-------------------------------------------- |
| `--list-disks`, `--detect`, `--inspect`, `--dry-run` | ✅              | Read-only                                    |
| `--flash-clean`, `--update-sys`, `--fix-checksum`    | ⚠️ experimental | Needs Administrator; UAC prompt is automatic |
| GUI (Tkinter)                                        | ✅              | DPI-aware sizing (`DPI_FACTOR`)              |
| PSBBN Definitive launcher                            | ❌              | Linux only                                   |

## 2. Safety model

1. **Whole disks only** — `\\.\PhysicalDriveN`; partitions and volumes are rejected.
2. **OS-drive protection** — system/boot disks are never listed as targets and are blocked at write time (exit `6`).
3. **Bus probe** — writes are refused on buses that are not on the allow-list (exit `6`; `error_code` `unsafe_bus_type:<n>`, `unsafe_fixed_scsi_bus:1` or `bus_query_failed:<winerr>`).
4. **Volume lock & dismount** — every volume of the disk is locked and dismounted before raw writes; if a volume cannot be locked the operation aborts with `volume_lock_busy:<volume>:err=<winerr>` before anything is written.
5. **Bounded, fragmented I/O** — `64 KiB` transfers (USB bridges advertise small maximum transfer sizes), `FlushFileBuffers` every `8 MiB` (`SONDA_FLUSH_MIB`).
6. **Retry only what is safe** — transient errors (`21`, `121`, `1110`, `1117`, and `433` on reads only, as Linux retries a transient `EIO` read) are retried up to three times with back-off after checking that the device is still present; `1167` (cable/adapter disconnected), `55` and unknown errors **abort at once**.
7. **Sector 0 last** — the APA header is written at the very end and **only if every write succeeded**. An aborted flash leaves a non-bootable disk rather than a half-written bootable one. `--update-sys` is the exception: the drive already holds a valid table and data to keep, so if the update is interrupted or fails the **original** header is put back and Partition 3 stays reachable (the PSBBN system area is then only partly updated: do not use the drive until you run the update again, or flash it again if that is not possible).
8. **Read-back verification** — `--verify strict` (default) re-reads and hashes the whole written region; `fast` checks head and tail windows.

## 3. Known limitations

* **Rare, unexplained verification stop on one NVMe-to-USB adapter.** On 30 December 2026, one 1 TB NVMe-to-USB adapter stopped the full read-back (`--verify strict`) several times, with `win32_read_failed ... err=433` or `win32_device_lost` (the adapter dropped off the USB bus for a moment). It could not be reproduced later: the same and the previous builds passed repeatedly on the same adapter, blocked and unblocked, and four other drives never showed it. The cause is not known (adapter, port, cable, power or Windows state). For context: NVMe over USB is a minority setup for PS2 drives (the usual ones are IDE or SATA hard disks, SATA SSDs, and IDE-to-SD/microSD adapters, flashed through a SATA-USB adapter or a USB card reader), so this is not a blocking issue; a SATA SSD through a SATA-USB adapter and a UHS-II microSD reader, both tested the same day, never showed it. We want to understand it, and reports from other adapters (working or not) are welcome. It happened once more the same day, during a full-verification `--update-sys` (a read retry with `err=433` at 927 MiB, then `err=55`: the adapter was gone), and not again in the following runs (flashes and updates, strict and fast), nor on the microSD reader. The abort is safe: nothing is reported as verified and the drive is left without its first sectors (`--detect` shows `UNKNOWN_OR_NON_APA`). After a stopped **flash**, flash it again. After a stopped **update**, Partition 3 was not written (the update never touches it), so **do not flash clean at once**: first look at the drive read-only with `--lorri` (see `docs/CLI.md`); note that `lorri` has been validated on virtual disks and on a Linux microSD, not yet on a physical Windows drive. If it happens to you, try another USB port or cable and open a *Hardware report* with the `[WRITE-ERR]` line (or the last `IO_EVENT` lines) from the log.
* Windows cannot put removable media *offline*, so Sonda dismounts and locks volumes instead. Windows may play a disconnect sound or show a notification while the card is prepared — **do not unplug the adapter**.
* Some USB 3.0 ↔ SATA/SD bridges (UAS) reset under sustained writes. Symptoms: `exit 4` with `err=1167`, `121` or `1117`. Mitigations: use a USB 2.0 port or a different cable, close other programs using the drive, lower the flush interval (`set SONDA_FLUSH_MIB=2`).
* An error `1167` means Windows lost the device. Re-seat the adapter, run `--detect` and **re-flash from scratch**; never trust the partial result.
* Verification at a given byte offset (`off_<n>_of_<total>`, `head_off_…`, `tail_off_…`) points to the failing region and is the first thing to include in a bug report.

## 4. Zero-risk test bench (required before any hardware test)

Development tests **must not** use physical cards or disks. Use a virtual disk:

```powershell
PS> diskpart                                # elevated; then, inside diskpart:
DISKPART> create vdisk file=C:\test_sonda.vhd maximum=8192 type=expandable   # must be larger than the image
DISKPART> attach vdisk
DISKPART> exit
PS> .\nexus-sonda-cli.exe --list-disks --include-system --json     # identify the VHD's PhysicalDriveN
PS> .\nexus-sonda-cli.exe --flash-clean --img .\sample.img --dev \\.\PhysicalDrive<N> --verify strict --dry-run --json
PS> .\nexus-sonda-cli.exe --flash-clean --img .\sample.img --dev \\.\PhysicalDrive<N> --verify strict --confirm --json
PS> diskpart                                # when finished, inside diskpart:
DISKPART> select vdisk file=C:\test_sonda.vhd
DISKPART> detach vdisk
DISKPART> exit
PS> Remove-Item C:\test_sonda.vhd           # deletes the virtual disk
```

Only after the VHD run passes, repeat once on a **sacrificial** card/adapter you can afford to lose, and compare against the Linux result for the same image (`sha256` of the written region).

## 5. Promotion criteria (experimental → beta → stable)

Windows work continues in **v0.6.0 "LOI Protocol"**: `0.6.0-alpha.N` → `0.6.0-beta.N` → `0.6.0-rc.N` → `0.6.0`. v0.5.0 is the Linux-stable line; Windows builds are a **preview** — shipped with each release but not considered stable — until the Stable gate is met.

| Gate       | Requirement                                                                                                                                                                                      |
|:---------- |:------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| **Beta**   | VHD matrix passes (flash, update, fix-checksum; `fast` and `strict`); `pytest` green; one sacrificial-device run matches Linux byte-for-byte; no open data-loss issue                            |
| **Stable** | ≥ 3 distinct USB/SD bridge models reported OK via the *Hardware report* issue template; ≥ 2 minor releases without Windows data-loss reports; GUI verified at 100 %, 125 %, 150 %, 200 % scaling; release binaries signed (recommended) |

### Beta gate: status of `0.6.0-beta.1` (30 December 2026)

| Criterion | Result | Evidence |
|:--- |:--- |:--- |
| VHD matrix: flash, update, fix-checksum; `fast` and `strict` | Passed | Fixed VHDs of 8192 MB (refused: the drive cannot hold Partition 3) and 9192 MB (hybrid `.zip` flashed in `strict` and `fast`; update in `strict` and `fast` with a marker file in Partition 3 intact; `--fix-checksum` unchanged on a healthy header). APA checksum `0x02deabb4`, the same as a 9192 MB loop device on Linux. The graphical interface shows the minimum drive size (8.05 GiB) and writes nothing. |
| `pytest` green | Passed | 361 passed, 4 skipped (Linux) |
| One sacrificial-device run matches Linux byte-for-byte | Passed | 1 TB drive: image SHA-256 `3be90a84…d8602` and checksum `0x308f1f05` on Windows and on Linux; 62.5 GB UHS-II microSD: checksum `0x82deb1dc`, as on Linux; a 240 GB SATA SSD through a SATA-USB adapter also passed (flash, update) |
| No open data-loss issue | Passed, with a known issue | One NVMe-to-USB adapter rarely drops off the bus during a full read-back (section 3): the abort is safe and nothing is reported as verified. After a stopped update, Partition 3 is not written; look at the drive with `--lorri` before flashing clean |

These runs used executables built with Wine; they are repeated once with the executables built by the workflow (`--version`, one flash and one update on a VHD) before a version is published. Tests of this line are kept outside the repository (`probar_beta1.sh`, `probar_beta1.ps1`): Linux with loop devices, Windows with virtual disks, never with real drives.

## 6. Reporting a problem

Open a **Hardware report** issue with: Windows build, adapter/bridge model, `--list-disks --json` entry (remove serials), exact command, the full `error_code`, and whether the same image flashes on Linux.

## 7. Settings (Windows)

`%APPDATA%\nexus-sonda\settings.conf` (or `sonda-portable-data\config\` in portable mode): `DPI_FACTOR=auto|off|<number>`, `UI_ADJUST=auto|<number>` (optional font/widget fine-tuning; default `1.0`), `UI_SCALE=small|medium|large`, `LANG=en|es|pt`, `THEME=dark|light`.
