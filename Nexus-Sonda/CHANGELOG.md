# Changelog

All notable changes are documented here. Format: [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) ·
Versioning: [Semantic Versioning](https://semver.org/) (pre-releases: `-alpha.N` → `-beta.N` → `-rc.N`).

## [Unreleased]

Work towards 0.6.0 *LOI Protocol* (Windows towards stable). Internal alpha and beta builds are not published; the first public version of this line will be `0.6.0-rc.1`.

### Added
- **`--lorri`** (`nexus-sonda --lorri <image|disk> [--reference IMG] [--confirm-name DEV] [--backup-dir DIR] [--json]`): `lorri` is now reachable from the command line of the program and of the Windows executable (normal and frozen, same output and exit codes). It still looks only unless the exact device name is typed again. It asks for privileges only for a disk, not for an image file. Not in the graphical interface yet. Checked on Windows 11 with virtual disks: system disk refused (exit 6), healthy Nexus VHD `ok`, VHD with its first 4096 bytes zeroed `needs_reference`, and a real repair that gave back a byte-identical header, an untouched APA zone and exFAT, intact files and a clean `chkdsk`. Tests: `tests/test_lorri_cli.py`.
- **`apacheck`** (`lib/apacheck.py`, read-only, command line): says whether an APA chain (disk or image) that other PS2 tools (such as hdl_dump) would reject because of partitions smaller than 128 MiB could be made acceptable **without losing data**: `possible_free`, `possible_unused`, `possible_with_data_loss` or `not_possible` (with the reason), per group of partitions. It writes nothing; the repair itself is not implemented yet. Tested with the real chains of Nexus, Definitive and Renavi 0.1.1/0.1.2 and with invented cases (lone small partition, tail, game sub-partitions, slot not fully covered). `lorri` is now listed in the Windows executable's hidden imports (apacheck imports it); it is still not reachable from the program.
- **`lorri` only names the Nexus edition when it is one.** The report has `edition` (`nexus`, `custom` or `not_found`); a healthy header of any other layout (Definitive, Renavi) says "Header is healthy (profile: custom)" and nothing is touched. Found on real disks: the "profile" Iris reports only says which checksum formula fits, not the edition, so lorri now calls it `checksum_formula`.
- **Tests with real chains** (`tests/test_real_chains.py`): the APA chains measured on real Nexus (1 TB SSD), Definitive (HDD with one game) and Renavi 0.1.1/0.1.2 disks walk without hard problems, `__mbr`'s `prev` is always the start of the last partition (a game's sub-partition when one is installed), and the strict rules (what other PS2 tools such as hdl_dump require) give the verdicts seen on real hardware.
- **`lorri`** (`lib/lorri.py`, first version, command line only, not yet in the binaries or the GUI): looks at a hybrid Nexus disk and, only in one case, repairs it: a header (first 4096 bytes) that is exactly zero after a disk vanished in the middle of an update. It never opens a system disk, a partition or a read-only disk (checked before reading anything); with a healthy header it says so and does nothing; it only offers the repair when the exFAT is where the Nexus layout puts it, validates and has exactly the expected length. The repair rebuilds sector 0 in memory from a reference image that is only read, saves a dated copy of the 4096 bytes first, needs the device name typed again, writes 512 bytes and checks the result. It also walks the disk's APA chain (signature, checksum and links of every header) and takes the header's `prev` field (start of the last partition) from the disk, because it changes when a game is installed; if the chain does not check out it refuses and touches nothing. Tests: `tests/test_lorri.py`.
- **Reference material is now credited** in `share/licenses/THIRD_PARTY_NOTICES.md` (section 4) and the cover page: the sources we read to understand the formats (APA-Jail, the APA checksum article, exFAT and its `exfatprogs` checker, `hdl_dump`). Nothing from them is included. Test: `tests/test_licenses.py`.
- REX never copies `System Volume Information` or `$RECYCLE.BIN` (root of the exFAT) to the image.
- **REX on Windows** (`devkit/rex.py`, for developers, still not part of the binaries): reads a physical drive (`\\.\PhysicalDriveN`) read-only through the engine's sector-aligned reader, needs an administrator terminal, unmounts nothing and refuses an output on any volume of the drive being read. Regular image files work on Windows too. Tests simulate the Windows path on Linux and check the output is byte-identical.

