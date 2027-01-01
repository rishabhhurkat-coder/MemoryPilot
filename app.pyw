"""MemoryPilot. Opens the screen and keeps watching after the screen is closed; a second start only opens the screen."""
import ctypes
import os
import subprocess
import sys
import threading
import webbrowser
from pathlib import Path

import helper

URL = f"http://127.0.0.1:{helper.PORT}/"


def show():
    for base in ("ProgramFiles(x86)", "ProgramFiles"):
        edge = Path(os.environ.get(base, ""), "Microsoft/Edge/Application/msedge.exe")
        if edge.exists():  # a window of its own, without tabs
            return subprocess.Popen([edge, f"--app={URL}", "--window-size=1460,1000"])
    webbrowser.open(URL)


def alarm(free):
    def ask():  # Windows' own small box: a whole screen would need memory just when there is none
        text = f"Only {free} of memory is free. The PC may hang soon.\n\nOpen MemoryPilot to see what you can close?"
        if ctypes.windll.user32.MessageBoxW(None, text, "MemoryPilot", 0x4 | 0x30 | 0x40000) == 6:
            show()
    threading.Thread(target=ask, daemon=True).start()


if __name__ == "__main__":
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW(None, False, "MemoryPilotOfThisUser")
    if ctypes.get_last_error() != 183:
        watcher = helper.Watcher(alarm)
        web, _ = helper.server(watcher)
        threading.Thread(target=web.serve_forever, daemon=True).start()
        if "--quiet" not in sys.argv:  # started by Windows: only watch
            show()
        watcher.run()
    elif "--quiet" not in sys.argv:
        show()
