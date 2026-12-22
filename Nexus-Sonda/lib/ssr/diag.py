#!/usr/bin/env python3
"""Read-only diagnostic report for a target drive (SSR). Never writes; no serial numbers; user names in paths are redacted."""
import os
import re
import struct
import sys
import time

from .disks import list_physical_disks
from .rawdev import FLUSH_EVERY, open_raw_device

__all__ = ["collect_diag", "parse_adapter_descriptor", "build_adapter_query"]

_ENV_KEYS = ("SONDA_FLUSH_MIB", "SONDA_FINAL_CHECK", "SONDA_VERIFY_REOPEN", "SONDA_TMPDIR", "DPI_FACTOR")
_DROP = {"serial", "serial_number", "SERIAL"}


_USER_ROOTS = ("run/media", "media", "home", "Users", "mnt/c/Users")
_USER_PATH = re.compile(r"^(/(?:" + "|".join(_USER_ROOTS) + r")/)[^/\\]+")


def _redact_path(p):
    """Oculta el nombre de usuario en las rutas de montaje y de carpetas personales para que el informe sea compartible."""
    return _USER_PATH.sub(r"\1<user>", p) if isinstance(p, str) else p


def parse_adapter_descriptor(raw: bytes) -> dict:
    """STORAGE_ADAPTER_DESCRIPTOR: Version, Size, MaximumTransferLength, MaximumPhysicalPages, AlignmentMask."""
    if len(raw) < 20:
        return {}
    ver, size, max_xfer, max_pages, align = struct.unpack_from("<IIIII", raw, 0)
    return {"max_transfer_bytes": max_xfer, "max_physical_pages": max_pages, "alignment_mask": align}


def build_adapter_query() -> bytes:
    """STORAGE_PROPERTY_QUERY completo (12 bytes: PropertyId, QueryType y AdditionalParameters con relleno).
    El driver exige InputBufferLength >= sizeof(STORAGE_PROPERTY_QUERY); 9 bytes dan ERROR_INVALID_PARAMETER."""
    return struct.pack("<II", 1, 0) + b"\x00" * 4   # StorageAdapterProperty=1, PropertyStandardQuery=0


def _win_adapter_limits(path: str) -> dict:
    """IOCTL_STORAGE_QUERY_PROPERTY(StorageAdapterProperty) con un manejador sin acceso a datos."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateFileW.restype = wintypes.HANDLE
    k32.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                                wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    k32.DeviceIoControl.restype = wintypes.BOOL
    k32.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
                                    ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), ctypes.c_void_p]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k32.CreateFileW(path, 0, 0x3, None, 3, 0, None)
    if h is None or h == wintypes.HANDLE(-1).value:
        return {"error": f"open_failed:{ctypes.get_last_error()}"}
    try:
        q = build_adapter_query()
        qb = ctypes.create_string_buffer(q, len(q))
        out = ctypes.create_string_buffer(256)
        br = wintypes.DWORD(0)
        if k32.DeviceIoControl(h, 0x002D1400, qb, len(q), out, 256, ctypes.byref(br), None):
            return parse_adapter_descriptor(out.raw[: br.value]) or {"error": "short_descriptor"}
        return {"error": f"ioctl_failed:{ctypes.get_last_error()}"}
    finally:
        k32.CloseHandle(h)


def _read_bench(dev: str, mib: int) -> dict:
    res: dict = {}
    try:
        with open_raw_device(dev, write=False, direct=True) as rd:
            rd.drop_cache()
            total = min(mib * 1024 * 1024, rd.size_bytes)
            if total <= 0:
                return {"error": "no_media_or_zero_size"}
            step = 4 * 1024 * 1024
            off, worst, t0 = 0, 0.0, time.perf_counter()
            while off < total:
                t1 = time.perf_counter()
                n = min(step, total - off)
                got = rd.read_at(off, n)
                if len(got) != n:
                    res["error"] = f"short_read_at_{off}"
                    break
                worst = max(worst, time.perf_counter() - t1)
                off += n
            el = max(time.perf_counter() - t0, 1e-9)
            res.update({"bytes": off, "mb_per_s": round(off / 1e6 / el, 1), "worst_4mib_ms": round(worst * 1000, 1)})
    except Exception as ex:
        res["error"] = f"{type(ex).__name__}: {ex}"
    return res


def collect_diag(dev: str, bench_mib: int = 64, version: str = "") -> dict:
    info: dict = {
        "schema_version": 2, "status": "ok", "tool_version": version,
        "platform": sys.platform, "python": sys.version.split()[0], "device": dev,
        "flush_mib": FLUSH_EVERY // (1024 * 1024),
        "env": {k: (_redact_path(os.environ[k]) if k == "SONDA_TMPDIR" else os.environ[k]) for k in _ENV_KEYS if k in os.environ},
    }
    try:
        for d in list_physical_disks(include_system=True):
            if str(d.get("path")) == dev:
                info["drive"] = {k: v for k, v in d.items() if k not in _DROP}
                if isinstance(info["drive"].get("mountpoints"), list):
                    info["drive"]["mountpoints"] = [_redact_path(m) for m in info["drive"]["mountpoints"]]
                break
    except Exception as ex:
        info["drive_error"] = f"{type(ex).__name__}"
    if os.name == "nt":
        try:
            info["adapter"] = _win_adapter_limits(dev)
        except Exception as ex:
            info["adapter_error"] = f"{type(ex).__name__}"
    info["read_bench"] = _read_bench(dev, bench_mib)
    return info
