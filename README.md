<p align="center"><img src="Nexus-Sonda/share/icons/nexus-sonda-icon.png" alt="Nexus Sonda" width="180" /></p>

# 🚀 Nexus Sonda

**All-in-one Linux utility (GUI + CLI) to download, verify, flash, non-destructively update, and maintain PlayStation 2 PSBBN drives.**

**Nexus Sonda** prioritizes portability, simplicity, and compatibility, honoring with due respect the upstream sources and community projects it builds upon. Its guiding motto sums up this philosophy:

> *"If I have learned anything today, it is because I have stood on the shoulders of Giants."*
> — *Nexus Sonda variant on `newton/gravity` (`v0.9.8-rc3`)*

---

## 🎯 Project Purpose

**Nexus Sonda** was created for Debian-based and standard Linux distributions to prepare microSD cards, SSDs, and internal/external HDDs natively (originally validated on a PS2 Slim with an IDE/ATA-to-microSD mod as well as PS2 Fat), offering multi-layer OS drive protection, non-destructive system updates, automatic `.Trash-*` cleanup, and artwork conversion.

---

## ✨ Key Features

- **Universal PSBBN Flashing (Powered by Iris):**
  - **PSBBN Nexus:** Fetches the latest official editions from GitHub, verifies SHA-256 integrity, flashes the drive, expands the `exFAT` data partition (`32K` cluster, `nexus` label) to 100% capacity, sets up OPL/PS1 folders (`DVD`, `CD`, `POPS`, `VCD`, `ART/PSBBN`, `ART/SCROLL`, `VMC`), and updates the APA Sector 0 checksum.
  - **PSBBN Definitive:** Clones/updates and launches the official CosmicScale installer in an isolated directory without cluttering your system.
  - **Local Image (Guided by Iris):** Streams and flashes local `.img`, `.img.xz`, `.zip`, `.7z`, and `.tar.gz` builds with bounded archive extraction, automatic layout detection (`Hybrid APA+exFAT` and `Pure APA Native` distributions), and read-only Partition 3 inspection.
- **Non-Destructive System Updates (`--update` / Guided Local Flow):** Updates only the PSBBN system sectors on hybrid drives when Partition 3 already contains user data, keeping your existing `exFAT` games, artwork, and Virtual Memory Cards intact.
- **Iris Diagnostics & Recovery (`--dev-mode`):** Read-only structural inspection (MBR, APA, `exFAT`), JSON report export, and safe APA boot checksum repair with automatic Sector 0 backup.
- **Multi-Layer Drive Safety & Low-Memory I/O:** Blocks OS-hosting drives (`/`, `/boot`, `/home`, `swap`, EFI, Windows) via `osdetect.sh`, monitors hot-plug devices, uses bounded memory writes (`8 MiB` windows with `POSIX_FADV_DONTNEED`) and `systemd-inhibit` sleep protection for smooth desktop responsiveness, and runs post-flash fast or bit-for-bit SHA-256 verification.
- **Extra Resources & Maintenance:** Built-in **PSBBN Artwork Sync** (`256x256` covers & `300x125` scroll logos), **Trash Cleaner** (fixes *Games Unavailable* on PS2), isolated **Orbit Linux (AppImage)** & **Orbit LUNA (Wine — `--dev-mode`)** launchers, and optional **`sonda-portable-data/`** portable mode.
- **Multilingual UI & Themes:** Full **English**, **Español**, and **Português** support with **Dark/Light** themes, adjustable UI scaling, and opt-in SHA-256 verified update checks.

---

## 📦 What's Inside?

All modular source code, localization files (`EN` / `ES` / `PT`), and standalone engines live inside the repository:

- **GUI & CLI Entrypoints:** `gui/launcher.py`, `bin/nexus-sonda`, `lib/sonda.sh`
- **Flashing, Inspection & Verification Core:** `lib/goldendisk.sh`, `lib/dtr.py`, `lib/iris.py`, `lib/fetch_release.py`, `lib/osdetect.sh`
- **Maintenance, Artwork & ExtraLab:** `lib/notrash.sh` (*Fix Games Unavailable*), `lib/art.sh`, `lib/exfatlab.sh`
- **Localization & Profiles:** `share/lang/{en,es,pt}.lang`, `share/profiles/`

---

## 🔌 Open Backend & Frozen Developer Contract v1 (`"schema_version": 1`)

While the graphical interface provides a complete desktop experience, **Nexus Sonda's core mission is to offer an open, safe, and reusable Linux backend (`bin/nexus-sonda`, `lib/goldendisk.sh`, `lib/dtr.py`, `lib/iris.py`, `lib/osdetect.sh`)** for flashing and maintaining PSBBN/APA drives across microSD, USB, and SATA HDD/SSD media.

