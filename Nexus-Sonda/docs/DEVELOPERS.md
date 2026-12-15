# Nexus Sonda — Developer & Integrator Guide (Contract v1)

**Nexus Sonda** provides a modular, non-interactive Linux backend (`bin/nexus-sonda`, `lib/goldendisk.sh`, `lib/dtr.py`, `lib/iris.py`, `lib/osdetect.sh`) designed to be embedded or invoked by third-party frontends, installers without reimplementing low-level MBR/APA partition logic, bounded I/O, or OS drive safety checks.

All machine-readable outputs conform to **Contract v1 (`"schema_version": 1`)**.

---

## 1. Architecture & Module Responsibilities

| Module                                 | Role                                                                                                                                             | Interface                                    |
|:-------------------------------------- |:------------------------------------------------------------------------------------------------------------------------------------------------ |:-------------------------------------------- |
| **`bin/nexus-sonda`** (`lib/sonda.sh`) | Unified CLI entrypoint routing read-only diagnostics and write operations                                                                        | CLI (`--json`, `--plain`, `--human`)         |
| **`lib/goldendisk.sh`**                | Orchestrates pre-flight safety, partitioning (`sfdisk`), `exFAT` formatting, profile hooks, and APA checksum finalization                        | CLI (`--json`, `--plain`, `--human`)         |
| **`lib/dtr.py`**                       | *Voyager Digital Tape Recorder*: bounded `8 MiB` streaming writer, single-pass SHA-256, `strict`/`fast` verification, and MBR geometry validator | Python API & CLI (`write`, `verify`, `geom`) |
| **`lib/iris.py`**                      | Streaming MBR/APA/exFAT inspector and Sector 0 APA checksum repair engine                                                                        | Python API (`__all__`) & CLI                 |
| **`lib/osdetect.sh`**                  | Multi-layer OS protection blocking active Linux/Windows/EFI/swap drives                                                                          | CLI (`--json`, `--plain`)                    |

---

## 2. Progressive CLI Integration Workflow

Third-party frontends should follow a 3-stage pipeline:

### Stage 1 — Target Safety & Image Inspection (Read-Only)

```bash
# 1. Verify target drive does not host an active OS (exit 0 = free, exit 6 = blocked)
./lib/osdetect.sh --json /dev/sdX

# 2. Inspect source image or drive layout (Hybrid APA+exFAT vs Pure APA Native)
python3 ./lib/iris.py --inspect --json sample.img.xz
```

### Stage 2 — Pre-Flight Simulation (`--dry-run`)

Validates target block device, logical sector size (`512` bytes), capacity, profile compatibility, and partition geometry without unmounting or writing any sectors:

```bash
sudo ./bin/nexus-sonda --flash --img sample.img --dev /dev/sdX --verify fast --dry-run --json
```

### Stage 3 — Execution (`--confirm --json`)

```bash
# Clean flash with fast verification (~2s head + mid + tail check)
sudo ./bin/nexus-sonda --flash --img sample.img --dev /dev/sdX --verify fast --confirm --json

# Clean flash with strict bit-for-bit full SHA-256 verification
sudo ./bin/nexus-sonda --flash --img sample.img --dev /dev/sdX --verify strict --confirm --json

# Non-destructive system update (preserves Partition 3 exFAT user data)
sudo ./bin/nexus-sonda --update --img sample.img --dev /dev/sdX --verify fast --confirm --json
```

---

## 3. JSON v1 Schema & Real-Time Progress Stream

When `--json` is passed, **progress events** are emitted line-by-line on `stderr` so frontends can drive progress bars smoothly, while the **final JSON v1 object** is printed on `stdout`:

### `stderr` Progress Protocol

```text
STEP:EXTRACT_IMG
PROGRESS:15% | 1200/8000 MB
PROGRESS:100% | 8000/8000 MB
VERIFYING_HASH
STEP:EXPAND_FORMAT
STEP:FOLDERS_APA
```

### `stdout` Success Response (`schema_version: 1`)

```json
{
  "schema_version": 1,
  "status": "ok",
  "action": "flash-clean",
  "profile": "nexus",
  "device": "/dev/sdX",
  "part3": "/dev/sdX3",
  "checksum": "0x...",
  "verify_mode": "fast",
  "image_sha256": "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855",
  "disk_sha256": "fast_verified"
}
```

*(In `--verify strict` mode, `disk_sha256` contains the full 64-character SHA-256 hex digest of the written bytes).*

