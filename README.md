<p align="center"><img src="Nexus-Sonda/share/icons/nexus-sonda-icon.png" alt="Nexus Sonda" width="180" /></p>

<p align="center">🌐 <b>English</b> · <a href="README.es.md">Español</a> · <a href="README.pt.md">Português</a></p>

# 🚀 Nexus Sonda

**Cross-platform utility (GUI + CLI) to download, verify, flash, non-destructively update and maintain PSBBN drives — APA or APA+exFAT — on microSD, USB, SSD and HDD.**

| Platform                                               | Status                                                                    |
|:------------------------------------------------------ |:------------------------------------------------------------------------- |
| 🐧 **Linux** (Debian-based and standard distributions) | **Stable** — reference platform                                           |
| 🪟 **Windows 11** (x86-64)                              | **Experimental preview** — see [Windows status & safety](Nexus-Sonda/docs/WINDOWS.md) |

> [!IMPORTANT]
> **Windows is an experimental preview.** The write path has been validated on real hardware (several USB adapters, three microSD cards, two mechanical HDDs and one SSD), but **not** across the full range of USB/SD bridges and solid-state drives. Flashing **erases the target device**: back up your data and test with a **sacrificial card or disk** first. Please report results with a [Hardware report](../../issues/new/choose). See [Windows status & safety](Nexus-Sonda/docs/WINDOWS.md).

**Nexus Sonda** prioritizes portability, simplicity, and compatibility, honoring with due respect the upstream sources and community projects it builds upon. Its guiding motto sums up this philosophy:

> *"If I have learned anything today, it is because I have stood on the shoulders of Giants."*
> — *Nexus Sonda variant on `newton/gravity` (`v0.9.8-rc3`)*

---

## 🎯 Project Purpose

Prepare microSD cards, SSDs and internal/external HDDs for PSBBN (originally validated on a PS2 Slim with an IDE/ATA-to-microSD mod, as well as PS2 Fat), with multi-layer OS-drive protection, non-destructive system updates, automatic `.Trash-*` cleanup and artwork conversion — and expose the same engine as an **open, scriptable backend** for third-party tools.

> ⚠️ **Raw disk flashing erases the selected drive.** Sonda blocks OS drives and verifies every write, but you are choosing the target. On Windows, read [docs/WINDOWS.md](Nexus-Sonda/docs/WINDOWS.md) first and rehearse on a virtual disk.

---

## ✨ Key Features

- **Universal PSBBN Flashing (powered by Iris):**
  - **PSBBN Nexus** — fetches the latest official editions from GitHub, verifies SHA-256, flashes, expands the `exFAT` data partition (`32K` cluster, `nexus` label) to 100 % capacity, creates the OPL/PS1 folders (`DVD`, `CD`, `POPS`, `VCD`, `ART/PSBBN`, `ART/SCROLL`, `VMC`) and finalizes the APA header.
  - **PSBBN Definitive** — clones/updates and launches the official CosmicScale installer in an isolated directory (Linux).
  - **Local image (guided by Iris)** — streams `.img`, `.img.xz`, `.zip`, `.7z`, `.tar.gz` with bounded extraction, automatic layout detection (`Hybrid APA+exFAT`, `Pure APA Native`) and read-only Partition 3 inspection.
- **Non-destructive system updates** (`--update-sys`) — rewrites only the PSBBN system region of hybrid drives; your `exFAT` games, artwork and Virtual Memory Cards stay untouched.
- **Iris diagnostics & recovery** (`--detect`, `--inspect`, `--fix-checksum`) — read-only MBR/APA/exFAT inspection, JSON export and APA header repair with automatic Sector 0 backup.
- **Multi-layer drive safety & bounded I/O:** OS-drive blocking, bus and volume-lock checks, hot-plug monitoring, `8 MiB` bounded writes (`64 KiB` transfers and periodic flush on Windows), retry only for transient errors, Sector 0 written last, and post-write `fast` or bit-for-bit `strict` SHA-256 verification.
- **Extra resources & maintenance:** **Trash Cleaner** (*Games Unavailable* fix), **PSXCore** volume and Memory Cards.
- **Multilingual UI & themes:** English, Español, Português · Dark/Light · adjustable UI scale (DPI-aware on Windows) · opt-in SHA-256-verified update checks.

