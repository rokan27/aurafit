"""Standalone Desktop App launcher for FitNetics."""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from app import app


def find_app_browser() -> str | None:
    """Locate Edge or Chrome executable for standalone --app window mode."""
    candidates = [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if Path(path).exists():
            return path
    for name in ("msedge", "google-chrome", "chromium", "chrome"):
        found = shutil.which(name)
        if found:
            return found
    return None


def wait_for_server(url: str, timeout: float = 8.0) -> bool:
    """Poll until the local Flask server is accepting connections."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=1.0):
                return True
        except Exception:
            time.sleep(0.15)
    return False


def main() -> None:
    port = int(os.environ.get("AURAFIT_PORT", "5050"))
    server_url = f"http://127.0.0.1:{port}"
    desktop_url = f"{server_url}/?desktop=1"

    server_thread = threading.Thread(
        target=lambda: app.run(host="0.0.0.0", port=port, debug=False, use_reloader=False),
        daemon=True,
    )
    server_thread.start()
    wait_for_server(server_url)

    browser = find_app_browser()
    print(f"FitNetics Desktop running on {desktop_url} (LAN sync active on port {port})")
    if browser:
        proc = subprocess.Popen(
            [
                browser,
                f"--app={desktop_url}",
                "--window-size=1260,820",
                "--user-agent=FitNetics-Desktop/5.0",
            ]
        )
        proc.wait()
    else:
        webbrowser.open(desktop_url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
