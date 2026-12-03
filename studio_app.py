"""Market Analogy Studio as a desktop window (no browser tab, no console windows).

Starts the API (:8020) and the UI dev server (:5173) in the background, opens the studio in its own app window
(Edge or Chrome app mode, separate profile so the window belongs to this process), and stops both servers when
the window is closed. Usage:  python studio_app.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
API, UI = "http://127.0.0.1:8020/api/health", "http://localhost:5173/"
HIDDEN = subprocess.CREATE_NO_WINDOW if sys.platform.startswith("win") else 0
LOGS = ROOT / "logs"


def answers(url: str) -> bool:
    try:
        with urllib.request.urlopen(url, timeout=1.5) as resp:
            return resp.status < 500
    except OSError:
        return False


def browser() -> str | None:
    for base in (os.environ.get("PROGRAMFILES(X86)"), os.environ.get("PROGRAMFILES"), os.environ.get("LOCALAPPDATA")):
        if base:
            for rel in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
                if (Path(base) / rel).exists():
                    return str(Path(base) / rel)
    return shutil.which("msedge") or shutil.which("chrome")


def start(cmd: list[str], cwd: Path, name: str) -> subprocess.Popen:
    LOGS.mkdir(exist_ok=True)
    log = open(LOGS / f"{name}.log", "a", encoding="utf-8")   # noqa: SIM115 - lives as long as the server
    return subprocess.Popen(cmd, cwd=cwd, stdout=log, stderr=subprocess.STDOUT, creationflags=HIDDEN)


def stop(proc: subprocess.Popen | None) -> None:
    if proc and proc.poll() is None:
        if sys.platform.startswith("win"):            # npm/vite spawn children: end the whole tree
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, creationflags=HIDDEN)
        else:
            proc.terminate()


def main() -> int:
    started = []
    if not answers(API):
        started.append(start([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", "8020"], ROOT / "backend", "api"))
    if not answers(UI):
        npm = shutil.which("npm.cmd") or shutil.which("npm") or "npm"
        started.append(start([npm, "run", "dev", "--", "--port", "5173", "--strictPort"], ROOT / "frontend", "ui"))
    for _ in range(120):                               # first start of vite can take a while
        if answers(API) and answers(UI):
            break
        time.sleep(0.5)
    else:
        print("Studio did not come up - see logs/api.log and logs/ui.log")
        for p in started:
            stop(p)
        return 1
    exe = browser()
    if not exe:
        import webbrowser
        webbrowser.open(UI)
        print("No Edge/Chrome found - opened the default browser. Close this window to stop the studio servers.")
        input()
    else:
        profile = Path(os.environ.get("LOCALAPPDATA", ROOT)) / "MarketAnalogyStudio" / "window-profile"
        win = subprocess.Popen([exe, f"--app={UI}", f"--user-data-dir={profile}", "--window-size=1500,950", "--no-first-run"])
        win.wait()                                     # returns when the studio window is closed
    for p in started:
        stop(p)
    return 0


if __name__ == "__main__":
    sys.exit(main())
