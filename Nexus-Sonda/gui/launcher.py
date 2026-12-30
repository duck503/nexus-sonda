#!/usr/bin/env python3
# [EASTER EGG - launcher.py] "Launcher, what's going on?! I only added a trailing comma at the end of the JSON to make it pretty!"
import os
import sys
from pathlib import Path

GUI_DIR = Path(__file__).resolve().parent
if str(GUI_DIR) not in sys.path:
    sys.path.insert(0, str(GUI_DIR))

from config import duck_say, get_paths
from worker_safety import enable_crash_log
from app import SondaApp

if __name__ == "__main__":
    if os.environ.get("DEV_MODE", "").lower() == "true" or "--dev-mode" in sys.argv:
        print(duck_say("duckterminal activated. Dev mode"))
    enable_crash_log(get_paths()["cfg"])
    SondaApp().mainloop()
