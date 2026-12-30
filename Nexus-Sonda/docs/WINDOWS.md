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

* **Unblock the downloaded executables before the first run.** Windows marks files downloaded from the internet ("Mark of the Web"), and for those it scans more aggressively. On one NVMe-to-USB adapter this made the full read-back (`--verify strict`) of the downloaded `.exe` fail within seconds (`win32_read_failed ... err=433`, the device vanished), three times out of three, while the very same build, unblocked, passed and wrote the same checksum as Linux. Run `Unblock-File .\nexus-sonda.exe, .\nexus-sonda-cli.exe` (or tick *Unblock* in the file's Properties) before testing. Signed releases are the lasting fix.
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

## 6. Reporting a problem

Open a **Hardware report** issue with: Windows build, adapter/bridge model, `--list-disks --json` entry (remove serials), exact command, the full `error_code`, and whether the same image flashes on Linux.

## 7. Settings (Windows)

`%APPDATA%\nexus-sonda\settings.conf` (or `sonda-portable-data\config\` in portable mode): `DPI_FACTOR=auto|off|<number>`, `UI_ADJUST=auto|<number>` (optional font/widget fine-tuning; default `1.0`), `UI_SCALE=small|medium|large`, `LANG=en|es|pt`, `THEME=dark|light`.
