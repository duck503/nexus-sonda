#!/usr/bin/env python3
"""Doble clic en un cajon de la pestana de flasheo: hace lo mismo que el boton de ese cajon, una sola vez.

Sin tkinter, para poder probarlo. La GUI no tiene un flujo nuevo: el doble clic pulsa el boton que ya existe."""
import time

# Cajones cuyo boton es «Descargar y flashear» o «Descargar / Lanzar»; el resto usa «Flashear imagen local».
DOWNLOAD_CARDS = ("universal", "definitive", "renavi")


def card_action(cid: str) -> str:
    """'download' (boton btn_dl) o 'local' (boton btn_fl) segun el cajon."""
    return "download" if cid in DOWNLOAD_CARDS else "local"


class OnceGuard:
    """Deja pasar un disparo y descarta los siguientes dentro de la ventana.

    Un triple clic en Tk vuelve a llegar como doble clic: sin esto lanzaria la accion dos veces."""

    def __init__(self, window: float = 1.5, clock=time.monotonic):
        self.window, self.clock, self._last = window, clock, None

    def allow(self) -> bool:
        now = self.clock()
        if self._last is not None and now - self._last < self.window:
            return False
        self._last = now
        return True
