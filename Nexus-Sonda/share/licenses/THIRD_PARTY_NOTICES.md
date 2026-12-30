# Third-party notices

Nexus Sonda is released under the **MIT License** (see `LICENSE`). It includes or distributes the components below, each of which
remains under its own license. This file is informative; the license texts of the components are what govern.

## 1. PSXCore (part of this project)

- **PSXCore** — Copyright (c) 2026 **Danny Nunez (`dnunezx`)**. Licensed under the **Academic Free License v3.0 (AFL-3.0)**.
- Where it is used: the PSBBN Nexus profile hook (`share/profiles/hooks/nexus_psxcore.py`) creates the shared virtual PlayStation 1
  memory card and the PSXCore volume layout on the drive.
- License texts: `PSXCore-LICENSE.txt` (copyright and license notice) and `AFL-3.0.txt` (the complete AFL-3.0 text referred to by it).
  Attribution of its own dependencies (PS2SDK, POPS2CUE/CUE2POPS, Sony POPS as an interoperability reference) is in `PSXCore-THIRD-PARTY.md`.
- No Sony runtime, firmware, game or save data is included or licensed here.

## 2. Windows program (`nexus-sonda.exe`, `nexus-sonda-cli.exe`)

Built with PyInstaller. The programs contain:

| Component | License |
|---|---|
| Python 3.12 runtime and standard library, including Tcl/Tk | PSF-2.0; Tcl/Tk license |
| PyInstaller bootloader (6.22.3) | GPL-2.0-or-later with the PyInstaller exception that allows bundling it into programs under any license |
| certifi (2026.11.20), the CA certificate bundle | MPL-2.0 — https://github.com/certifi/python-certifi |
| Microsoft Visual C++ runtime libraries | Microsoft redistribution terms |

The build tools themselves (PyInstaller toolchain, Pillow for the icon conversion, pefile, altgraph, pywin32-ctypes) are used only to
compile and are not shipped. Their exact versions are pinned in `packaging/windows/requirements-build.txt`.

## 3. Linux AppImage "Portable"

The Portable AppImage carries its own Python 3.12 with Tk, built from the packages pinned in `packaging/linux/portable-python.lock`
(conda-forge). The "System" AppImage does not carry them: it uses the Python and Tk already on your system.

| Package | Version | License |
|---|---|---|
| python, libpython | 3.12.16 | PSF-2.0 |
| tk | 8.6.13 | Tcl/Tk license |
| openssl | 3.6.5 | Apache-2.0 |
| ca-certificates | 2026.11.20 | MPL-2.0 |
| bzip2 | 1.0.8 | bzip2-1.0.6 |
| libzlib | 1.3.2 | Zlib |
| zstd | 1.5.7 | BSD-3-Clause OR GPL-2.0-or-later |
| libexpat | 2.11.0 | MIT |
| libffi | 3.7.0 | MIT |
| liblzma | 5.8.5 | 0BSD |
| libsqlite | 3.55.0 | Public domain (SQLite blessing) |
| ncurses | 6.6 | X11 (MIT-style) |
| readline | 8.3 | GPL-3.0-only |
| libgcc, libgomp | 16.2.0 | GPL-3.0-only with the GCC Runtime Library Exception |
| _openmp_mutex | 4.5 | BSD-3-Clause |
| ld_impl_linux-64 | 2.46.1 | GPL-3.0-only |
| libuuid | 2.42.4 | BSD-3-Clause |
| libxcrypt | 4.5.2 | LGPL-2.1-or-later |
| libnsl | 2.0.1 | LGPL-2.1-or-later |
| tzdata | 2026e | Public domain (IANA time zone database) |
| pip | 26.3.1 | MIT |
| setuptools | 84.2.1 | MIT |
| wheel | 0.48.0 | MIT |
| packaging | 26.4 | Apache-2.0 OR BSD-2-Clause |

The AppImage container itself uses the AppImage type 2 runtime — see https://github.com/AppImage/type2-runtime for its license.

**Source code.** The source of the GPL and LGPL components above (readline, ld_impl, the GCC runtime libraries, libxcrypt, libnsl) is
available from their upstream projects and from the conda-forge packages for the exact versions pinned in the lock file. If you
cannot find it, open an issue in this repository and we will point you to it.

## 4. Reference material consulted (not distributed)

Nexus Sonda was written from scratch. To understand the formats it works with, we read the material below and measured real disks and
images. **No third-party code or binary from these sources is included in Nexus Sonda, and no proprietary code was used.**

- **APA-Jail** (Berion) and the **APA Partition Header Checksumer** (Pink1, Bucanero): articles and discussions read to understand the hybrid
  layout and the APA header checksum (links in the cover page).
- **Real images and disks of PSBBN Nexus, PSBBN Definitive and ReNavi**: headers and partition chains measured and compared.
- **exFAT**: the public exFAT specification; and `fsck.exfat` / `mkfs.exfat` from **exfatprogs** (GPL-2.0, Namjae Jeon, Hyunchul Lee and
  contributors), run as separate programs in tests and CI to check what we produce. exfatprogs is not included.
- **hdl_dump** (https://github.com/ps2homebrew/hdl-dump; GPL-2.0-or-later; Bobi B. "W1zard 0f 0z" and contributors, see its `AUTHORS` file): its
  checks on APA tables inspired the diagnostic rules in `lib/lorri.py` (`strict_rules`) and `lib/apacheck.py`. We read it and ran it unmodified to
  compare verdicts; our code is an independent Python implementation, and we do not port its functionality (installing games).

If you believe any part of Nexus Sonda is derived from one of these, open an issue and we will rewrite it or relicense it as needed.

## 5. Artwork and trademarks

- The icon is inspired by NASA's Pioneer and Voyager missions. This project is independent and has no affiliation with or endorsement from NASA.
- *PlayStation*, *PlayStation 2* and *PlayStation Broadband Navigator* are trademarks of Sony Interactive Entertainment Inc. This project has no
  affiliation with or endorsement from Sony. No proprietary Sony files are distributed.

## Keeping this file up to date

`tests/test_licenses.py` fails if a package is added to the Portable lock without being listed here.