- **Frozen Contract v1 (`"schema_version": 1`):** Deterministic JSON outputs and standardized exit codes (`0, 2, 3, 4, 5, 6`) ready for third-party frontends and automation scripts.
- **Single-Pass Bounded I/O (`lib/dtr.py`):** Streams `8 MiB` windows with `POSIX_FADV_DONTNEED`, computes source SHA-256 on the fly, and supports both `--verify fast` (~2s head/mid/tail check) and `--verify strict` (full bit-for-bit SHA-256).
- **Dry-Run Pre-Flight (`--dry-run`):** Validates target safety, capacity, profile compatibility, and MBR geometry without touching disk sectors.

See **[CLI Reference](Nexus-Sonda/docs/CLI.md)** and **[Developer & Integrator Guide](Nexus-Sonda/docs/DEVELOPERS.md)** for full integration details.

---

## 🛠️ Quick Start

Download the latest release from the **[Releases](../../releases)** page (run as a normal user — do **NOT** use `sudo` to launch the GUI):

1. **System AppImage (`Nexus-Sonda-vX.Y.Z-System-x86_64.AppImage`):** Lightweight (~250 KB) using your system's Python 3 and Tkinter.
2. **Portable AppImage (`Nexus-Sonda-vX.Y.Z-Portable-x86_64.AppImage`):** Self-contained package bundling an isolated Python runtime.

> **Note:** Linux browsers remove executable permissions when downloading `.AppImage` files from GitHub. Grant permission via terminal (`chmod +x`) or right-click → **Properties** → **Permissions** → *Allow executing file as program*.

```bash
# Option A — AppImage
chmod +x Nexus-Sonda-v*-x86_64.AppImage
./Nexus-Sonda-v*-x86_64.AppImage

# Optional: Register desktop menu shortcut & icon
./Nexus-Sonda-v*-x86_64.AppImage --install-desktop
```

> **Ubuntu 24.04+ / Debian 13+ Note:** If `libfuse.so.2` is not preinstalled on your system, install `sudo apt install libfuse2t64` (or `libfuse2` on older releases), or run directly without FUSE using `--appimage-extract-and-run`.

```bash
# Option B — Headless CLI Mode (run ./bin/nexus-sonda --help)
./bin/nexus-sonda --inspect sample.img
sudo ./bin/nexus-sonda --flash --img sample.img --dev /dev/sdX --confirm
```

See **[CLI Documentation](Nexus-Sonda/docs/CLI.md)** for the complete headless & module reference.

### System Dependencies

- **Required:** `python3`, `python3-tk`, `git`, `fdisk` (`sfdisk`), `exfatprogs` (`mkfs.exfat`), `parted` (`partprobe`), `util-linux` (`lsblk`), `curl`.
- **Optional:** `python3-pil` (artwork resizing), `p7zip-full` (`.7z` archive inspection), and `wine` (only if using Orbit LUNA Edition).

---

## 📜 Release Milestones

- **v0.5.0-rc1 — *"Iris Tribute"*:** Feature and code freeze (`"schema_version": 1`). Unified **Iris** streaming inspector (`lib/iris.py`) with read-only Partition 3 detection, single-pass bounded I/O engine (`lib/dtr.py`), streamlined 3-card UI with guided **Local Image** flow and bounded archive extraction, built-in sudo prompt, and **Iris Diagnostics & Recovery** with Sector 0 backup.
- **v0.4.0 — *"Hello Moon"*:** Modular lateral GUI, PSBBN Nexus & Custom Image support, non-destructive `--update-nexus`, Artwork sync (`art.sh`), Portable mode, and `ExtraLab` (`exfatlab.sh`).
- **v0.3.x-alpha — *"Nexus Inspiration"*:** First graphical launcher, dual Orbit PS2 Manager integration (AppImage & Wine), PS1 (`PSXCore`) support, and automatic `.Trash-*` cleanup.
- **v0.2.0-alpha — *"Thx CosmicScale"*:** Dynamic GitHub release fetching, OS drive write protection (`osdetect.sh`), and non-destructive system updates powered by **Berion's** APA-Jail layout & **Pink1/Bucanero's** APA header checksum verification.
- **v0.1.0-alpha — *"Hello World!"*:** Initial Bash prototype (`dd` base system image + static `exfat-metadata.bin`).
- **v0.0.1-prealpha — *"Emperor Zurg's Broken Window"*:** Genesis build (`sysreq: tea >= 1 | windows_logic == NULL | debian_sanity == true` 🤨).

