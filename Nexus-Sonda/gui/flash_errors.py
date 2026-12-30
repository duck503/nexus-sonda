#!/usr/bin/env python3
"""Classify the error text of a write operation so that the GUI explains plainly what happened.

No tkinter, so it can be tested. It only looks at the text goldendisk already returns (error_code or message)."""

# Text the system leaves when the disk disappears from the bus or stops answering:
#   Linux:   [Errno 5] Input/output error, [Errno 19] No such device, [Errno 6] No such device or address
#   Windows: win32_device_lost, err=1167 (DEVICE_NOT_CONNECTED), err=55 (DEV_NOT_EXIST), err=433 (NO_SUCH_DEVICE,
#            seen when a VHD was detached halfway through an update)
_GONE = (
    "errno 5", "errno 19", "errno 6",
    "input/output error", "no such device",
    "device_lost", "err=1167", "err=55", "err=433",
)


def drive_gone(raw: str) -> bool:
    """True if the error text says the disk was disconnected or stopped answering."""
    t = str(raw or "").lower()
    return any(m in t for m in _GONE)


def gone_message_key(is_update: bool) -> str:
    """Translation key of the message: updating and flashing recover in different ways."""
    return "GUI_ERR_IO_GONE_UPD" if is_update else "GUI_ERR_IO_GONE_FLASH"
