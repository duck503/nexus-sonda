#!/usr/bin/env python3
"""Que escribiria una operacion: el resumen que muestra --dry-run.

Sin dispositivos ni tkinter, para poder probarlo. Solo describe; no decide nada ni escribe."""


def fmt_size(n: int) -> str:
    """Tamano legible en MiB o GiB (potencias de 1024, como el resto del programa)."""
    n = int(n)
    if n >= 1024 ** 3:
        return f"{n / 1024 ** 3:.2f} GiB"
    return f"{n / 1024 ** 2:.1f} MiB"


def update_summary(write_bytes: int, p3_start_sector: int, p3_sectors: int) -> dict:
    """Campos JSON de un --update-sys simulado (se suman a los de siempre, contrato v2 aditivo)."""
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
