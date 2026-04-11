#!/usr/bin/env python3
"""
One-time setup: opens Facebook in a real browser, lets you log in manually
(including 2FA), then saves the session so the agent never needs to log in again.

Run this once:
    python setup_session.py
"""

import os
from playwright.sync_api import sync_playwright

SESSION_PATH = os.path.join(os.path.dirname(__file__), "facebook_session.json")


def setup():
    print("\n🔐 Facebook Session Setup")
    print("A browser window will open. Log in to Facebook manually.")
    print("Once you're on the Facebook home feed, press Enter here to save the session.\n")

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context(
            viewport={"width": 1280, "height": 800},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/124.0.0.0 Safari/537.36"
            ),
            locale="he-IL",
            timezone_id="Asia/Jerusalem",
        )

        page = context.new_page()
        page.goto("https://www.facebook.com/login")

        input("⏳ Log in to Facebook in the browser window, approve 2FA on your phone, then press Enter here...")

        context.storage_state(path=SESSION_PATH)
        print(f"\n✅ Session saved to {SESSION_PATH}")
        print("The agent will now use this session automatically.\n")

        browser.close()


if __name__ == "__main__":
    setup()