- **New logo.** A probe in orbit with the Moon below it, in a single blue palette that stays readable at 16 px. Icons are shipped for the window, the launcher and the Windows `.exe` (`.ico` with 16 to 256 px).
- **`docs/ABOUT_THE_NAME.md`**: a short page on where the name and the codenames come from.
- **`--dry-run` says what it would write.** An update simulation reports how much of the system area it would write, that Partition 3 is not touched (where it starts and its size) and that the drive must not be used until the update has finished; a flash simulation says it would erase the drive. In `--json` the new fields are `destroys_existing_data`, `will_write_bytes`, `partition3_untouched`, `partition3_start_sector`, `partition3_sectors` (update) and `image_bytes` (flash); the contract is additive, so `schema_version` stays 2. The new module `lib/dryrun.py` is listed in the Windows build (`hiddenimports`), and a test now fails if a local module that others import is missing from that list. Tests: `tests/test_dryrun.py` and two lab tests with loop devices.
- **Double-click on a card does what its button does.** In the flashing tab, a double-click on a card (Universal, Definitive, Custom) presses that card's own button (*Download & Flash*, *Download / Launch official*, or *Flash local image*): same flow, same confirmations, nothing new is written without them. It is ignored while an operation is running, and a second trigger within 1.5 s (a triple click) is dropped. The *Extra Resources* cards (Fix Trash, PSXCore) work the same way. Tests: `tests/test_card_double_click.py`.

### Changed

- **The test suite no longer fills `/tmp`.** Tests keep their temporary folder only when they fail (`pytest.ini`, `tmp_path_retention_policy = failed`). The whole suite used about 12 GiB of `/tmp`, so on a machine with a RAM-backed `/tmp` of 7-8 GiB the last tests failed with `Disk quota exceeded`; it now peaks at about 2 GiB and leaves nothing behind.

- **`lorri` messages.** The confirmation message no longer says "Only 512 bytes" (on Windows the device layer writes the whole 4096-byte head, which is the same content because sectors 1-7 are already zero): it says the first sector of the header changes. The backup file is named `lorri-backup-PhysicalDrive1-<date>.bin` instead of `lorri-backup-__._PhysicalDrive1-<date>.bin`. Comments of `lib/lorri.py` and `lib/apacheck.py` are now in English (the code is unchanged).

- **Language convention.** Code comments, docstrings, documentation and messages are written in English; Spanish and Portuguese are kept for the interface (`share/lang`) and the translated READMEs.

- **Extra Resources cards highlight under the pointer**, with the same blue border as the cards of the flashing tab. The *PSBBN Nexus* card text is shorter ("Downloads the official PSBBN Nexus images and flashes them."). Tests: `tests/test_extras_hover.py`.

- **The desktop icon is refreshed when it changes.** The copy used by the launcher (`~/.local/share/icons/...`) was replaced only if the file looked newer; it is now compared by content, uses a 256 px version, and the desktop icon cache is asked to refresh. A new logo shows up after the next run instead of keeping the old one.
- **Sharper window icon.** The sidebar and window icons were made by dropping pixels from the 512 px logo, which looked jagged (more on Windows). Smooth pre-scaled versions (32 to 128 px) are now shipped in `share/icons/` and the right one is chosen from the screen scale (100 %, 150 %, 200 %). If they are missing the old behaviour is used. New module `gui/icon_sizes.py`, test `tests/test_icon_sizes.py`.

- **The GUI explains a disconnection in plain words.** When the drive stops responding or is unplugged during a flash or an update (`[Errno 5] Input/output error`, `[Errno 19]`, Windows error 1167 or 55), the error window used to show the raw text (`dd_update_or_verify_failed:OSError:...`). It now says what happened, whether Partition 3 was touched, that the drive must not be used until the update is run again (or flashed again), and to try another USB port or cable. Texts in English, Spanish and Portuguese. Tests: `tests/test_flash_errors.py`.

