# 🚀 Nexus Sonda — Overview & Architecture

**Nexus Sonda** is an all-in-one Linux utility (GUI + CLI) to download, verify, flash, non-destructively update, and maintain PSBBN drives (`HYBRID_APA_EXFAT` and `PURE_APA_NATIVE`), with integrated **Iris** structural diagnostics, **Orbit Manager PS2** (native Linux AppImage + auto cover converter), and **Orbit LUNA Edition** (Wine) support.

---

## 📦 Repository Layout

- **GUI & CLI Entrypoints:** `gui/launcher.py`, `bin/nexus-sonda`, `lib/sonda.sh`
- **Flashing, Inspection & Verification Core:** `lib/goldendisk.sh`, `lib/iris.py`, `lib/fetch_release.py`, `lib/osdetect.sh`
- **Drive Maintenance, Artwork & ExtraLab:** `lib/notrash.sh` (*Fix Games Unavailable*), `lib/art.sh`, `lib/exfatlab.sh`
- **Localization & Profiles:** `share/lang/{en,es,pt}.lang`, `share/profiles/`

---

## 🛠️ Quick Start

Download the latest **System AppImage** or **Portable AppImage** from the [Releases](../../../releases) page (run as a normal user — do **NOT** use `sudo` to launch the GUI):

- **Option A — AppImage:**
  `chmod +x Nexus-Sonda-v0.5.0-*-x86_64.AppImage && ./Nexus-Sonda-v0.5.0-*-x86_64.AppImage`
- **Option B — Desktop Shortcut:**
  `./Nexus-Sonda-v0.5.0-*-x86_64.AppImage --install-desktop`
- **Option C — CLI Mode:** See [CLI Documentation](CLI.md) for headless usage via `./bin/nexus-sonda`.

---

## ⚖️ License & Legal Disclaimer

- **Nexus Sonda:** Licensed under the **MIT License** (see `../LICENSE`).
- **PSBBN Nexus & Third-Party Components:** PSBBN Nexus is licensed under the **Academic Free License v3.0 (AFL-3.0)** by Danny Nunez (`dnunezx`) and contributors. Third-party tools retain their respective licenses.
- **Trademarks & Proprietary Files:** *PlayStation*, *PlayStation 2*, and *PlayStation Broadband Navigator* are trademarks of Sony Interactive Entertainment Inc. This is an independent community project with no affiliation with or endorsement from Sony or NASA. Icon inspired by NASA's Pioneer lunar missions. Nexus Sonda does not host or distribute proprietary Sony/PlayStation binaries. Use at your own risk.
