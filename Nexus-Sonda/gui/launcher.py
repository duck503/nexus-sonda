#!/usr/bin/env python3
# [EASTER EGG - launcher.py] Confidence level in the desktop environment: kernel.sysrq=176 (REISUB on standby).
import os
import sys
from pathlib import Path

GUI_DIR = Path(__file__).resolve().parent
if str(GUI_DIR) not in sys.path:
    sys.path.insert(0, str(GUI_DIR))

from config import duck_say
from app import SondaApp

if __name__ == "__main__":
    if os.environ.get("DEV_MODE", "").lower() == "true" or "--dev-mode" in sys.argv:
        print(duck_say("duckterminal activated. Dev mode"))
    SondaApp().mainloop()
