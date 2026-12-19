#!/usr/bin/env python3
"""Windows (Win32) platform safety, volume locking & I/O helpers for SSR."""
import ctypes
import os
import re
import string
from ctypes import wintypes

__all__ = [
    "is_os_protected_disk",
    "lower_io_priority",
    "lock_and_dismount_disk_volumes",
    "unlock_and_close_volumes",
    "update_disk_properties",
    "parse_physical_drive_number",
    "is_safe_win32_bus",
    "clean_disk_partitions",
]

def _k32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    k.DeviceIoControl.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.CloseHandle.restype = wintypes.BOOL
    return k

GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3
INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value

FSCTL_LOCK_VOLUME = 0x00090018
FSCTL_UNLOCK_VOLUME = 0x0009001C
FSCTL_DISMOUNT_VOLUME = 0x00090020
IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS = 0x00560000
IOCTL_DISK_UPDATE_PROPERTIES = 0x00070140
IDLE_PRIORITY_CLASS = 0x00000040


def parse_physical_drive_number(dev_path: str) -> int:
    m = re.match(r"^\\\\\.\\PhysicalDrive(\d+)$", dev_path.strip(), re.IGNORECASE)
    if not m:
        raise ValueError(f"invalid_win32_physical_drive:{dev_path}")
    return int(m.group(1))


def lower_io_priority() -> None:
    if os.name != "nt":
        return
    try:
        k32 = _k32(); k32.CreateFileW.restype = wintypes.HANDLE
        h = k32.GetCurrentProcess()
        k32.SetPriorityClass(h, IDLE_PRIORITY_CLASS)
    except Exception:
        pass


def _get_drive_disk_numbers(letter: str) -> set[int]:
    if os.name != "nt":
        return set()
    k32 = _k32(); k32.CreateFileW.restype = wintypes.HANDLE
    vol_path = "\\\\.\\" + letter.rstrip(":\\") + ":"
    h = k32.CreateFileW(
        vol_path,
        0,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        0,
        None,
    )
    if h == INVALID_HANDLE_VALUE or not h:
        return set()
    try:
        out_buf = ctypes.create_string_buffer(256)
        bytes_ret = wintypes.DWORD(0)
        ok = k32.DeviceIoControl(
            h,
            IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS,
            None,
            0,
            out_buf,
            ctypes.sizeof(out_buf),
            ctypes.byref(bytes_ret),
            None,
        )
        if not ok or bytes_ret.value < 16:
            return set()
        count = int.from_bytes(out_buf.raw[0:4], "little")
        disks = set()
        for i in range(min(count, 8)):
            off = 8 + i * 24
            if off + 4 <= bytes_ret.value:
                disks.add(int.from_bytes(out_buf.raw[off : off + 4], "little"))
        return disks
    finally:
        k32.CloseHandle(h)


def is_os_protected_disk(dev_path: str) -> tuple[bool, str]:
    try:
        target_num = parse_physical_drive_number(dev_path)
    except ValueError as e:
        return True, str(e)

    if os.name != "nt":
        return False, ""

    sys_letters = {"C"}
    for env_k in ("SystemDrive", "SystemRoot", "ProgramFiles", "ProgramFiles(x86)", "USERPROFILE", "WINDIR"):
        val = os.environ.get(env_k, "")
        if len(val) >= 2 and val[1] == ":" and val[0].isalpha():
            sys_letters.add(val[0].upper())

    for letter in string.ascii_uppercase:
        root = f"{letter}:\\"
        if not os.path.exists(root):
            continue
        disks = _get_drive_disk_numbers(letter)
        if target_num not in disks:
            continue
        if letter in sys_letters:
            return True, f"os_system_drive:{letter}:"
        for marker in ("Windows\\System32", "bootmgr", "EFI\\Microsoft", "pagefile.sys"):
            if os.path.exists(os.path.join(root, marker)):
                return True, f"os_marker_found:{letter}:\\{marker}"

    return False, ""


def _iter_all_volume_paths() -> list[str]:
    k32 = _k32()
    k32.FindFirstVolumeW.argtypes = [wintypes.LPWSTR, wintypes.DWORD]
    k32.FindFirstVolumeW.restype = wintypes.HANDLE
    k32.FindNextVolumeW.argtypes = [wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD]
    k32.FindNextVolumeW.restype = wintypes.BOOL
    k32.FindVolumeClose.argtypes = [wintypes.HANDLE]
    k32.FindVolumeClose.restype = wintypes.BOOL
    buf = ctypes.create_unicode_buffer(1024)
    paths = []
    fh = k32.FindFirstVolumeW(buf, 1024)
    if fh != INVALID_HANDLE_VALUE and fh:
        try:
            while True:
                v = buf.value.rstrip(chr(92))
                if v:
                    paths.append(v)
                if not k32.FindNextVolumeW(fh, buf, 1024):
                    break
        finally:
            k32.FindVolumeClose(fh)
    if not paths:
        for letter in string.ascii_uppercase:
            paths.append(chr(92)*2 + "." + chr(92) + letter + ":")
    return paths


def _vol_belongs_to_disk(k32, vol_path: str, disk_num: int) -> bool:
    h = k32.CreateFileW(vol_path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE | 4, None, OPEN_EXISTING, 0, None)
    if h == INVALID_HANDLE_VALUE or not h:
        return False
    try:
        out_buf = ctypes.create_string_buffer(256)
        bytes_ret = wintypes.DWORD(0)
        ok = k32.DeviceIoControl(h, IOCTL_VOLUME_GET_VOLUME_DISK_EXTENTS, None, 0, out_buf, 256, ctypes.byref(bytes_ret), None)
        if not ok or bytes_ret.value < 16:
            return False
        count = int.from_bytes(out_buf.raw[0:4], "little")
        for i in range(min(count, 8)):
            off = 8 + i * 24
            if off + 4 <= bytes_ret.value and int.from_bytes(out_buf.raw[off : off + 4], "little") == disk_num:
                return True
        return False
    finally:
        k32.CloseHandle(h)



