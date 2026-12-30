# Testing Nexus Sonda on Windows — tester guide

Windows 11 support is an **experimental preview**. Thank you for helping validate it.

## Read this first
- **The test ERASES the whole target disk.** Use only a microSD card, USB stick or disk that you can lose. Never use a disk with data you care about.
- The script only offers **USB or SD** disks and never the system disk. You must still check the disk number yourself.
- Do not format anything if Windows offers to "format the disk" afterwards. Click **Cancel**.
- Do not unplug the device while the test is running.

## What you need
- Windows 10/11, an image to flash (`.img`, ideally the same one the maintainer used), and a test disk.
- The **tester kit**: `Nexus-Sonda-windows-testkit.zip`, from the `testkit/windows/` folder of the repository, extracted to a folder. It contains `probar_windows.ps1`, `PROBAR_TESTER.bat`, this guide, `summarize.py` (optional; needs Python) and a `VERSION` file.
- The **executables** `nexus-sonda.exe` (the program) and `nexus-sonda-cli.exe` (the same program for terminals), downloaded from the Releases page. They must be the **same version as the `VERSION` file of the kit**. Check them against `SHA256SUMS.txt` of that release and put them in the same folder as the script.
- **Unblock the two executables** (right-click → Properties → tick *Unblock* → OK, or in PowerShell `Unblock-File .\nexus-sonda.exe, .\nexus-sonda-cli.exe`). Files downloaded from the internet are scanned more aggressively by Windows, and on some USB adapters that made the full verification fail with `err=433` although the disk was fine.
- Put the image in the same folder and name it `test.img` (or the script will ask for its path).

## Steps
1. Plug in the test disk. Close File Explorer windows that show it.
2. Double-click **`PROBAR_TESTER.bat`** and accept the administrator prompt.
3. The script lists the USB/SD disks. Type the **Number** of your test disk.
4. Optionally describe the adapter (for example "USB 3.0 SD reader"). Do not type serial numbers.
5. Type `ERASE <number>` to confirm (for example `ERASE 2`).
6. Wait. A progress line appears with timestamps. Do not use the disk meanwhile.
7. At the end the script prints a summary and a file name: `results\nexus-sonda_<ID>.zip`.

## What to send
Send the `.zip` file together with:
- the disk or card model and the adapter used;
- anything unusual you noticed (very slow, Windows messages, the device disconnecting).

The zip contains: timing log, disk and memory counters, `--diag` and `--detect` output, Windows version and the disk's model and size. It contains **no serial numbers**, but the log can include the path of the image, which may include your Windows user name. Check it if that matters to you.

## If something fails
Keep the window open, copy the red error text, and send it with the zip (it is created even when the flash fails). Do not retry on the same disk if Windows reports it as damaged.

## Optional checks (read-only)
From an elevated PowerShell in the kit folder, `nexus-sonda-cli.exe` prints to the terminal:

```powershell
.\nexus-sonda-cli.exe --version
.\nexus-sonda-cli.exe --list-disks
.\nexus-sonda-cli.exe --diag "\\.\PhysicalDrive1"     # replace 1 with your disk Number; no serial numbers, user names are redacted
.\nexus-sonda-cli.exe --detect "\\.\PhysicalDrive1"   # after a flash: shows the stored checksum
```
The checksum depends on the size of the disk, so there is no fixed value to compare with. What matters is that the checksum printed at the end of the flash and the one shown by `--detect` are the same.
