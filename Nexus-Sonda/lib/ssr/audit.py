#!/usr/bin/env python3
"""Read-only final audit of a freshly flashed drive (SSR). Never writes."""
import struct

from .exfat import _exfat_vbr_checksum
from .mbr import read_mbr_partition3

__all__ = ["audit_final_state"]


# exFAT: VolumeFlags (106-107) y PercentInUse (112) quedan fuera del checksum de arranque porque el
# sistema operativo los actualiza al montar el volumen; no son una discrepancia real con la copia de seguridad.
_VOLATILE = (106, 107, 112)


def _mask_volatile(region: bytes) -> bytes:
    b = bytearray(region)
    for i in _VOLATILE:
        b[i] = 0
    return bytes(b)


def audit_final_state(raw_dev, hybrid: bool, dev_sectors: int, min_p3_start: int = 0, compare_backup: bool = True) -> list[str]:
    """Return a list of problems found on the medium (empty list = consistent).

    raw_dev must be a FRESH read-only handle (see rawdev drop_cache). For a hybrid APA+exFAT
    layout it checks the MBR entry of partition 3 and the exFAT boot region (primary vs backup,
    boot checksum, volume length). Pure APA layouts have no MBR/exFAT part to audit here.
    """
    if not hybrid:
        return []
    probs: list[str] = []
    sec0 = raw_dev.read_at(0, 512)
    if len(sec0) < 512:
        return ["short_read_sector0"]
    if sec0[510:512] != b"\x55\xAA":
        return ["mbr_signature"]
    start, size, _ptype = read_mbr_partition3(sec0)
    if start <= 0 or size <= 0:
        return ["p3_empty"]
    if start < min_p3_start:
        probs.append("p3_overlaps_system_region")
    if start + size > dev_sectors:
        return probs + ["p3_beyond_device"]
    vbr = raw_dev.read_at(start * 512, 24 * 512)
    if len(vbr) < 24 * 512:
        return probs + ["short_read_exfat_boot_region"]
    if vbr[3:11] != b"EXFAT   ":
        return probs + ["exfat_signature"]
    if vbr[510:512] != b"\x55\xAA":
        probs.append("exfat_boot_signature")
    if compare_backup and _mask_volatile(vbr[: 12 * 512]) != _mask_volatile(vbr[12 * 512 : 24 * 512]):
        probs.append("exfat_backup_mismatch")
    if _exfat_vbr_checksum(vbr[: 11 * 512]) != struct.unpack_from("<I", vbr, 11 * 512)[0]:
        probs.append("exfat_boot_checksum")
    if struct.unpack_from("<Q", vbr, 72)[0] > size:
        probs.append("exfat_length_exceeds_partition")
    return probs