### Fixed
- **`lorri` and `apacheck` could not read an image file on Windows.** They opened every target through the raw-device layer, which on Windows only understands `\\.\PhysicalDriveN`, so `nexus-sonda --lorri image.img` and `apacheck image.img` ended with `invalid_win32_physical_drive`. Image files are now read as plain files on every platform (`lorri.open_reader`); disks go through the raw-device layer as before. Found by the first run of their tests on the Windows runner of the CI. Tests: `tests/test_lorri.py` (`TestImageFilesDoNotNeedTheRawDeviceLayer`, small images, run on Windows too).
- **Five REX tests failed on the Windows runner of the CI (tests only, the program was fine).** Three wizard tests check the Linux flow (unmounting partitions) but the wizard decides by the host, so on Windows it correctly skipped the unmount; they now ask for the Linux flow explicitly. Two tests simulate Windows by deleting `os.pread` and `os.geteuid`, which do not exist there; they now accept that.
- **The CI tests of `lorri` and `apacheck` took minutes on Windows.** They build multi-GB "sparse" images, which are not sparse on NTFS (each is really filled with zeros). Those tests now run on Linux only; Windows is covered by the lab tests on virtual disks and by small simulated tests of the Windows branch of the guard (`TestGuardWindowsBranch`: system drive, unsafe bus, volume and partition paths).
- **The GUI did not start from the source code on Python 3.10 and 3.11.** One line in `gui/app.py` (the address used to ask GitHub for the latest version) used the same quote inside an f-string, which only Python 3.12 accepts. The resulting text is exactly the same. A new test (`tests/test_min_python_syntax.py`) looks for that pattern in `gui`, `lib`, `bin` and `devkit`. Checked by hand: the GUI opens and the cards respond on Python 3.10, 3.11, 3.12, 3.13 and 3.14. The binaries were not affected (Python 3.12).
- **The cards (Flashing and Extra Resources tabs) did nothing on Python 3.13 and later** (found on Python 3.14 with Tk 8.6). Python 3.13 added a method called `busy` to every Tk widget, and the tabs forward to the app what they do not have; `busy` now existed, was a method and was always true, so clicks, double clicks, the refresh button and the cache buttons thought an operation was running. Both tabs now read `busy` from the app. Tests: `tests/test_tab_busy.py`; also checked by hand on Python 3.14 with Tk 9.0 on a virtual display. The Windows binary is not affected (it ships Python 3.12).
- **`--fix-checksum` on Windows** failed at the very end with `'_WinRawStreamAdapter' object has no attribute 'flush'` (present since 0.5.0, found on a VHD). The warning about experimental Windows support no longer prints twice.
- The GUI now recognises Windows error 433 (`NO_SUCH_DEVICE`) as a disconnected drive and shows the plain-language message.

- **Fix Trash and Create PSXCore only act on a Nexus drive.** If no Nexus drive was found they let you pick any folder, so on Windows they could clean or create files on the system drive (found in the alpha.1 Windows tests). Now a target is accepted only if it is not on the system volume, its volume is exFAT labelled NEXUS and its root has at least two of the PSBBN folders; otherwise nothing is changed and a message explains why. They always act on the root of the drive, never on a subfolder. New module `gui/nexus_target.py` (listed in the Windows build), tests `tests/test_nexus_target.py`. Fix Trash on Linux (`lib/notrash.sh`) already only worked on the mounted `nexus` volume.

## [0.5.0] — *Iris Tribute*

First stable release of the 0.5 line. It contains everything listed under 0.5.0-rc1, rc2 and rc3 below, plus the changes in this section. Status: Linux is stable; `--update-sys` (update) is marked experimental in the interface; the Windows build ships inside the release as a preview and is not yet considered stable.

### Added

- **Third-party notices.** New `share/licenses/THIRD_PARTY_NOTICES.md` (shipped inside the programs, the Windows zip and the AppImage) listing what each binary carries and under which license, the PSXCore attribution (Danny Nunez, AFL-3.0) and the artwork and trademark notices. New `share/licenses/AFL-3.0.txt`: the complete AFL-3.0 text that `PSXCore-LICENSE.txt` refers to, which was missing. `tests/test_licenses.py` keeps the notices in step with the pinned packages.

### Fixed

