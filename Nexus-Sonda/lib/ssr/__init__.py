#!/usr/bin/env python3
# [EASTER EGG - ssr] Moon_Bit=1 ssr --orbit | [SSR] snapping 0b10101 photos | [DTR] *click-clack... whirr... seek-seek*
"""
SSR (Solid-State Recorder) — Pure-Python Cross-Platform Block & Filesystem Engine
for PSBBN Nexus Sonda (Linux & Windows).
"""
import os

__all__ = [
    "IS_WINDOWS",
    "open_raw_device",
    "is_os_protected_disk",
    "lower_io_priority",
    "read_mbr_partition3",
    "expand_mbr_partition3",
    "restore_mbr_partition3",
    "format_exfat_partition",
    "format_size_human",
    "list_physical_disks",
]

IS_WINDOWS = (os.name == "nt")

if IS_WINDOWS:
    from .platform_win import is_os_protected_disk, lower_io_priority
else:
    from .platform_posix import is_os_protected_disk, lower_io_priority

from .rawdev import open_raw_device
from .mbr import read_mbr_partition3, expand_mbr_partition3, restore_mbr_partition3
from .exfat import format_exfat_partition
from .disks import format_size_human, list_physical_disks
