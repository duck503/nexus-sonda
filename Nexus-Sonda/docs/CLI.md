# Nexus Sonda — Technical CLI & Progressive Integration Reference

Nexus Sonda can be operated completely headless (without a GUI) from the terminal, automated in scripts, or integrated as standalone modules (`goldendisk.sh`, `dtr.py`, `iris.py`, `osdetect.sh`, `exfatlab.sh`, `notrash.sh`, `art.sh`, `fetch_release.py`).

All commands support machine-readable output (`--json` with `"schema_version": 1`, `--plain`, or `--quiet`), simulation (`--dry-run`), and explicit safety confirmation (`--confirm`).

---

## 1. Progressive Workflow — Step-by-Step Examples

### Step 1 — Pre-Flight Drive & Image Inspection (Read-Only, Zero Risk)

```bash
# 1. Verify target block device does not host an active OS (exit 0 = safe, exit 6 = blocked)
./lib/osdetect.sh /dev/sdX
./lib/osdetect.sh --json /dev/sdX

# 2. Fast profile & architecture detection (.img, .img.xz, .zip, .7z, .tar.gz, or /dev/sdX)
./bin/nexus-sonda --detect sample.img.xz

# 3. Full structural MBR/APA/exFAT inspection
./bin/nexus-sonda --inspect sample.img.xz
python3 ./lib/iris.py --inspect --json /dev/sdX
```

### Step 2 — Dry-Run Simulation (`--dry-run`, Zero Writes)

Runs the entire validation pipeline (device check, OS protection, logical sector size `512` bytes, capacity, profile match, and partition geometry) without unmounting or writing any sectors:

```bash
sudo ./bin/nexus-sonda --flash --img sample.img --dev /dev/sdX --verify fast --dry-run --json
sudo ./bin/nexus-sonda --update --img sample.img --dev /dev/sdX --verify strict --dry-run --json
```

### Step 3 — Production Execution (`--confirm`)

> **WARNING:** Raw disk operations require `sudo` / root privileges and `--confirm` in non-interactive mode. Replace `/dev/sdX` with your actual target drive.

```bash
# Option A: Clean flash with fast verification (~2s head + mid + tail check)
sudo ./bin/nexus-sonda --flash --img sample.img --dev /dev/sdX --verify fast --confirm

# Option B: Clean flash with strict full SHA-256 bit-for-bit verification (default)
sudo ./bin/nexus-sonda --flash --img sample.img --dev /dev/sdX --verify strict --confirm --json

# Option C: Non-destructive system update (preserves Partition 3 exFAT user data)
sudo ./bin/nexus-sonda --update --img sample.img --dev /dev/sdX --verify fast --confirm

# Option D: Repair APA Sector 0 checksum only
sudo ./bin/nexus-sonda --fix-checksum --dev /dev/sdX --confirm
```

---

## 2. General CLI & Desktop Integration Flags

```bash
./bin/nexus-sonda --gui               # Launch graphical interface (default)
./bin/nexus-sonda --install-desktop   # Register desktop menu shortcut & icon
./bin/nexus-sonda --launch-definitive # Clone/update and run official PSBBN Definitive
./bin/nexus-sonda --version           # Print current version
./bin/nexus-sonda --help              # Show full CLI help
```

---

## 3. Standalone Module Reference (`lib/`)

| Exit Code | Meaning                                                                               |
|:---------:|:------------------------------------------------------------------------------------- |
| **`0`**   | Success (`status: "ok"`)                                                              |
| **`2`**   | Unknown argument, invalid `--verify` mode, or missing `--confirm`                     |
| **`3`**   | Image not found, non-APA image, profile mismatch, or target drive too small           |
| **`4`**   | Raw write error or SHA-256 verification failure (`strict` or `fast`)                  |
| **`5`**   | Partition expansion (`sfdisk`) or `exFAT` formatting failure                          |
| **`6`**   | Target drive blocked (`osdetect.sh` OS partition detected, read-only, or busy volume) |

In `HYBRID_APA_EXFAT` images, `iris.py` (`--detect` / `--inspect` with `--json`) also reports `part3_present`, `part3_has_data`, and `part3_label` in read-only mode so scripts can warn or back up user files before running `--flash` (which formats Partition 3).

See **[Developer & Integrator Guide](DEVELOPERS.md)** for Python API integration (`iris.py`, `dtr.py`), JSON v1 schemas, and declarative distribution profiles.

---

## 4. Profile Selection & Legacy Compatibility Aliases

You can select a target profile explicitly with `--profile <auto|nexus|definitive|custom>` or use the built-in compatibility aliases:

```bash
# Explicit profile selection
sudo ./bin/nexus-sonda --flash --profile nexus --img sample.img --dev /dev/sdX --confirm
sudo ./bin/nexus-sonda --update --profile custom --img sample.img --dev /dev/sdX --confirm

# Built-in compatibility aliases
sudo ./bin/nexus-sonda --flash-nexus --img sample.img --dev /dev/sdX --confirm
sudo ./bin/nexus-sonda --flash-custom --img sample.img --dev /dev/sdX --confirm
sudo ./bin/nexus-sonda --update-nexus --img sample.img --dev /dev/sdX --confirm
sudo ./bin/nexus-sonda --update-custom --img sample.img --dev /dev/sdX --confirm
sudo ./bin/nexus-sonda --fix-nexus --dev /dev/sdX --confirm
sudo ./bin/nexus-sonda --fix-definitive --dev /dev/sdX --confirm
```
