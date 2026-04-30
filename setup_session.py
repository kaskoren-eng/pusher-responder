#!/usr/bin/env python3
"""
One-time setup: opens Facebook in real Chrome (CDP profile), lets you log in manually
(including 2FA). The session is stored in the Chrome profile and reused automatically.

Run this once:
    python setup_session.py
"""

import os
import subprocess
import time
import requests

CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
]
CHROME_PROFILE_DIR = r"C:\tmp\chrome-profile"
CDP_URL = "http://localhost:9222"


def find_chrome():
    return next((p for p in CHROME_PATHS if os.path.exists(p)), None)


def chrome_already_running() -> bool:
    try:
        r = requests.get(f"{CDP_URL}/json/version", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


def setup():
    print("\n[Setup] Facebook Session Setup")
    print("Chrome will open. Log in to Facebook manually.")
    print("Once you're on the Facebook home feed, press Enter here to confirm.\n")

    already_running = chrome_already_running()

    if already_running:
        print("[Setup] Chrome with CDP is already running on port 9222 — using it.")
    else:
        chrome_exe = find_chrome()
        if not chrome_exe:
            print("ERROR: Google Chrome not found.")
            print("Install Chrome or update CHROME_PATHS in this script.")
            return

        print(f"[Setup] Launching Chrome: {chrome_exe}")
        subprocess.Popen(
            [chrome_exe,
             "--remote-debugging-port=9222",
             f"--user-data-dir={CHROME_PROFILE_DIR}",
             "https://www.facebook.com/login"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # Wait for Chrome to be ready
        print("[Setup] Waiting for Chrome to start...", end="", flush=True)
        for _ in range(30):
            time.sleep(0.5)
            if chrome_already_running():
                print(" ready.")
                break
        else:
            print("\nERROR: Chrome did not start in time.")
            return

    print("\n>> Log in to Facebook in the Chrome window that just opened.")
    print("   Complete any 2FA, then wait until you see the home feed.")
    input("\nPress Enter here when you are on the Facebook home feed...")

    print("\n[Setup] Session saved — Chrome profile stored at:")
    print(f"   {CHROME_PROFILE_DIR}")
    print("\nThe agent will connect to this Chrome profile automatically.")
    print("Keep Chrome running (or let the agent restart it) when using the agent.\n")


if __name__ == "__main__":
    setup()