- **Windows: an interrupted update no longer leaves the drive without a partition table.** While writing, Windows keeps the first 4096 bytes (the header) as zeros on the drive and seals it at the end; if the update was interrupted or failed, that header was not restored and the drive was left without a table (`UNKNOWN OR NON APA`) even though the data of Partition 3 was intact. `--update-sys` now keeps the original header when it opens the drive and puts it back if the update does not complete. Found on hardware (Ctrl+C at 36 %). Tests: `tests/test_rawdev_win32_sim.py::TestKeepHead`.
- **Ctrl+C no longer shows a technical traceback.** Interrupting an operation (update or flash) from the command line now prints a short message (what was touched and what to repeat) and exits with code 130. The launcher no longer kills the writing process after 0.25 s: it lets it finish its cleanup. Tests: `tests/test_interrupt.py` and the SIGINT interruption of the lab test.
- **Self-update no longer offers pre-releases to users of a stable version.** A stable version is only offered stable versions; users of a release candidate or beta still see pre-releases and the stable version that follows. A release marked as pre-release on GitHub counts as one. Pre-release numbers with two digits now sort correctly (`rc.10` after `rc.9`). Test: `tests/test_self_update_channel.py`.
- **Self-update on Linux offered the wrong AppImage variant.** The update check took the first `.AppImage` of the release, so a user of the System AppImage could be offered the Portable one (and the other way round, depending on the order of the release's files). It now offers the variant in use, taken from the file name of the running AppImage (System if it cannot tell). Windows, the SHA-256 check and the download location are unchanged. Test: `tests/test_self_update_asset.py`.
- **`--update-sys` on Linux: an interrupted update could leave Partition 3 with the wrong size in the partition table.** The first 4 KiB of the image (MBR and APA header) were written first and the drive's own Partition 3 entry was only put back at the end, so a cut, Ctrl+C, `SIGTERM` or I/O error in between left the entry with the image's much smaller size: the data was not overwritten, but the partition looked truncated and repeating the update did not repair it. The first 4 KiB are now kept in memory and written last, already with the drive's own entry (the Windows device already worked this way), so an interrupted update leaves the partition table and Partition 3 untouched and repeating the update completes it. Found with a loop-device simulation; not reported by any user. Linux only; flashing and Windows are unchanged.

## [0.5.0-rc3]

### Changed

- **Portable AppImage: Tk is now the real Xft build.** The rc2 Portable AppImage shipped Tk `noxft` (the build recipe's `tk=*=*xft*` glob also matched `noxft`), so on systems using it the GUI fell back to X core fonts and did not render the interface icons. The Portable AppImage now bundles Tk 8.6.13 `xft`.
- Removed 41 unused interface strings from the three language files (no code referenced them).
- `--help` now lists `--bench-mib` (it was documented in `docs/CLI.md` only).
- `--diag` now redacts user names in paths (`/media/<user>/...`, `/home/<user>/...`, `/Users/<user>/...`, and `SONDA_TMPDIR`) so a report can be pasted into an issue without leaking the account name. Still read-only and without serial numbers. Test: `tests/test_diag_privacy.py`.
- Extraction of `.xz`/`.tar.gz`/`.7z` images uses a temporary directory next to the source image (override with `SONDA_TMPDIR`) instead of the system temp directory (which may be RAM), checks free space (`insufficient_temp_space`) and calls `fsync` every 64 MiB.
- Downloads to the image cache call `fsync`/`fadvise` every 64 MiB so dirty pages stay bounded on slow adapters.

### Fixed

- **The folder layout of a flashed drive was not always the developer's.** The flash used to keep the label and the folders that the target drive already had (merged with the layout of the image), so a folder left over from an old test was carried into every later flash. Nothing is inherited from the old volume any more: the new exFAT has exactly the label and folders of the template, of the image's own exFAT or of the profile, in that order. The user picks a drive to flash a PSBBN image on and is warned that its data is erased. Side effect: on a target with a 160 GiB or larger volume the old reader silently ignored the existing folders; that no longer matters.
- **Folders in a directory that spans several clusters were ignored beyond the first cluster** (for example 44 of 309 folders in a test volume). The reader now follows the FAT chain (or the contiguous run of `NoFatChain` directories), with hard limits (4096 folders, depth 16, 128 MiB read) so a damaged volume cannot stall a flash.
- **An image that carries its own Partition 3 could not finish a flash:** the final audit assumed Partition 3 always starts after the end of the image and failed with `final_audit_failed:p3_overlaps_system_region` (and `SONDA_VERIFY_REOPEN=1` compared the re-created volume against the image). The system region now ends where the image's own Partition 3 begins.
- **Windows: `--detect` printed nothing when the output of `nexus-sonda.exe` was redirected.** In the frozen executable it ran in a child process that does not inherit the redirection; it now runs in the same process, like the flash actions (output and exit codes unchanged; Linux unaffected).
- Windows executables no longer embed stale `__pycache__` files from the build machine (they carried absolute build paths).
- `--diag` reports `no_media_or_zero_size` instead of an empty benchmark when the device has no media (empty card reader).
- `--diag` on Windows: the adapter query now sends a full 12-byte `STORAGE_PROPERTY_QUERY` and reports `open_failed:<winerr>` / `ioctl_failed:<winerr>` instead of an empty `adapter` block (it returned `{}` on all four test adapters).
- Final audit: the exFAT primary-vs-backup boot region comparison ignores VolumeFlags and PercentInUse (the same fields the boot checksum excludes), which Windows updates when it mounts the new volume. Found on Windows hardware: the audit reported `exfat_backup_mismatch` on a flash that had written and verified correctly. A real difference in any other byte is still detected.

### Added

- **Windows tester kit without executables, in the repository.** `testkit/windows/Nexus-Sonda-windows-testkit.zip` holds the guided script, the tester guide, `summarize.py` and a `VERSION` file; testers take the executables of the same version from the release and check them against `SHA256SUMS.txt`. It is rebuilt by `lanzadera.sh` (`packaging/windows/make-testkit-zip.sh`, deterministic) and a test fails if it is out of date. The kit with executables is no longer attached to the release: it stays as a workflow artifact (`diagnostics-windows`), so the release page only lists what ordinary users download.
- **Integrated images: the developer's folder layout is copied.** If an APA image places an exFAT Partition 3 inside the image and that volume contains folders, the folders and sub-folders (and the volume label) are read from the verified written copy and used as the layout for the re-created volume, exactly like a `--tpl` template, so no JSON/BIN file and no question to the user are needed. Files are never copied. Precedence: `--tpl` > image layout > built-in profile layout. The JSON result gains `folders_source` (`template` / `image` / `profile`) and the progress stream `STEP:IMAGE_LAYOUT:<n>` (both additive; Contract v2 unchanged). Official images, which do not contain Partition 3, behave exactly as before.
- **REX, a tool to build integrated images (`devkit/rex.py`, Linux).** Trims the exFAT of a drive or image that already carries APA + folders to the last cluster in use and keeps the folders, so integrators can produce an image that Iris recognizes and flashes with its own layout. Interactive mode (no arguments, in a terminal): lists non-system drives, validates the choice with Iris, offers to unmount the selected drive (plain `umount`, only after a yes) and writes the image; non-interactive mode takes a source and `--image`/`--blob`. The source is read-only, the output is never overwritten, must be a regular file and may not live on the drive being read; under `sudo` the output belongs to the invoking user. Not part of the binaries. Documented in `docs/DEVELOPERS.md` section 8.
- **A folder is the signal, a file is not.** Iris `--detect` reports a new additive field `part3_has_folders` (true when the exFAT index holds at least one folder; the volume label, loose files and hidden/system folders are ignored). The GUI only skips the profile/template question when the image has folders: a hybrid image whose exFAT is empty or holds only loose files now asks for a JSON/BIN template or the Nexus profile. `part3_has_data` keeps its meaning. Compressed images: pure APA is still flashed straight from the archive (a `.zip` is not decompressed); a hybrid archive (`.zip`, `.xz`, `.7z`, `.tar.gz`) is decompressed to a temporary file next to it (or in `SONDA_TMPDIR`), Iris runs again on the extracted `.img`, and only then does the GUI decide: folders found, it flashes copying them; none, it asks for the Nexus profile or a JSON/BIN. The temporary file is removed afterwards.
- **Official builds on GitHub Actions** (`.github/workflows/build.yml`): tests on Linux and Windows, the Windows executables and both AppImages are built on GitHub-hosted runners with pinned actions, hash-pinned Python dependencies and SHA-256-checked packaging tools. Releases are created as drafts, with `SHA256SUMS.txt` and a build-provenance attestation.
- Windows executables carry a version resource (`ProductName` `nexus-sonda`, `ProductVersion` from `VERSION`).
- `packaging/linux/build-appimage.sh` and `packaging/linux/portable-python.lock`: non-interactive, reproducible AppImage build (the lock pins the exact Python/Tk packages, including the Xft Tk build).
- `docs/CODE_SIGNING_POLICY.md` and `docs/RELEASING.md`.
- `packaging/windows/make-diagnostics-zip.sh`: assembles `Nexus-Sonda-v<version>-windows-diagnostics.zip` (both executables plus the Windows test kit); the workflow publishes it with each release.
- **`SONDA_XFER_KIB`** (Windows, experimental, default unchanged at 64): KiB per `WriteFile`, 16-512. The four tested adapters all report a 512 KiB maximum transfer; the knob exists to measure whether larger writes help fast SSD/HDD bridges. Not a recommendation: large writes were the original cause of bridge disconnects.
- Windows: the final audit reads through an unbuffered handle when the adapter allows it, so it sees the medium and not the OS cache.
- Writes reuse a single buffer (no per-chunk allocations), keeping memory flat on large images.

### Already present in the rc2 binaries (not listed in the rc2 notes)

- **exFAT formatter: wrong directory-entry checksum in ~7-9 % of formats.** The 16-bit rotating checksum (and the name hash) kept the carry above bit 15 between steps instead of truncating to 16 bits as the exFAT specification requires. Depending on the format timestamp, one folder record of the new volume got a wrong checksum, so `fsck.exfat` exited `4` ("the checksum of a file is wrong") and the OS could refuse or repair that folder. Found on a USB SSD where freshly flashed media failed `fsck.exfat` intermittently; reproduced offline with `fsck.exfat` 1.2.2 and fixed. Regression test: `tests/test_exfat_checksum.py`. Media flashed with earlier builds may carry the defect; reflashing (not `--update-sys`, which keeps the data partition) removes it.
- **`nexus-sonda-cli.exe`** (Windows): the same program built as a console application, for terminals and scripts. `nexus-sonda.exe` stays the windowed (GUI) build, which prints nothing to a terminal unless its output is redirected. Both are listed in `SHA256SUMS.txt`.
- **`IO_EVENT:slow_chunk`**: when one 8 MiB window of the write loop takes 1 s or more, the time is split into source read, hash and device write (plus the slowest single device call). Added after multi-second pauses seen during writes on a USB SSD showed no slow `WriteFile`/flush call.
- **`IO_EVENT:` diagnostics (Windows)**: every retried transient I/O error and every read/write/flush that takes 1 s or longer is reported on stderr (at most 40 lines per run). Silent on a healthy run. Added to find the cause of multi-second pauses seen on one USB SSD.
- **`--diag DEVICE`**: read-only diagnostic report (JSON; no serial numbers) with platform, drive info, relevant settings, a bounded read benchmark (MB/s, worst 4 MiB latency) and, on Windows, the adapter's maximum transfer length. Meant to be attached to hardware reports. `--bench-mib N` sets the sample (1-512, default 64). `--out FILE` also writes the report as UTF-8 directly (avoids shell redirection quirks on Windows).
- **`SONDA_VERIFY_REOPEN=1`** (opt-in, default off): after writing, compares image and medium again through a brand-new handle (direct, uncached read on Windows; falls back to a normal read if the bridge rejects it). Mismatch exits `4` (`verification_failed:reopen_off_X_of_T`). Emits `STEP:VERIFY_REOPEN`.
- **Final read-back audit** after every flash and update (`STEP:FINAL_AUDIT`): a fresh read-only handle, with the block cache invalidated on Linux, re-reads the MBR entry of partition 3 and the exFAT boot region (primary vs backup copy, boot checksum, volume length) and confirms that the APA checksum is valid. A failure exits with code `4` (`final_audit_failed`). Disable with `SONDA_FINAL_CHECK=0`.
- Linux: the target block device is opened with `O_EXCL`, so a mounted or claimed device fails with exit `6` (`device_busy`) instead of being written under a live filesystem, and automounters cannot grab it during the write.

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
