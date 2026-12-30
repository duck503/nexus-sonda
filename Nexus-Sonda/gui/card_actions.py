#!/usr/bin/env python3
"""Double click on a card of the flash tab: does the same as that card's button, only once.

No tkinter, so it can be tested. The GUI has no new flow: the double click presses the button that already exists."""
import time

# Cards whose button is "Download & Flash" or "Download / Launch"; the rest use "Flash local image".
DOWNLOAD_CARDS = ("universal", "definitive", "renavi")


def card_action(cid: str) -> str:
    """'download' (button btn_dl) or 'local' (button btn_fl) depending on the card."""
    return "download" if cid in DOWNLOAD_CARDS else "local"


class OnceGuard:
    """Let one trigger through and drop the following ones inside the window.

    A triple click in Tk arrives again as a double click: without this it would launch the action twice."""

    def __init__(self, window: float = 1.5, clock=time.monotonic):
        self.window, self.clock, self._last = window, clock, None

    def allow(self) -> bool:
        now = self.clock()
        if self._last is not None and now - self._last < self.window:
            return False
        self._last = now
        return True