def _set_win_autoplay_suppress(suppress: bool) -> None:
    if os.name != "nt":
        return
    try:
        import subprocess
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        act = "stop" if suppress else "start"
        subprocess.run(["sc", act, "ShellHWDetection"], capture_output=True, timeout=4, creationflags=flags)
    except Exception:
        pass

def lock_and_dismount_disk_volumes(disk_num: int) -> list:
    if os.name != "nt":
        return []
    k32 = _k32()
    k32.CreateFileW.restype = wintypes.HANDLE
    handles = []
    for vol_path in _iter_all_volume_paths():
        if not _vol_belongs_to_disk(k32, vol_path, disk_num):
            continue
        h = k32.CreateFileW(vol_path, GENERIC_READ | GENERIC_WRITE, FILE_SHARE_READ | FILE_SHARE_WRITE | 4, None, OPEN_EXISTING, 0, None)
        if h == INVALID_HANDLE_VALUE or not h:
            continue
        dummy = wintypes.DWORD(0)
        if not k32.DeviceIoControl(h, FSCTL_LOCK_VOLUME, None, 0, None, 0, ctypes.byref(dummy), None):
            k32.CloseHandle(h)
            unlock_and_close_volumes(handles)
            raise OSError(f"volume_lock_busy:{vol_path}:err={ctypes.get_last_error()}")
        k32.DeviceIoControl(h, FSCTL_DISMOUNT_VOLUME, None, 0, None, 0, ctypes.byref(dummy), None)
        handles.append(h)
    return handles


def unlock_and_close_volumes(handles: list) -> None:
    _set_win_autoplay_suppress(False)
    if os.name != "nt":
        return
    k32 = _k32(); k32.CreateFileW.restype = wintypes.HANDLE
    dummy = wintypes.DWORD(0)
    for h in handles:
        try:
            k32.DeviceIoControl(h, FSCTL_UNLOCK_VOLUME, None, 0, None, 0, ctypes.byref(dummy), None)
        except Exception:
            pass
        try:
            k32.CloseHandle(h)
        except Exception:
            pass


def update_disk_properties(disk_handle) -> None:
    if os.name != "nt" or not disk_handle:
        return
    k32 = _k32(); k32.CreateFileW.restype = wintypes.HANDLE
    dummy = wintypes.DWORD(0)
    k32.DeviceIoControl(disk_handle, IOCTL_DISK_UPDATE_PROPERTIES, None, 0, None, 0, ctypes.byref(dummy), None)

IOCTL_STORAGE_QUERY_PROPERTY = 0x002D1400
SAFE_WIN32_BUS_TYPES = {1: "SCSI", 7: "USB", 12: "SD", 13: "MMC", 15: "VIRTUAL"}


def is_safe_win32_bus(dev_path: str) -> tuple[bool, str]:
    if os.name != "nt":
        return True, ""
    try:
        parse_physical_drive_number(dev_path)
    except ValueError as e:
        return False, str(e)
    k32 = _k32()
    k32.CreateFileW.restype = wintypes.HANDLE
    h = k32.CreateFileW(dev_path, 0, FILE_SHARE_READ | FILE_SHARE_WRITE | 4, None, OPEN_EXISTING, 0, None)
    if h == INVALID_HANDLE_VALUE or not h:
        return False, f"bus_probe_open_failed:{ctypes.get_last_error()}"
    try:
        query = (0).to_bytes(4, "little") + (0).to_bytes(4, "little") + (0).to_bytes(4, "little")
        out_buf = ctypes.create_string_buffer(64)
        bytes_ret = wintypes.DWORD(0)
        ok = k32.DeviceIoControl(h, IOCTL_STORAGE_QUERY_PROPERTY, query, len(query), out_buf, 64, ctypes.byref(bytes_ret), None)
        if not ok or bytes_ret.value < 29:
            return False, f"bus_query_failed:{ctypes.get_last_error()}"
        removable = bool(out_buf.raw[24])
        bus_type = out_buf.raw[28]
        if bus_type == 1 and not removable:
            return False, "unsafe_fixed_scsi_bus:1"
        if bus_type not in SAFE_WIN32_BUS_TYPES:
            return False, f"unsafe_bus_type:{bus_type}"
        return True, SAFE_WIN32_BUS_TYPES[bus_type]
    finally:
        k32.CloseHandle(h)


def clean_disk_partitions(disk_num: int) -> None:
    if os.name != "nt":
        return
    import subprocess
    import time
    dev_path = f"\\\\.\\PhysicalDrive{disk_num}"
    prot, reason = is_os_protected_disk(dev_path)
    if prot:
        raise PermissionError(reason or "os_protected_disk")
    safe, bus_info = is_safe_win32_bus(dev_path)
    if not safe:
        raise PermissionError(bus_info)
    _set_win_autoplay_suppress(True)
    r = subprocess.run(
        ["diskpart"],
        input=f"select disk {disk_num}\nclean\nexit\n",
        text=True,
        capture_output=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if r.returncode != 0:
        raise OSError(f"diskpart_clean_failed:{r.returncode}")
    time.sleep(0.5)
