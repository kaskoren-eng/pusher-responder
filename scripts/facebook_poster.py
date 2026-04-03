#!/usr/bin/env python3
"""
Opens Facebook posts via Playwright and posts comments + DMs.
Uses saved browser cookies to authenticate as the client.
"""

import json
import time
import random
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout


def load_cookies(cookies_path: str) -> list:
    with open(cookies_path, "r") as f:
        return json.load(f)


def post_comment_and_dm(
    post_url: str,
    comment_text: str,
    dm_text: str,
    cookies_path: str,
    headless: bool = True,
    expected_profile_name: str = "",
    fb_email: str = "",
    fb_password: str = ""
) -> dict:
    """
    Opens the Facebook post, posts a comment, then sends a DM to the author.

    Returns:
        {"success": bool, "comment_posted": bool, "dm_sent": bool, "error": str}
    """
    result = {"success": False, "comment_posted": False, "dm_sent": False, "error": ""}

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ]
        )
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
        context.add_init_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")

        page = context.new_page()

        try:
            # Always log in fresh to ensure the correct profile is active
            if not fb_email or not fb_password:
                result["error"] = "No Facebook credentials configured"
                browser.close()
                return result

            print("[Facebook] Logging in as Ivgenia Eidelman...")
            logged_in = _login(page, fb_email, fb_password)
            if not logged_in:
                result["error"] = "Login failed — check credentials"
                browser.close()
                return result

            _human_delay(1, 3)

            # Navigate to the post
            print(f"[Facebook] Opening post: {post_url[:80]}...")
            page.goto(post_url, wait_until="domcontentloaded", timeout=30000)
            _human_delay(4, 8)

            # Check for security challenges
            if _check_for_block(page):
                screenshot_path = "/tmp/fb_block_screenshot.png"
                page.screenshot(path=screenshot_path)
                print(f"[Facebook] Block detected — URL: {page.url}")
                print(f"[Facebook] Screenshot saved to {screenshot_path}")
                result["error"] = "Facebook security check detected — stopping"
                browser.close()
                return result

            # --- POST COMMENT ---
            comment_posted = _post_comment(page, comment_text)
            result["comment_posted"] = comment_posted
            _human_delay(3, 8)

            # --- SEND DM ---
            if comment_posted:
                dm_sent = _send_dm(page, dm_text)
                result["dm_sent"] = dm_sent

            result["success"] = result["comment_posted"]

        except PlaywrightTimeout:
            result["error"] = "Page load timeout"
        except Exception as e:
            result["error"] = str(e)
        finally:
            browser.close()

    return result


def _login(page, email: str, password: str) -> bool:
    """Log into Facebook with email and password."""
    try:
        page.goto("https://www.facebook.com/login", wait_until="domcontentloaded", timeout=30000)
        _human_delay(3, 5)

        # Screenshot to debug what's on the page
        page.screenshot(path="/tmp/fb_login_page.png")
        print(f"[Facebook] Login page loaded — URL: {page.url}")

        # Try multiple selectors for the email field
        email_field = None
        for selector in ["#email", "input[name='email']", "input[type='email']", "input[autocomplete='email']"]:
            try:
                email_field = page.wait_for_selector(selector, timeout=5000)
                if email_field:
                    print(f"[Facebook] Email field found with selector: {selector}")
                    break
            except Exception:
                continue

        if not email_field:
            page.screenshot(path="/tmp/fb_login_page.png")
            print("[Facebook] Email field not found — screenshot saved")
            return False

        email_field.click()
        _human_delay(0.3, 0.7)
        _type_humanly(page, email)
        _human_delay(0.5, 1)

        # Try multiple selectors for the password field
        pass_field = None
        for selector in ["#pass", "input[name='pass']", "input[type='password']"]:
            try:
                pass_field = page.wait_for_selector(selector, timeout=5000)
                if pass_field:
                    break
            except Exception:
                continue

        if not pass_field:
            print("[Facebook] Password field not found")
            return False

        pass_field.click()
        _human_delay(0.3, 0.7)
        _type_humanly(page, password)
        _human_delay(0.5, 1)

        # Submit login by pressing Enter and wait for navigation away from login page
        print("[Facebook] Submitting login...")
        page.keyboard.press("Enter")

        try:
            page.wait_for_url(lambda url: "login" not in url, timeout=20000)
        except Exception:
            pass

        _human_delay(3, 5)
        page.screenshot(path="/tmp/fb_after_login.png")
        print(f"[Facebook] After login URL: {page.url}")

        if "login" in page.url.lower():
            print("[Facebook] Login failed — still on login page")
            return False

        print("[Facebook] ✅ Login successful")
        return True
    except Exception as e:
        print(f"[Facebook] Login error: {e}")
        return False


