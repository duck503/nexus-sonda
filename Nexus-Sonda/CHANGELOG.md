# Changelog

All notable changes are documented here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) ·
Versioning: [Semantic Versioning](https://semver.org/) (pre-releases: `-alpha.N` → `-beta.N` → `-rc.N`).

## [0.5.0-rc2]

### Fixed

- **Codename restored:** `VERSION` carries `| Iris Tribute` again, so the window title shows version and codename.
- **Windows: downloaded Nexus `.zip` stayed in the cache.** The archive was deleted while still open (Windows cannot delete open files); it is now deleted after being closed.
- **Cache picker opened blank:** the selection variable was garbage-collected; the picker now shows the preselected entry.
- **Windows UI size:** every size (Small/Medium/Large) rendered one step larger than on Linux. Windows now uses a shifted scale (Small = smaller than before, Medium = the previous Small, Large = the previous Medium, window sizes included). `UI_ADJUST` remains as an optional fine-tuning knob (default `1.0`).
- **Official-repository link of the Nexus card did nothing** (the card id did not match the URL key); it now opens the Nexus repository.
- **Update (`--update-sys`) failing with exit `4` near 80 %** when the image is shorter than the system region: progress stalled and verification failed late. The image length is now checked up front and the verifier reports the exact failing offset (`off_<n>_of_<total>`, `head_off_<n>`, `tail_off_<n>`, `short_read_off_<n>`); a truncated source stream reports `image_truncated:wrote_<x>_of_<y>`.
- **Translations:** `GUI_UPD_DL_DONE` was a multi-line value that the line-based loader truncated in all three languages; seven keys used by the GUI (`GUI_CANCEL`, `GUI_EXT_PICK_NEXUS`, `GUI_EXT_PSXCORE_{T,D,B,EXISTS,DONE}`) were missing from `en/es/pt.lang`.
- **Hard-coded Spanish in the GUI:** ~70 dialog titles, messages, buttons and status lines (update/flash confirmations, cache dialog, download status, error mapping, trash cleaner, dependency check, sudo/confirm dialogs) now go through `tr()` with English defaults and `en/es/pt` entries. `tr()` now expands `\n` escapes itself. Drive tags are language-neutral internal markers (`[FREE]`, `[OS PROTECTED]`) defined once in `gui/config.py`.
- **Code duplication:** one `make_pill_btn` (was defined three times), one NEXUS-volume lookup (was duplicated in `tab_extras.py`), one zip-member selector in `dtr.py`.

### Added

- `SECURITY.md`: official-binaries policy, hash verification, private vulnerability reporting.
- `image_shorter_than_system_region` human-readable message; empty archives now fail with `zip_empty`.
- Tests: `tests/test_i18n.py` (key parity, placeholders, every `tr()` key defined), `tests/test_rawdev_win32_sim.py` (Win32 raw I/O against an in-memory fake `kernel32`).
- Documentation: `docs/WINDOWS.md`, rewritten `docs/CLI.md` and `docs/DEVELOPERS.md` (Contract v2, error-code reference, scripting examples), README/PORTADA aligned with the current Python code base and multiplatform scope.

### Security

- **Update check and self-update now verify TLS certificates** (certifi bundle, system store as fallback). Previously certificate verification was disabled for these requests.
- `packaging/windows/build-from-linux.sh` verifies the Python installer SHA-256 (`PY_SHA256`, or explicit `ALLOW_UNPINNED=1`).
- Fixed `share/profiles/hooks/nexus_psxcore.py` (`uuid4` was undefined); the current engine does not execute `post_hook`.

### Changed — Windows (experimental preview)

The Windows write path has been validated on real hardware (several USB adapters, three microSD cards, two mechanical HDDs and one SSD) as well as on virtual disks and in simulation, but **not** across the full range of USB/SD bridges and solid-state drives in the wild.

- **Win32 raw I/O hardening:** writes in `64 KiB` transfers, `FlushFileBuffers` every `SONDA_FLUSH_MIB` MiB (default `8`), retry **only** transient errors (`21`, `121`, `1110`, `1117`; delays `0.35/1/2.5 s`, device-presence check, re-seek), immediate abort on `1167`/`55`/unknown errors, Sector 0 sealed **only** after a fully successful write.

- **POSIX raw I/O:** `fsync` every `SONDA_FLUSH_MIB` MiB; one bounded retry of idempotent reads on `EIO`.

- **GUI on Windows:** DPI compensation (`DPI_FACTOR=auto|off|<n>`) so the Small/Medium/Large profiles keep the Linux proportions (window, sidebar, buttons, progress bars, cards).

## [0.5.0-rc1] — *Iris Tribute*

Feature and code freeze (Contract v1). Unified Iris inspector, bounded I/O engine, guided Local Image flow, sudo prompt, Iris Diagnostics & Recovery.

## [0.4.0] — *Hello Moon*

Modular GUI, PSBBN Nexus & custom images, `--update-nexus`, Artwork sync, Portable mode, ExtraLab.

*(Earlier history: see README → Release Milestones.)*
