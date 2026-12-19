#!/usr/bin/env python3
"""Surgical MBR Partition 3 reader & expander (2 TiB 32-bit limit) for SSR."""
import struct

__all__ = ["MAX_MBR_SECTORS", "read_mbr_partition3", "expand_mbr_partition3", "restore_mbr_partition3"]

MAX_MBR_SECTORS = 0xFFFFFFFF  # 4,294,967,295 sectors (~2 TiB)
P3_OFFSET = 446 + 2 * 16


def read_mbr_partition3(sec0: bytes | bytearray) -> tuple[int, int, int]:
    if len(sec0) < 512 or sec0[510:512] != b"\x55\xAA":
        raise ValueError("invalid_mbr_signature")
    _boot, _s_chs, ptype, _e_chs, start_lba, size_lba = struct.unpack_from("<B3sB3sII", sec0, P3_OFFSET)
    return start_lba, size_lba, ptype


def expand_mbr_partition3(sec0: bytearray, disk_total_sectors: int, ptype: int = 0x07, min_start_lba: int = 0) -> tuple[int, int]:
    start_lba, _old_sz, old_tp = read_mbr_partition3(sec0)
    if start_lba <= 0:
        max_end = max(2048, min_start_lba)
        for idx in range(4):
            if idx == 2:
                continue
            _b, _sc, pt, _ec, st, sz = struct.unpack_from("<B3sB3sII", sec0, 446 + idx * 16)
            if pt != 0 and st > 0 and sz > 0:
                max_end = max(max_end, st + sz)
        # Align start_lba to 2048-sector (1 MiB) boundary
        start_lba = ((max_end + 2047) // 2048) * 2048
    usable_end = min(disk_total_sectors, MAX_MBR_SECTORS)
    if usable_end <= start_lba + 40960:
        raise ValueError("disk_too_small_for_part3")
    new_size = usable_end - start_lba
    eff_type = ptype if ptype else (old_tp or 0x07)
    struct.pack_into("<B3sB3sII", sec0, P3_OFFSET, 0x00, b"\xFE\xFF\xFF", eff_type, b"\xFE\xFF\xFF", start_lba, new_size)
    return start_lba, new_size


def restore_mbr_partition3(sec0: bytearray, start_lba: int, size_lba: int, ptype: int = 0x07) -> None:
    if len(sec0) < 512 or sec0[510:512] != b"\x55\xAA":
        raise ValueError("invalid_mbr_signature")
    struct.pack_into("<B3sB3sII", sec0, P3_OFFSET, 0x00, b"\xFE\xFF\xFF", ptype, b"\xFE\xFF\xFF", start_lba, size_lba)