def _post_comment(page, comment_text: str) -> bool:
    """Find the comment box and type the comment."""
    try:
        # Facebook comment box selectors (may need updating)
        selectors = [
            "[aria-label='Write a comment…']",
            "[aria-label='Write a comment']",
            "[data-testid='UFI2CommentBox/input']",
            "div[role='textbox'][aria-label*='comment']",
        ]

        comment_box = None
        for selector in selectors:
            try:
                comment_box = page.wait_for_selector(selector, timeout=5000)
                if comment_box:
                    break
            except PlaywrightTimeout:
                continue

        if not comment_box:
            print("[Facebook] Comment box not found")
            return False

        comment_box.click()
        _human_delay(0.5, 1.5)
        _type_humanly(page, comment_text)
        _human_delay(1, 2)

        # Press Enter to submit
        page.keyboard.press("Enter")
        _human_delay(2, 4)

        print("[Facebook] ✅ Comment posted")
        return True

    except Exception as e:
        print(f"[Facebook] Comment failed: {e}")
        return False


def _send_dm(page, dm_text: str) -> bool:
    """
    Attempt to send a DM to the post author.
    Clicks the author's name → Message button.
    """
    try:
        # Click the post author's name (first strong link in post)
        author_selectors = [
            "h2 a[href*='/user/']",
            "h2 a[href*='facebook.com/']",
            "strong a",
        ]

        author_link = None
        for selector in author_selectors:
            try:
                author_link = page.query_selector(selector)
                if author_link:
                    break
            except Exception:
                continue

        if not author_link:
            print("[Facebook] Author link not found for DM")
            return False

        author_link.click()
        _human_delay(2, 4)

        # Look for Message button on profile
        msg_selectors = [
            "[aria-label='Message']",
            "div[role='button']:has-text('Message')",
            "a:has-text('Message')",
        ]

        msg_button = None
        for selector in msg_selectors:
            try:
                msg_button = page.wait_for_selector(selector, timeout=5000)
                if msg_button:
                    break
            except PlaywrightTimeout:
                continue

        if not msg_button:
            print("[Facebook] Message button not found")
            return False

        msg_button.click()
        _human_delay(2, 3)

        # Type DM in messenger input
        messenger_input = page.wait_for_selector(
            "div[role='textbox'][aria-label*='message']",
            timeout=5000
        )
        if not messenger_input:
            return False

        messenger_input.click()
        _human_delay(0.5, 1)
        _type_humanly(page, dm_text)
        _human_delay(1, 2)
        page.keyboard.press("Enter")
        _human_delay(1, 2)

        print("[Facebook] ✅ DM sent")
        return True

    except Exception as e:
        print(f"[Facebook] DM failed: {e}")
        return False


def _check_for_block(page) -> bool:
    """Check if Facebook is showing a security challenge or block."""
    blocked_signals = [
        "checkpoint",
        "You can't use this feature right now",
        "We've temporarily blocked",
        "unusual activity",
    ]
    try:
        content = page.content().lower()
        return any(signal.lower() in content for signal in blocked_signals)
    except Exception:
        return False


def _type_humanly(page, text: str):
    """Type text with random delays between characters to mimic human typing."""
    for char in text:
        page.keyboard.type(char)
        time.sleep(random.uniform(0.03, 0.12))


def _human_delay(min_sec: float, max_sec: float):
    """Wait a random amount of time to mimic human behavior."""
    time.sleep(random.uniform(min_sec, max_sec))
