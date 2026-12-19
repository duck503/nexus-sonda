#!/usr/bin/env python3
"""Cross-platform physical disk enumeration (Linux & Windows) for SSR."""
import json
import os
import subprocess

from .platform_posix import is_os_protected_disk as _posix_protected
from .platform_win import is_os_protected_disk as _win_protected

__all__ = ["format_size_human", "list_physical_disks"]

IS_WINDOWS = (os.name == "nt")

def format_size_human(size_bytes: int) -> str:
    if size_bytes <= 0:
        return "0 B"
    units = ("B", "KB", "MB", "GB", "TB", "PB")
    val = float(size_bytes)
    idx = 0
    while val >= 1000.0 and idx < len(units) - 1:
        val /= 1000.0
        idx += 1
    return f"{val:.1f} {units[idx]}" if idx > 0 else f"{int(val)} B"

def _collect_mounts(node: dict) -> list[str]:
    mps: list[str] = []
    mp = node.get("mountpoint")
    if mp:
        mps.append(str(mp))
    for ch in node.get("children") or []:
        mps.extend(_collect_mounts(ch))
    return mps

def _list_linux_disks(include_system: bool) -> list[dict]:
    out: list[dict] = []
    try:
        raw = subprocess.check_output(
            ["lsblk", "-Jb", "-o", "NAME,PATH,SIZE,MODEL,SERIAL,TRAN,RM,TYPE,RO,MOUNTPOINT"],
            text=True,
            stderr=subprocess.DEVNULL,
        )
        data = json.loads(raw)
    except Exception:
        return out

    for dev in data.get("blockdevices") or []:
        if str(dev.get("type", "")) != "disk":
            continue
        path = str(dev.get("path") or f"/dev/{dev.get('name', '')}")
        name = str(dev.get("name") or os.path.basename(path))
        if name.startswith(("loop", "ram", "zram", "sr", "fd")):
            continue
        try:
            size_b = int(dev.get("size") or 0)
        except Exception:
            size_b = 0
        if size_b <= 0:
            continue

        mps = _collect_mounts(dev)
        prot, reason = _posix_protected(path)
        is_sys = bool(prot)
        if not is_sys:
            for m in mps:
                if m in ("/", "/boot", "/boot/efi", "/home", "/var", "/usr") or m.startswith("/snap"):
                    is_sys = True
                    reason = f"mounted_system:{m}"
                    break

        if is_sys and not include_system:
            continue

        out.append(
            {
                "path": path,
                "name": name,
                "size_bytes": size_b,
                "size_human": format_size_human(size_b),
                "model": str(dev.get("model") or "Generic Disk").strip(),
                "serial": str(dev.get("serial") or "").strip(),
                "transport": str(dev.get("tran") or "unknown").upper(),
                "removable": bool(dev.get("rm")),
                "read_only": bool(dev.get("ro")),
                "is_system": is_sys,
                "system_reason": reason,
                "mountpoints": mps,
            }
        )
    return out

def _win32_probe_drive(num: int) -> dict | None:
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    INVALID = wintypes.HANDLE(-1).value
    path = rf"\\.\PhysicalDrive{num}"
    h = k32.CreateFileW(path, 0x80000000, 0x00000003, None, 3, 0, None)
    if h == INVALID or not h:
        h = k32.CreateFileW(path, 0, 0x00000003, None, 3, 0, None)
    if h == INVALID or not h:
        return None
    try:
        size_b = 0
        out_len = ctypes.create_string_buffer(8)
        br = wintypes.DWORD(0)
        if k32.DeviceIoControl(h, 0x0007405C, None, 0, out_len, 8, ctypes.byref(br), None) and br.value >= 8:
            size_b = int.from_bytes(out_len.raw[:8], "little")
        if size_b <= 0:
            geom = ctypes.create_string_buffer(64)
            if k32.DeviceIoControl(h, 0x000700A0, None, 0, geom, 64, ctypes.byref(br), None) and br.value >= 32:
                size_b = int.from_bytes(geom.raw[24:32], "little")
        if size_b <= 0:
            return None
        # IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400 (StorageDeviceProperty = 0, PropertyStandardQuery = 0)
        q_in = ctypes.create_string_buffer(12)
        q_out = ctypes.create_string_buffer(512)
        model = f"PhysicalDrive{num}"
        bus = "USB"
        bus_map = {1: "SCSI", 2: "ATAPI", 3: "ATA", 7: "USB", 8: "RAID", 11: "SATA", 12: "SD", 13: "MMC", 17: "NVME"}
        if k32.DeviceIoControl(h, 0x002D1400, q_in, 12, q_out, 512, ctypes.byref(br), None) and br.value >= 36:
            raw = q_out.raw[:br.value]
            prod_off = int.from_bytes(raw[16:20], "little")
            bus_id = int.from_bytes(raw[28:32], "little")
            bus = bus_map.get(bus_id, "UNKNOWN")
            if 0 < prod_off < len(raw):
                prod = raw[prod_off:].split(b"\x00", 1)[0].decode("ascii", "ignore").strip()
                if prod:
                    model = prod
        from .platform_win import _get_drive_disk_numbers
        letters = [f"{lt}:" for lt in "ABCDEFGHIJKLMNOPQRSTUVWXYZ" if os.path.exists(f"{lt}:\\") and num in _get_drive_disk_numbers(lt)]
        prot, reason = _win_protected(path)
        return {
            "path": path,
            "name": f"PhysicalDrive{num}",
            "size_bytes": size_b,
            "size_human": format_size_human(size_b),
            "model": model,
            "serial": "",
            "transport": bus,
            "removable": bus in ("USB", "SD", "MMC", "1394"),
            "read_only": False,
            "is_system": bool(prot),
            "system_reason": reason,
            "mountpoints": letters,
        }
    finally:
        k32.CloseHandle(h)

def _list_windows_disks(include_system: bool) -> list[dict]:
    out: list[dict] = []
    for num in range(16):
        info = _win32_probe_drive(num)
        if not info:
            continue
        if info["is_system"] and not include_system:
            continue
        out.append(info)
    return out

def list_physical_disks(include_system: bool = False) -> list[dict]:
    if IS_WINDOWS:
        return _list_windows_disks(include_system=include_system)
    return _list_linux_disks(include_system=include_system)
