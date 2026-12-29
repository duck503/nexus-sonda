#!/usr/bin/env python3
"""Clasifica el texto de error de una operacion de escritura para que la GUI explique en claro lo que paso.

Sin tkinter, para poder probarlo. Solo mira el texto que ya devuelve goldendisk (error_code o message)."""

# Texto que deja el sistema cuando el disco desaparece del bus o deja de responder:
#   Linux:   [Errno 5] Input/output error, [Errno 19] No such device, [Errno 6] No such device or address
#   Windows: win32_device_lost, err=1167 (DEVICE_NOT_CONNECTED), err=55 (DEV_NOT_EXIST), err=433 (NO_SUCH_DEVICE,
#            visto al desmontar un VHD a mitad de una actualizacion, 29 Dic 2026)
_GONE = (
    "errno 5", "errno 19", "errno 6",
    "input/output error", "no such device",
    "device_lost", "err=1167", "err=55", "err=433",
)


def drive_gone(raw: str) -> bool:
    """True si el texto de error indica que el disco se desconecto o dejo de responder."""
    t = str(raw or "").lower()
    return any(m in t for m in _GONE)


def gone_message_key(is_update: bool) -> str:
    """Clave de traduccion del mensaje: actualizar y flashear se recuperan de forma distinta."""
    return "GUI_ERR_IO_GONE_UPD" if is_update else "GUI_ERR_IO_GONE_FLASH"
