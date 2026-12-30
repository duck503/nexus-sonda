#!/usr/bin/env python3
"""What an operation would write: the summary shown by --dry-run.

No devices or tkinter, so it can be tested. It only describes; it neither decides nor writes."""


def fmt_size(n: int) -> str:
    """Readable size in MiB or GiB (powers of 1024, like the rest of the program)."""
    n = int(n)
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.2f} GiB"
    return f"{n / 1024 ** 2:.1f} MiB"


def update_summary(write_bytes: int, p3_start_sector: int, p3_sectors: int) -> dict:
    """JSON fields of a simulated --update-sys (added to the usual ones, additive contract v2)."""
    return {
        "destroys_existing_data": False,
        "will_write_bytes": int(write_bytes),
        "partition3_untouched": True,
        "partition3_start_sector": int(p3_start_sector),
        "partition3_sectors": int(p3_sectors),
    }


def flash_summary(image_bytes: int) -> dict:
    """Campos JSON de un --flash-clean simulado."""
    return {"destroys_existing_data": True, "image_bytes": int(image_bytes)}


def update_text(dev: str, write_bytes: int, p3_start_sector: int, p3_sectors: int) -> list:
    return [
        f"  Will write: {fmt_size(write_bytes)} of the system area of {dev} (from the start of the drive up to Partition 3).",
        f"  Partition 3 (starts at sector {int(p3_start_sector)}, {int(p3_sectors)} sectors) is NOT touched: your folders and files stay as they are.",
        "  The drive's own Partition 3 entry in the partition table is kept and the PSBBN header checksum is recalculated.",
        "  Do not use the drive until the update has finished. If it is interrupted, run the update again.",
    ]


def flash_text(dev: str, image_bytes: int) -> list:
    return [
        f"  Will ERASE {dev}: write the image ({fmt_size(image_bytes)}), then expand and format Partition 3 as exFAT.",
        "  All existing data on the drive will be lost.",
    ]