---

## 🛠️ Quick Start

Download a build from **[Releases](../../releases)**. Run it as a normal user — Sonda asks for elevation itself when a write needs it. Only files attached to a Release and listed in `SHA256SUMS.txt` are official: verify them as described in [SECURITY.md](SECURITY.md).

### Linux

1. **System AppImage** (`Nexus-Sonda-vX.Y.Z-System-x86_64.AppImage`) — lightweight, uses your system Python 3 + Tkinter.
2. **Portable AppImage** (`Nexus-Sonda-vX.Y.Z-Portable-x86_64.AppImage`) — bundles its own Python runtime.

```bash
chmod +x Nexus-Sonda-v*-x86_64.AppImage        # browsers strip the executable bit
./Nexus-Sonda-v*-x86_64.AppImage
./Nexus-Sonda-v*-x86_64.AppImage --install-desktop   # optional menu entry & icon
```

> **Ubuntu 24.04+ / Debian 13+:** if `libfuse.so.2` is missing, `sudo apt install libfuse2t64` (`libfuse2` on older releases) or run with `--appimage-extract-and-run`.

### Windows 11 (experimental preview)

Windows builds are a **preview**: they ship inside the release, but are not yet considered stable.

1. Download `Nexus-Sonda-vX.Y.Z-windows-x86_64.zip` and check it against `SHA256SUMS.txt`.
2. Extract and run `nexus-sonda.exe` (UAC elevation is requested automatically). `nexus-sonda-cli.exe` is the same program as a console build, for terminals and scripts.
3. **Before touching a real card**, rehearse on a virtual disk (VHD) created with `diskpart` — see [docs/WINDOWS.md](Nexus-Sonda/docs/WINDOWS.md).

### Command line

```bash
./bin/nexus-sonda --list-disks --json                                   # what can I write to?
./bin/nexus-sonda --detect sample.img.xz                                # what is this image?
sudo ./bin/nexus-sonda --flash-clean --img sample.img --dev /dev/sdX --verify fast --dry-run --json
sudo ./bin/nexus-sonda --flash-clean --img sample.img --dev /dev/sdX --verify strict --confirm
```

```powershell
PS> .\nexus-sonda-cli.exe --flash-clean --img .\sample.img --dev \\.\PhysicalDrive3 --dry-run --json
```

Full reference: **[docs/CLI.md](Nexus-Sonda/docs/CLI.md)** · Integrators: **[docs/DEVELOPERS.md](Nexus-Sonda/docs/DEVELOPERS.md)**.

### Dependencies

|             | Required                                                                                                                | Optional             |
|:----------- |:----------------------------------------------------------------------------------------------------------------------- |:-------------------- |
| **Linux**   | `python3`, `python3-tk`, `git`, `fdisk`/`sfdisk`, `exfatprogs` (`mkfs.exfat`), `parted`, `util-linux` (`lsblk`), `curl` | `p7zip-full` (`.7z`) |
| **Windows** | none (self-contained `.exe`)                                                                                            | —                    |

---

## 📦 What's Inside?

```text
bin/        nexus-sonda, nexus-sonda.py, nexus-sonda.cmd      CLI entry points
gui/        Tkinter application                               launcher.py, app.py, tab_*.py
lib/        goldendisk.py  iris.py  dtr.py  fetch_release.py  flash/inspect/verify/download engines
lib/ssr/    rawdev, mbr, exfat, disks, platform_{posix,win}   MIT raw-I/O & safety library
share/      lang/{en,es,pt}.lang  profiles/  icons/           localization and distribution profiles
docs/       CLI.md  DEVELOPERS.md  WINDOWS.md                 documentation
tests/      pytest suite, Win32 simulation                    hardware-free tests
devkit/     rex.py                                            integrator tool: trim an APA+exFAT image (Linux)
testkit/    windows/ guided hardware-test kit                 for Windows testers (see docs/TESTING.md)
```

