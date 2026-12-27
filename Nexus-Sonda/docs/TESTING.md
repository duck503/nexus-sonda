# Hardware testing and reports

Nexus Sonda writes whole disks, so every release is tested on real, sacrificial media before it is published. This page explains what is tested and how you can help.

## What the maintainers test

| Area | Checks |
|:--|:--|
| Media | mechanical HDD, SATA SSD (USB-SATA) and microSD (two different readers) |
| Each flash | exit code `0`, the stored checksum equals the one printed by the flash, the filesystem check is clean (`fsck.exfat` on Linux, `chkdsk` on Windows), a full read-back against the image, and no link errors in the kernel log |
| Repeatability | the same medium flashed several times gives the same checksum |
| Interfaces | command line and GUI (with the full "strict" verification, not the quick one) |
| Real console | the flashed medium boots on a PlayStation 2 |

The checksum depends on the size of the medium, so it is only compared between runs on the **same** medium.

## Windows test kit

Windows support is a preview. Testers can run the **tester kit** (`Nexus-Sonda-windows-testkit.zip`, in [`testkit/windows/`](../testkit/windows/) of the repository): a guided script that lists only USB/SD disks and asks you to type `ERASE <number>` before erasing, and a guide. The kit has no executables: download `nexus-sonda.exe` and `nexus-sonda-cli.exe` of the same version (the kit carries a `VERSION` file) from the Releases page and check them against `SHA256SUMS.txt`. The zip is rebuilt by `lanzadera.sh` and a test fails if it is out of date (`packaging/windows/make-testkit-zip.sh`).

* Use **only** media you can lose. The test erases the whole disk.
* The result zip contains timings, disk and memory counters, `--diag`/`--detect` output and the disk model and size. It contains no serial numbers. It can contain the path of the image (and therefore your Windows user name): check it before posting it.

## Linux test kit

One menu-driven script runs the same checks on Linux: flash test, extra tests (update-sys, fix-checksum, compressed images, interruptions, repeated flashes), an SSD pause study and an audit after a GUI flash. Source: [`testkit/linux/`](../testkit/linux/); see [`testkit/README.md`](../testkit/README.md).

```bash
bash testkit/linux/probar_linux.sh
```

It only offers USB or SD disks that are not part of the running system and asks you to type the disk name before it erases anything. Results go to `./results` (ignored by git); `testkit/summarize.py` turns them into a summary and a matrix.

## Reporting a problem

Open an issue with the *hardware report* template and attach the result zip or the output of `--diag` (read-only, no serial numbers, user names redacted).
