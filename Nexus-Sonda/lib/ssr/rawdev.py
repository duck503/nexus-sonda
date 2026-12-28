#!/usr/bin/env python3
"""Raw block device I/O with 8 MiB page-aligned mmap buffers (Linux & Windows)."""
import ctypes
import errno
import mmap
import os
import sys
import stat
import time
from ctypes import wintypes

__all__ = ["CHUNK_BYTES", "SECTOR_BYTES", "PosixRawDevice", "Win32RawDevice", "open_raw_device"]

CHUNK_BYTES = 8 * 1024 * 1024
SECTOR_BYTES = 512


def _env_mib(name: str, default: int, lo: int = 1, hi: int = 64) -> int:
    try:
        v = int(os.environ.get(name, "") or default)
    except ValueError:
        v = default
    return max(lo, min(hi, v))


def _env_kib(name: str, default: int, lo: int = 16, hi: int = 512) -> int:
    """KiB por WriteFile; multiplo de 4 KiB. Tope 512 KiB (el limite que reportan los puentes probados)."""
    try:
        v = int(os.environ.get(name, "") or default)
    except ValueError:
        v = default
    return (max(lo, min(hi, v)) // 4) * 4


# Cada cuantos bytes escritos se fuerza un flush. Acota lo que queda pendiente en la cache del
# puente USB/UAS (Windows) o del kernel (Linux). Ajustable sin recompilar: SONDA_FLUSH_MIB (1..64).
FLUSH_EVERY = _env_mib("SONDA_FLUSH_MIB", 8) * 1024 * 1024
IO_STEP = 64 * 1024                     # maximo por ReadFile/WriteFile
STALL_SECONDS = 1.0                     # una operacion mas lenta que esto se registra como IO_EVENT:stall
_now = time.perf_counter
_events = 0


def _io_event(msg: str) -> None:
    """Linea de diagnostico en stderr (aditiva en el contrato v2; los consumidores ignoran lo desconocido).
    Acotada a 40 por ejecucion para no inundar el log."""
    global _events
    if _events >= 40:
        return
    _events += 1
    try:
        sys.stderr.write(f"IO_EVENT:{msg}\n"); sys.stderr.flush()
    except Exception:
        pass


RETRY_DELAYS = (0.35, 1.0, 2.5)         # reintentos ante errores transitorios (segundos)
WIN_ERR_TRANSIENT = frozenset({21, 121, 1110, 1117})   # NOT_READY, SEM_TIMEOUT, MEDIA_CHANGED, IO_DEVICE
WIN_ERR_GONE = frozenset({55, 1167})                   # DEV_NOT_EXIST, DEVICE_NOT_CONNECTED -> abortar ya


class _BaseRawDevice:
    def drop_cache(self) -> None:
        """No-op por defecto; Linux invalida la cache de bloques (ver PosixRawDevice)."""
        return None

    def __init__(self, path: str, write: bool = False):
        self.path = path
        self.write_mode = write
        self.buf = mmap.mmap(-1, CHUNK_BYTES)
        self.mv = memoryview(self.buf)
        self._pos = 0

    def seek(self, offset: int) -> None:
        if offset % SECTOR_BYTES != 0:
            raise ValueError(f"unaligned_seek:{offset}")
        self._seek_impl(offset)
        self._pos = offset

    def read_into_buffer(self, size: int) -> memoryview:
        if size <= 0 or size > CHUNK_BYTES or size % SECTOR_BYTES != 0:
            raise ValueError(f"invalid_read_size:{size}")
        n = self._read_impl(size)
        self._pos += n
        return self.mv[:n]

    def read_at(self, offset: int, size: int) -> bytes:
        self.seek(offset)
        out = bytearray()
        rem = size
        while rem > 0:
            step = min(rem, CHUNK_BYTES)
            aligned = ((step + SECTOR_BYTES - 1) // SECTOR_BYTES) * SECTOR_BYTES
            mv = self.read_into_buffer(aligned)
            if len(mv) == 0:
                break
            out.extend(mv[: min(rem, len(mv))])
            rem -= min(rem, len(mv))
        if getattr(self, "_deferred_head", None) is not None and offset < 4096 and len(out) > 0:
            take = min(4096 - offset, len(out))
            out[:take] = self._deferred_head[offset : offset + take]
        return bytes(out)

    def write_aligned(self, data: bytes | bytearray | memoryview) -> int:
        raw_len = len(data)
        if raw_len == 0:
            return 0
        rem = raw_len % SECTOR_BYTES
        padded_len = raw_len if rem == 0 else raw_len + (SECTOR_BYTES - rem)
        if padded_len > CHUNK_BYTES:
            raise ValueError(f"chunk_exceeds_buffer:{padded_len}")
        self.mv[:raw_len] = data
        if padded_len > raw_len:
            self.mv[raw_len:padded_len] = b"\x00" * (padded_len - raw_len)
        written = self._write_impl(padded_len)
        self._pos += written
        return written

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self._aborted = True   # escritura interrumpida: no sellar el sector 0
        self.close()


class PosixRawDevice(_BaseRawDevice):
    """POSIX raw block device using 8 MiB mmap + fsync + POSIX_FADV_DONTNEED (no O_DIRECT)."""

    def __init__(self, path: str, write: bool = False):
        super().__init__(path, write=write)
        flags = os.O_RDWR if write else os.O_RDONLY
        if write:
            try:
                if stat.S_ISBLK(os.stat(path).st_mode):
                    flags |= os.O_EXCL   # bloque: falla con EBUSY si esta montado o reclamado; impide automontajes durante el volcado
            except OSError:
                pass
        self.fd = os.open(path, flags)
        self._last_fadvise = 0

    @property
    def size_bytes(self) -> int:
        st = os.fstat(self.fd)
        if stat.S_ISBLK(st.st_mode) or stat.S_ISREG(st.st_mode):
            cur = os.lseek(self.fd, 0, os.SEEK_CUR)
            end = os.lseek(self.fd, 0, os.SEEK_END)
            os.lseek(self.fd, cur, os.SEEK_SET)
            return end
        return 0

    def _seek_impl(self, offset: int) -> None:
        os.lseek(self.fd, offset, os.SEEK_SET)

    def _read_impl(self, size: int) -> int:
        base = os.lseek(self.fd, 0, os.SEEK_CUR)
        total = 0
        retries = 0
        while total < size:
            try:
                chunk = os.read(self.fd, size - total)
            except OSError as e:
                # EIO transitorio (p.ej. reset UAS del kernel): leer es idempotente, se puede reintentar.
                if e.errno != errno.EIO or retries >= 2:
                    raise
                retries += 1
                time.sleep(float(retries))
                os.lseek(self.fd, base + total, os.SEEK_SET)
                continue
            if not chunk:
                break
            self.mv[total : total + len(chunk)] = chunk
            total += len(chunk)
        return total

    def _write_impl(self, size: int) -> int:
        total = 0
        while total < size:
            n = os.write(self.fd, self.mv[total:size])
            if n <= 0:
                raise OSError("posix_write_failed")
            total += n
        self._since_flush = getattr(self, "_since_flush", 0) + total
        if self._since_flush >= FLUSH_EVERY:
            self.flush()   # un fallo de fsync NO se reintenta: aborta
            self._since_flush = 0
        return total

    def drop_cache(self) -> None:
        """Invalida la cache de bloques del dispositivo (BLKFLSBUF) para que las lecturas salgan del medio."""
        try:
            import fcntl
            fcntl.ioctl(self.fd, 0x1261, 0)   # BLKFLSBUF
        except (ImportError, OSError):
            pass

    def flush(self) -> None:
        if getattr(self, "fd", None) is None or not self.write_mode:
            return
        os.fsync(self.fd)
        try:
            os.posix_fadvise(self.fd, 0, 0, os.POSIX_FADV_DONTNEED)
        except (AttributeError, OSError):
            pass

    def close(self) -> None:
        if getattr(self, "fd", None) is not None:
            try:
                if self.write_mode:
                    self.flush()
            finally:
                os.close(self.fd)
                self.fd = None
        if getattr(self, "mv", None) is not None:
            self.mv.release()
            self.mv = None
        if getattr(self, "buf", None) is not None:
            self.buf.close()
            self.buf = None


def _win_k32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.DeviceIoControl.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    k.DeviceIoControl.restype = wintypes.BOOL
    k.SetFilePointerEx.argtypes = [wintypes.HANDLE, ctypes.c_int64, ctypes.POINTER(ctypes.c_int64), wintypes.DWORD]
    k.SetFilePointerEx.restype = wintypes.BOOL
    k.ReadFile.argtypes = [wintypes.HANDLE, wintypes.LPVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    k.ReadFile.restype = wintypes.BOOL
    k.WriteFile.argtypes = [wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD, ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
    k.WriteFile.restype = wintypes.BOOL
    k.FlushFileBuffers.argtypes = [wintypes.HANDLE]
    k.FlushFileBuffers.restype = wintypes.BOOL
    k.CloseHandle.argtypes = [wintypes.HANDLE]
    k.CloseHandle.restype = wintypes.BOOL
    return k

class Win32RawDevice(_BaseRawDevice):
    """Win32 PhysicalDrive raw device using FILE_FLAG_NO_BUFFERING + volume locking."""

    GENERIC_READ = 0x80000000
    GENERIC_WRITE = 0x40000000
    FILE_SHARE_READ = 0x00000001
    FILE_SHARE_WRITE = 0x00000002
    OPEN_EXISTING = 3
    FILE_FLAG_NO_BUFFERING = 0x20000000
    FILE_FLAG_WRITE_THROUGH = 0x80000000
    INVALID_HANDLE_VALUE = wintypes.HANDLE(-1).value
    IOCTL_DISK_GET_LENGTH_INFO = 0x0007405C

    def __init__(self, path: str, write: bool = False, clean: bool = True, direct: bool = False, keep_head: bool = False):
        super().__init__(path, write=write)
        self._keep_head = bool(keep_head and write)   # actualizacion: si no se completa, la cabecera ORIGINAL vuelve al disco
        self._orig_head = None
        self._complete = False
        from .platform_win import (
            _set_win_autoplay_suppress,
            clean_disk_partitions,
            lock_and_dismount_disk_volumes,
            parse_physical_drive_number,
        )

        self.disk_num = parse_physical_drive_number(path)
        self._deferred_head = bytearray(4096) if write else None
        if write:
            if clean:
                clean_disk_partitions(self.disk_num)
            else:
                _set_win_autoplay_suppress(True)
        self.vol_handles = lock_and_dismount_disk_volumes(self.disk_num) if write else []
        k32 = _win_k32(); k32.CreateFileW.restype = wintypes.HANDLE
        access = (self.GENERIC_READ | self.GENERIC_WRITE) if write else self.GENERIC_READ
        # direct=True (solo lectura): NO_BUFFERING, la lectura sale del medio y no de la cache del sistema
        flags = self.FILE_FLAG_WRITE_THROUGH if write else (self.FILE_FLAG_NO_BUFFERING if direct else 0)
        self.handle = k32.CreateFileW(
            path,
            access,
            self.FILE_SHARE_READ | self.FILE_SHARE_WRITE | 0x00000004,
            None,
            self.OPEN_EXISTING,
            flags,
            None,
        )
        if self.handle == self.INVALID_HANDLE_VALUE or not self.handle:
            from .platform_win import unlock_and_close_volumes
            unlock_and_close_volumes(self.vol_handles)
            raise OSError(f"win32_open_failed:{path}:err={ctypes.get_last_error()}")
        if write:
            dummy = wintypes.DWORD(0)
            # FSCTL_ALLOW_EXTENDED_DASD_IO = 0x00090083
            k32.DeviceIoControl(self.handle, 0x00090083, None, 0, None, 0, ctypes.byref(dummy), None)
            if self._keep_head:
                b_addr = ctypes.addressof(ctypes.c_char.from_buffer(self.buf))
                self._seek_impl(0)
                self._transfer(k32, False, b_addr, 4096, 0)
                self._orig_head = bytes(self.mv[:4096])
                self._seek_impl(0)     # el puntero del handle manda: dejarlo donde estaba al abrir

    def mark_complete(self) -> None:
        """Quien escribe avisa de que la operacion termino bien: al cerrar se sella la cabecera NUEVA."""
        self._complete = True

    @property
    def size_bytes(self) -> int:
        k32 = _win_k32(); k32.CreateFileW.restype = wintypes.HANDLE
        out_buf = ctypes.create_string_buffer(8)
        bytes_ret = wintypes.DWORD(0)
        ok = k32.DeviceIoControl(
            self.handle,
            self.IOCTL_DISK_GET_LENGTH_INFO,
            None,
            0,
            out_buf,
            8,
            ctypes.byref(bytes_ret),
            None,
        )
        if not ok or bytes_ret.value < 8:
            return 0
        return int.from_bytes(out_buf.raw[:8], "little")

    def _seek_impl(self, offset: int) -> None:
        k32 = _win_k32(); k32.CreateFileW.restype = wintypes.HANDLE
        new_pos = ctypes.c_int64(0)
        ok = k32.SetFilePointerEx(self.handle, ctypes.c_int64(offset), ctypes.byref(new_pos), 0)
        if not ok:
            raise OSError(f"win32_seek_failed:{offset}")

    # Maximo por WriteFile (puentes USB-SD / USB3-SATA). Por defecto 64 KiB; SONDA_XFER_KIB solo para experimentos.
    last_call_max = 0.0   # llamada WriteFile/ReadFile mas lenta desde que se puso a 0 (diagnostico)
    WRITE_STEP = _env_kib("SONDA_XFER_KIB", IO_STEP // 1024) * 1024

    def _device_alive(self, k32) -> bool:
        out = ctypes.create_string_buffer(8)
        ret = wintypes.DWORD(0)
        ok = k32.DeviceIoControl(self.handle, self.IOCTL_DISK_GET_LENGTH_INFO, None, 0, out, 8, ctypes.byref(ret), None)
        return bool(ok) and ret.value >= 8 and int.from_bytes(out.raw[:8], "little") > 0

    def _write_once(self, k32, addr: int, n: int):
        wrote = wintypes.DWORD(0)
        ok = k32.WriteFile(self.handle, ctypes.c_void_p(addr), n, ctypes.byref(wrote), None)
        return bool(ok), ctypes.get_last_error(), wrote.value

    def _transfer(self, k32, is_write: bool, addr: int, n: int, abs_off: int) -> int:
        """Una lectura/escritura de <=64 KiB. Reintenta SOLO errores transitorios (lista blanca),
        con espera creciente, comprobando que el disco sigue vivo y reposicionando al offset
        absoluto (repetir el mismo bloque en el mismo offset es idempotente).
        1167/55 (desconectado) y cualquier error desconocido abortan de inmediato."""
        fn = k32.WriteFile if is_write else k32.ReadFile
        tag = "write" if is_write else "read"
        t0 = _now()
        for attempt in range(len(RETRY_DELAYS) + 1):
            got = wintypes.DWORD(0)
            ok = fn(self.handle, ctypes.c_void_p(addr), n, ctypes.byref(got), None)
            err = 0 if ok else ctypes.get_last_error()
            if ok:
                if is_write and got.value != n:   # escritura parcial sin error: no recuperable con seguridad
                    raise OSError(f"win32_write_failed:{got.value}/{n}:off={abs_off}:err=0")
                dt = _now() - t0
                if dt > self.last_call_max:
                    self.last_call_max = dt
                if dt >= STALL_SECONDS:
                    _io_event(f"stall:{tag}:{dt:.1f}s:off_mib={abs_off // (1024 * 1024)}:retries={attempt}")
                return got.value
            if err in WIN_ERR_GONE:
                self._device_gone = True
            if err in WIN_ERR_GONE or err not in WIN_ERR_TRANSIENT or attempt == len(RETRY_DELAYS):
                raise OSError(f"win32_{tag}_failed:{got.value}/{n}:off={abs_off}:err={err}")
            _io_event(f"retry:{tag}:err={err}:off_mib={abs_off // (1024 * 1024)}:attempt={attempt + 1}")
            time.sleep(RETRY_DELAYS[attempt])
            if not self._device_alive(k32):
                self._device_gone = True
                raise OSError(f"win32_device_lost:off={abs_off}:err={ctypes.get_last_error()}")
            if is_write:
                dummy = wintypes.DWORD(0)
                k32.DeviceIoControl(self.handle, 0x00090083, None, 0, None, 0, ctypes.byref(dummy), None)
            self._seek_impl(abs_off)
        raise OSError(f"win32_{tag}_failed:retries_exhausted:off={abs_off}")

    def _flush_checked(self, k32) -> None:
        t0 = _now()
        for attempt in range(len(RETRY_DELAYS) + 1):
            if k32.FlushFileBuffers(self.handle):
                dt = _now() - t0
                if dt >= STALL_SECONDS:
                    _io_event(f"stall:flush:{dt:.1f}s:retries={attempt}")
                return
            err = ctypes.get_last_error()
            if err in WIN_ERR_GONE:
                self._device_gone = True
                raise OSError(f"win32_flush_failed:err={err}")
            if err in WIN_ERR_TRANSIENT and attempt < len(RETRY_DELAYS):
                _io_event(f"retry:flush:err={err}:attempt={attempt + 1}")
                time.sleep(RETRY_DELAYS[attempt])
                continue
            return   # flush no soportado por el puente (p.ej. ERROR_INVALID_FUNCTION): WRITE_THROUGH ya cubre

    def _read_impl(self, size: int) -> int:
        k32 = _win_k32()
        base = ctypes.addressof(ctypes.c_char.from_buffer(self.buf))
        done = 0
        while done < size:
            n = min(IO_STEP, size - done)
            got = self._transfer(k32, False, base + done, n, self._pos + done)
            done += got
            if got < n:
                break
        return done

    def _write_impl(self, size: int) -> int:
        if getattr(self, "_deferred_head", None) is not None and self._pos < 4096:
            take = min(4096 - self._pos, size)
            self._deferred_head[self._pos : self._pos + take] = self.mv[:take]
            self.mv[:take] = b"\x00" * take
        k32 = _win_k32()
        base = ctypes.addressof(ctypes.c_char.from_buffer(self.buf))
        done = 0
        try:
            while done < size:
                n = min(self.WRITE_STEP, size - done)
                self._transfer(k32, True, base + done, n, self._pos + done)
                done += n
            self._since_flush = getattr(self, "_since_flush", 0) + size
            if self._since_flush >= FLUSH_EVERY:
                self._flush_checked(k32)
                self._since_flush = 0
        except OSError:
            self._aborted = True   # disco parcial: close() NO debe sellar el sector 0
            raise
        return size

    def flush(self) -> None:
        if getattr(self, "handle", None):
            self._flush_checked(_win_k32())

    def close(self) -> None:
        from .platform_win import unlock_and_close_volumes, update_disk_properties
        was_write = bool(getattr(self, "write_mode", False))
        try:
            if getattr(self, "handle", None):
                try:
                    gone = bool(getattr(self, "_device_gone", False))
                    aborted = bool(getattr(self, "_aborted", False))
                    if was_write and not gone and getattr(self, "_keep_head", False) and not self._complete and self._orig_head is not None:
                        # actualizacion interrumpida o fallida: durante la escritura la cabecera esta a cero en el disco;
                        # se devuelve la ORIGINAL (los datos de la particion 3 no se tocaron y la tabla sigue siendo valida)
                        k32r = _win_k32()
                        self._seek_impl(0)
                        self.mv[:4096] = self._orig_head
                        r_addr = ctypes.addressof(ctypes.c_char.from_buffer(self.buf))
                        try:
                            self._transfer(k32r, True, r_addr, 4096, 0)
                            self.flush()
                        except OSError as e:
                            raise OSError(f"win32_head_restore_failed:{e}") from e
                        self._deferred_head = None
                    elif was_write and not gone and not aborted and getattr(self, "_deferred_head", None) is not None:
                        k32w = _win_k32()
                        self._seek_impl(0)
                        self.mv[:4096] = self._deferred_head
                        b_addr = ctypes.addressof(ctypes.c_char.from_buffer(self.buf))
                        try:
                            self._transfer(k32w, True, b_addr, 4096, 0)
                        except OSError as e:
                            raise OSError(f"win32_head_seal_failed:{e}") from e
                        self._deferred_head = None
                    if was_write and not gone:
                        self.flush()
                finally:
                    _win_k32().CloseHandle(self.handle)
                    self.handle = None
        finally:
            if getattr(self, "vol_handles", None):
                unlock_and_close_volumes(self.vol_handles)
                self.vol_handles = []
            if was_write:
                try:
                    k32 = _win_k32()
                    k32.CreateFileW.restype = wintypes.HANDLE
                    h_ref = k32.CreateFileW(self.path, self.GENERIC_READ | self.GENERIC_WRITE, self.FILE_SHARE_READ | self.FILE_SHARE_WRITE | 0x00000004, None, self.OPEN_EXISTING, 0, None)
                    if h_ref and h_ref != self.INVALID_HANDLE_VALUE:
                        update_disk_properties(h_ref)
                        k32.CloseHandle(h_ref)
                except Exception:
                    pass
            if getattr(self, "mv", None) is not None:
                self.mv.release()
                self.mv = None
            if getattr(self, "buf", None) is not None:
                self.buf.close()
                self.buf = None


def open_raw_device(path: str, write: bool = False, clean: bool = True, direct: bool = False, keep_head: bool = False):
    """direct=True: lectura sin cache del sistema (Windows NO_BUFFERING; en Linux se usa drop_cache())."""
    if os.name == "nt":
        return Win32RawDevice(path, write=write, clean=clean, direct=direct, keep_head=keep_head)
    return PosixRawDevice(path, write=write)
