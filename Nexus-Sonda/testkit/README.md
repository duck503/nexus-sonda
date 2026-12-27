# Nexus Sonda test kit

Scripts that test Nexus Sonda on real, sacrificial media and write the results in the same format on Linux and Windows.

| Folder | What it is |
|:--|:--|
| `linux/probar_linux.sh` | One menu: **1** flash test, **2** extra tests (T3 to T8), **3** SSD pause study, **4** audit after a GUI flash |
| `windows/` | `PROBAR_TESTER.bat` and `probar_windows.ps1` (guided flash test), the tester guide and `Nexus-Sonda-windows-testkit.zip` (all of that without executables, rebuilt by `lanzadera.sh`) |
| `summarize.py` | Summary of one test, results matrix, zip to upload and pause-study table (Python standard library only) |

**These tests erase the whole medium you choose.** Use only a microSD card, USB stick or disk you can lose. Both kits offer only USB or SD disks that are not part of the running system, and ask you to confirm before writing (the disk name on Linux, `ERASE <number>` on Windows).

## Linux

```bash
bash testkit/linux/probar_linux.sh          # add --live to also open a second console that displays iostat
```

Needs `python3`, `sudo`, `lsblk`, `sfdisk`, `fsck.exfat` (package `exfatprogs`), `dd` and `sha256sum`. Recommended: `iostat` (package `sysstat`) and `smartctl` (package `smartmontools`).

Results are written to `./results`:

| File | Content |
|:--|:--|
| `flash_ID.txt` | the flash log with a timestamp on every line and a final `END exit=N total=Xs` |
| `audit_ID.txt` | independent read-only check: partition table, `fsck.exfat -n`, `--detect` |
| `summary_ID.txt`, `matrix.csv` | what was measured, one row per test |
| `memory_ID.csv`, `iostat_ID.txt`, `dmesg_ID.txt`, `diag_ID.json`, `info_ID.txt` | monitors and drive information (no serial numbers) |

`ID` is `CONFIG_PLATFORM_NN`, for example `SSD_L_03` (SSD, Linux, third test). The same medium, image and port are needed for results to be comparable.

The checksum a flash stores depends on the size of the medium, so there is no fixed value to compare with. What matters is that the checksum printed by the flash and the `Stored:` value shown by `--detect` are the same, and that a second flash of the same medium gives the same value.

## Windows

See [`windows/TESTERS_WINDOWS.md`](windows/TESTERS_WINDOWS.md).

## Before you post results

The result files contain no serial numbers, but a log can contain the path of the image, which may include your user name. Check them.