### `stdout` Error Response (`schema_version: 1`)

```json
{
  "schema_version": 1,
  "status": "error",
  "code": 6,
  "error_code": "os_detected:/dev/sda",
  "message": "Operation blocked: target drive contains an active operating system."
}
```

### Standardized Exit Codes

| Code    | Category              | Typical Causes                                                                            |
|:-------:|:--------------------- |:----------------------------------------------------------------------------------------- |
| **`0`** | Success               | Operation or `--dry-run` completed cleanly                                                |
| **`2`** | CLI / Confirmation    | Invalid flag, unsupported `--verify` mode, or missing `--confirm`                         |
| **`3`** | Validation / Geometry | Image not found, non-APA header, invalid/multi-file archive (`no_img_in_archive`, `multiple_files_in_archive`), profile mismatch, target too small, or geometry mismatch |
| **`4`** | I/O / Verification    | Write error or SHA-256 mismatch (`strict` or `fast`)                                      |
| **`5`** | Partition / Format    | `sfdisk` expansion failure, `mkfs.exfat` failure, or Partition 3 mount error              |
| **`6`** | Safety Block          | Active OS drive (`osdetect.sh`), read-only media (`RO=1`), or busy mounted volume         |

---

## 4. Python Module API (`lib/iris.py` & `lib/dtr.py`)

Both modules are pure Python 3 standard-library components (`sys.path.insert(0, "lib")`):

```python
import iris
import dtr

# 1. Inspect an image (.img, .xz, .zip, .7z, .gz) or block device
report = iris.inspect_target("sample.img.xz")
assert report["schema_version"] == 1
print(report["architecture"], report["profile"], report["checksum_status"])

# 2. Bounded 8 MiB streaming write + single-pass SHA-256
write_info = dtr.write_stream("sample.img", "/dev/sdX", report_progress=True)

# 3. Fast or strict post-write verification
verify_info = dtr.verify_written(
    "sample.img",
    "/dev/sdX",
    total_bytes=write_info["written_bytes"],
    mode="fast",
    precomputed_img_sha=write_info["image_sha256"],
)
assert verify_info["ok"] is True
```

---

### Partition 3 (`exFAT`) Data Detection (`part3_present`, `part3_has_data`, `part3_label`)

For `HYBRID_APA_EXFAT` targets, `lib/iris.py` (`--detect`, `--inspect`, or `inspect_target()`) performs a read-only check (without mounting or requiring `sudo` on `.img` files) and exposes three fields in the JSON v1 response:

```json
{
  "schema_version": 1,
  "architecture": "HYBRID_APA_EXFAT",
  "part3_present": true,
  "part3_has_data": true,
  "part3_label": "nexus"
}
```

| `part3_present` | `part3_has_data` | Meaning | Recommended Pre-Flash Action |
|:---:|:---:|:---|:---|
| `false` | `false` | Trimmed image (APA system only) or `PURE_APA_NATIVE` | Proceed directly with `--flash-clean` |
| `true` | `false` | Full hybrid image with an empty `exFAT` Partition 3 (or empty folders only) | Proceed directly with `--flash-clean` (standard folders are recreated automatically) |
| `true` | `true` | Pre-populated hybrid image containing user files in Partition 3 | Warn the user before formatting to offer bounded backup/restore or explicit wipe confirmation |

---

## 5. Adding Declarative Distribution Profiles (`share/profiles/`)

New PSBBN distributions can be added declaratively without modifying core scripts by placing a JSON profile in `share/profiles/<id>.json`:

```json
{
  "id": "custom-distro",
  "title": "Custom PSBBN Distribution",
  "repo": "owner/repository",
  "editions": [
    { "id": "Default", "label": "Default Release" }
  ],
  "data_partition": {
    "label": "nexus",
    "cluster_bytes": 32768,
    "folders": ["DVD", "CD", "POPS", "VCD", "ART", "APPS", "CFG", "CHT", "THM", "VMC"]
  }
}
```

*(For `PURE_APA_NATIVE` layouts without an `exFAT` Partition 3, `goldendisk.sh` automatically preserves the native MBR partition table intact).*

---

## 6. Automated Hardware-Free Test Suite

Run the built-in test suite anytime to validate `dtr.py`, `iris.py`, and `goldendisk.sh` safety gates using temporary dummy images in `/tmp`:

```bash
python3 tests/test_engine.py
```