---

## 🙏 Credits & Ecosystem Acknowledgments

**Nexus Sonda** builds upon the work of the PlayStation 2 homebrew and preservation community:

### Special Thanks

- **[dnunezx](https://github.com/dnunezx)** — Creator of **[PSBBN Nexus](https://github.com/Project-KOVA/psbbn-Nexus)** and **[Orbit LUNA Edition](https://github.com/dnunezx/OrbitPS2-Manager-LUNA-edition)**, for official project endorsement and the Nexus system architecture.
- **[ViZoR RetroGames](https://www.youtube.com/@ViZoRRetrogames)** — For PS2 scene coverage and news reports that sparked the initial inspiration to build this tool.

### Ecosystem & Core Foundations

- **[CosmicScale](https://github.com/CosmicScale)** — Creator of **[PSBBN Definitive Project](https://github.com/CosmicScale/PSBBN-Definitive-Project)** & Art Database.

- **[ReNavi](https://github.com/ReNavi-ps2/renavi)** — Emerging PS2 broadband/navigation distribution inspiring upcoming multi-profile support.

- **Berion** — Developed **[APA-Jail](https://github.com/ps2homebrew/Open-PS2-Loader/issues/519)**, the hybrid disk layout that keeps native APA system partitions and a PC-readable `exFAT` volume on one drive.

- **Pink1 & [Bucanero](https://github.com/bucanero)** — Authors of **[APA Partition Header Checksumer](https://github.com/pink1stools/APA-Partition-Header-Checksumer)** (and Linux port).

- **[Luden02](https://github.com/Luden02)** — Creator of **[OrbitPS2 Manager](https://github.com/Luden02/OrbitPS2-Manager)** (native Linux AppImage).

- **[El_Isra](https://github.com/israpps)** — Developer of **[PS2BBL](https://github.com/israpps/playstation2-basic-bootloader)** (*PlayStation 2 Basic BootLoader*) and essential PS2 homebrew tools.

- **FMCB / FHDB Team** — Creators and maintainers of **FreeMcBoot** & **FreeHDBoot**, foundational entrypoints for PS2 research and recovery.

- **[uyjulian](https://github.com/uyjulian), [amnemonic](https://github.com/amnemonic), [pcm720](https://github.com/pcm720) & [DanielFergisz](https://github.com/danielFergisz)** — Reverse engineering, SPI flashing tools (`fc1307-tools`), and custom firmware enabling **LBA48** (>128 GiB) and SCE HDD support on **FC1307/FC1307A** IDE-to-microSD adapters.

- **Upstream PS2 Ecosystem** — **[pcm720](https://github.com/pcm720)** (`OSDMenu`), **Matteo Turri** (`open-bn`), **vitas155**, Ifcaro / jimmikaelkael / Polo (**[Open PS2 Loader](https://github.com/ps2homebrew/open-ps2-loader)**), **[Maximus32](https://github.com/ps2max32)** (**[Neutrino](https://github.com/ps2max32/neutrino)**), **OPL Manager**, and the **[PS2DEV](https://github.com/ps2dev)** community.

---

## 💬 Feedback, Bug Reports & Suggestions

Bug reports, hardware compatibility notes (SD/microSD/USB-SATA adapters), and feature suggestions are very welcome via **[GitHub Issues](../../issues)**!

Please keep in mind that **Nexus Sonda** is a hobbyist community project maintained in my spare time alongside other personal and professional commitments—thank you for your patience if replies or updates take a little time. 🍵

---

## ⚖️ License & Legal Disclaimer

- **Nexus Sonda:** Copyright (C) 2026 **Nexus Sonda Contributors**. Licensed under the **MIT License** (see `LICENSE`).
- **PSBBN Nexus & Third-Party Components:** Copyright (C) 2026 **Danny Nunez (`dnunezx`) and PSBBN-Nexus contributors**. Licensed under the **Academic Free License version 3.0 (AFL-3.0)**. Third-party tools retain their respective licenses.
- **Trademarks & Proprietary Files:** *PlayStation*, *PlayStation 2*, and *PlayStation Broadband Navigator* are trademarks of Sony Interactive Entertainment Inc. This is an independent community project with no affiliation with or endorsement from Sony or NASA. Icon inspired by NASA's Pioneer and Voyager missions. Nexus Sonda does not host or distribute proprietary Sony/PlayStation binaries. Raw disk flashing erases all data on the selected target drive—use at your own risk.