---

## 🔌 Open backend

Beyond the GUI, Nexus Sonda is an **open, safe, reusable backend** for flashing and maintaining PSBBN/APA drives. It offers a stable **Contract v2** (`"schema_version": 2`): deterministic JSON on `stdout`, line-oriented progress on `stderr`, fixed exit codes (`0, 2, 3, 4, 5, 6`), mandatory `--dry-run`/`--confirm` stages. See the [Developer & Integrator Guide](Nexus-Sonda/docs/DEVELOPERS.md).

---

## 📜 Release Milestones

- **v0.6.0 — *"LOI Protocol"* (in development):** Windows towards stable. Internal alpha and beta builds are not published; the first public version of this line will be `0.6.0-rc.1`. Path: `alpha` → `beta` (VHD matrix + sacrificial-device run identical to Linux) → `rc` (≥ 3 USB/SD bridge models reported OK) → stable. Criteria in [docs/WINDOWS.md](Nexus-Sonda/docs/WINDOWS.md#5-promotion-criteria-experimental--beta--stable).

- **v0.5.0 — *"Iris Tribute"*:** Linux stable. Unified **Iris** inspector, single-pass bounded I/O engine (`dtr.py`), guided Local Image flow, built-in sudo prompt, Iris diagnostics with Sector 0 backup, non-destructive `--update-sys`.

  **Windows preview:** hardened Win32 raw I/O (64 KiB transfers, periodic flush, safe retries, Sector 0 last), DPI-aware GUI, VHD rehearsal procedure and a guided test kit for testers. Promotion path in [docs/WINDOWS.md](Nexus-Sonda/docs/WINDOWS.md#5-promotion-criteria-experimental--beta--stable).

- **v0.4.0 — *"Hello Moon"*:** Modular lateral GUI, PSBBN Nexus & custom images, `--update-nexus`, Artwork sync, Portable mode, ExtraLab.

- **v0.3.x-alpha — *"Nexus Inspiration"*:** First graphical launcher, Orbit PS2 Manager integration (AppImage & Wine), PS1 (`PSXCore`) support, automatic `.Trash-*` cleanup.

- **v0.2.0-alpha — *"Thx CosmicScale"*:** Dynamic GitHub release fetching, OS-drive write protection, non-destructive updates powered by **Berion's** APA-Jail layout and **Pink1/Bucanero's** APA header checksum work.

- **v0.1.0-alpha — *"Hello World!"*:** Initial Bash prototype (`dd` base image + static `exfat-metadata.bin`).

- **v0.0.1-prealpha — *"Emperor Zurg's Broken Window"*:** Genesis build (`sysreq: tea >= 1 | windows_logic == NULL | debian_sanity == true` 🤨).

Details per release: [CHANGELOG.md](Nexus-Sonda/CHANGELOG.md).

---

## 🙏 Credits & Ecosystem Acknowledgments

**Nexus Sonda** builds upon the work of the PlayStation 2 homebrew and preservation community.

### Special Thanks

- **[dnunezx](https://github.com/dnunezx)** — Creator of **[PSBBN Nexus](https://github.com/Project-KOVA/psbbn-Nexus)** and **[Orbit LUNA Edition](https://github.com/dnunezx/OrbitPS2-Manager-LUNA-edition)**, for the Nexus system architecture and for kindly welcoming this independent tool.
- **[ViZoR RetroGames](https://www.youtube.com/@ViZoRRetrogames)** — PS2 scene coverage and news reports that sparked the initial inspiration for this tool, and were the starting point for making it cross-platform.

### Ecosystem & Core Foundations

- **[CosmicScale](https://github.com/CosmicScale)** — Creator of **[PSBBN Definitive Project](https://github.com/CosmicScale/PSBBN-Definitive-Project)** and the Art Database.
- **[ReNavi](https://github.com/ReNavi-ps2/renavi)** — Emerging PS2 broadband/navigation distribution inspiring upcoming multi-profile support.
- **Berion** — Developed **[APA-Jail](https://github.com/ps2homebrew/Open-PS2-Loader/issues/519)**, the hybrid layout that keeps native APA system partitions and a PC-readable `exFAT` volume on one drive.
- **Pink1 & [Bucanero](https://github.com/bucanero)** — Authors of the **[APA Partition Header Checksumer](https://github.com/pink1stools/APA-Partition-Header-Checksumer)** (and Linux port).
- **[Luden02](https://github.com/Luden02)** — Creator of **[OrbitPS2 Manager](https://github.com/Luden02/OrbitPS2-Manager)** (native Linux AppImage).
- **[El_Isra](https://github.com/israpps)** — Developer of **[PS2BBL](https://github.com/israpps/playstation2-basic-bootloader)** and essential PS2 homebrew tools.
- **[hdl_dump](https://github.com/ps2homebrew/hdl-dump)** — by **Bobi B.** and contributors. Consulted as a reference on how PS2 APA tables are validated; nothing from it is included.
- **FMCB / FHDB Team** — Creators and maintainers of **FreeMcBoot** and **FreeHDBoot**.
- **[uyjulian](https://github.com/uyjulian), [amnemonic](https://github.com/amnemonic), [pcm720](https://github.com/pcm720) & [DanielFergisz](https://github.com/danielFergisz)** — Reverse engineering, SPI flashing tools (`fc1307-tools`) and custom firmware enabling **LBA48** (> 128 GiB) and SCE HDD support on **FC1307/FC1307A** IDE-to-microSD adapters.
- **Upstream PS2 ecosystem** — **[pcm720](https://github.com/pcm720)** (`OSDMenu`), **Matteo Turri** (`open-bn`), **vitas155**, Ifcaro / jimmikaelkael / Polo (**[Open PS2 Loader](https://github.com/ps2homebrew/open-ps2-loader)**), **[Maximus32](https://github.com/ps2max32)** (**[Neutrino](https://github.com/ps2max32/neutrino)**), **OPL Manager** and the **[PS2DEV](https://github.com/ps2dev)** community.

---

## 💬 Feedback, Bug Reports & Suggestions

Bug reports, **hardware compatibility notes** (SD/microSD/USB-SATA adapters — please use the *Hardware report* issue template) and suggestions are very welcome via **[GitHub Issues](../../issues)**.

Nexus Sonda is a hobbyist community project maintained in spare time — thank you for your patience. 🍵

---

## ⚖️ License & Legal Disclaimer

- **Nexus Sonda** (this program): Copyright (C) 2026 duck503 and Nexus Sonda contributors.
  Licensed under the **MIT License** (see `LICENSE`).
- **PSXCore** (bundled files used to create the virtual PS1 memory cards and the PSXCore volume):
  Copyright (C) 2026 **Danny Nunez (`dnunezx`)**. Licensed under the **Academic Free License v3.0**
  (see `share/licenses/PSXCore-LICENSE.txt` and `share/licenses/AFL-3.0.txt`).
  Nexus Sonda works with the **PSBBN Nexus** project by the same author; it is not part of that project.
- **Reference material consulted, not distributed:** the sources we read to understand the formats (APA-Jail, exFAT, hdl_dump and others) are listed in `share/licenses/THIRD_PARTY_NOTICES.md`. Nothing from them is included.
- **Other third-party components** (Python, Tcl/Tk, certifi and others) keep their own licenses.
  See `share/licenses/THIRD_PARTY_NOTICES.md`.
- **Trademarks & proprietary files:** *PlayStation*, *PlayStation 2* and *PlayStation Broadband Navigator*
  are trademarks of Sony Interactive Entertainment Inc. This is an independent community project with no
  affiliation with or endorsement from Sony or NASA. Icon inspired by NASA's Pioneer and Voyager missions.
  Nexus Sonda does not host or distribute proprietary Sony/PlayStation binaries.
- **Warning:** raw disk flashing erases all data on the selected target drive. Use at your own risk.
