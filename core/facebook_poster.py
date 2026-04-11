#!/usr/bin/env python3
"""
Opens Facebook posts via Playwright and posts comments + DMs.
Uses a saved browser session (run setup_session.py once to create it).
"""

import os
import re
import time
import random
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

SESSION_PATH = os.path.join(os.path.dirname(__file__), "..", "facebook_session.json")


def post_comment_and_dm(
    post_url: str,
    comment_text: str,
    dm_text: str,
    headless: bool = True
) -> dict:
    """
    Opens the Facebook post, posts a comment, then sends a DM to the author.

    Returns:
        {"success": bool, "comment_posted": bool, "dm_sent": bool, "error": str}
    """
    result = {"success": False, "comment_posted": False, "dm_sent": False, "error": ""}

    if not os.path.exists(SESSION_PATH):
        result["error"] = "No session found — run setup_session.py first"
        return result

    with sync_playwright() as p:
        browser = p.chromium.launch(
            headless=headless,
            args=[
                "--disable-blink-features=AutomationControlled",
                "--no-sandbox",
            ]
        )
        context = browser.new_context(
            storage_state=SESSION_PATH,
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
            print("[Facebook] Loading saved session...")
            _human_delay(1, 2)


            # Join the group first, then navigate to the post
            _join_group_from_url(page, post_url)

            # Navigate to the post
            print(f"[Facebook] Opening post: {post_url[:80]}...")
            page.goto(post_url, wait_until="domcontentloaded", timeout=30000)
            _human_delay(4, 8)

            # Check for security challenges
            if _check_for_block(page):
                screenshot_path = "/tmp/fb_block_screenshot.png"
                page.screenshot(path=screenshot_path)
                print(f"[Facebook] Block detected — URL: {page.url}")
                result["error"] = "Facebook security check detected — stopping"
                browser.close()
                return result

            # Check for join button on the post page itself
            _ensure_group_membership(page, post_url)

            # Dismiss any overlays (cookie banners, popups)
            _dismiss_overlays(page)

            # Screenshot before commenting for debugging
            page.screenshot(path="/tmp/fb_before_comment.png")

            # --- POST COMMENT ---
            comment_posted = _post_comment(page, comment_text)
            result["comment_posted"] = comment_posted
            _human_delay(3, 8)

            # --- SEND DM ---
            if comment_posted and dm_text:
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



def _join_group_from_url(page, post_url: str):
    """Navigate to the group page and click Join if not a member."""
    match = re.search(r"facebook\.com/(groups/[^/]+)", post_url)
    if not match:
        return

    group_url = f"https://www.facebook.com/{match.group(1)}/"
    print(f"[Facebook] Navigating to group to join: {group_url}")
    page.goto(group_url, wait_until="domcontentloaded", timeout=30000)
    _human_delay(3, 5)

    join_selectors = [
        "[aria-label='Join group']",
        "[aria-label='הצטרף לקבוצה']",
        "div[role='button']:has-text('Join group')",
        "div[role='button']:has-text('הצטרף לקבוצה')",
        "div[role='button']:has-text('Join')",
    ]

    for selector in join_selectors:
        try:
            btn = page.query_selector(selector)
            if btn:
                print("[Facebook] Joining group...")
                btn.click()
                _human_delay(4, 6)
                print("[Facebook] ✅ Join request sent")
                return
        except Exception:
            continue

    print("[Facebook] Already a member or private group")


def _ensure_group_membership(page, post_url: str):
    """Check for a Join Group button on the current post page and click it if present."""
    join_selectors = [
        "[aria-label='Join group']",
        "[aria-label='הצטרף לקבוצה']",
        "div[role='button']:has-text('Join group')",
        "div[role='button']:has-text('הצטרף לקבוצה')",
    ]

    for selector in join_selectors:
        try:
            btn = page.query_selector(selector)
            if btn:
                print("[Facebook] Not a member — joining group...")
                btn.click()
                _human_delay(4, 6)
                print("[Facebook] ✅ Join request sent — reloading post...")
                page.goto(post_url, wait_until="domcontentloaded", timeout=30000)
                _human_delay(4, 6)
                return
        except Exception:
            continue

    print("[Facebook] Already a member or no join button found")


def _dismiss_overlays(page):
    """Dismiss cookie banners, popups, or any overlays blocking interaction."""
    dismiss_selectors = [
        "[aria-label='Close']",
        "[aria-label='סגור']",
        "div[role='dialog'] [aria-label='Close']",
        "[data-testid='cookie-policy-manage-dialog-accept-button']",
    ]
    for selector in dismiss_selectors:
        try:
            btn = page.query_selector(selector)
            if btn:
                btn.click()
                _human_delay(0.5, 1)
        except Exception:
            continue


def _post_comment(page, comment_text: str) -> bool:
    """Find the comment box on the post and type the full comment as one message."""
    try:
        # Replace newlines with spaces — Enter submits in Facebook
        comment_text = comment_text.replace("\n", " ").strip()

        # Look for the comment box specifically on the post (not the feed "What's on your mind")
        # Use specific selectors first, fall back to broader ones
        selectors = [
            "[aria-label='Write a comment…']",
            "[aria-label='Write a comment']",
            "[aria-label*='Write a comment']",
            "[aria-label*='Answer']",
            "[aria-label*='תגובה']",
        ]

        comment_box = None
        for selector in selectors:
            try:
                elements = page.query_selector_all(selector)
                # Pick the last matching element — more likely the post's comment box
                if elements:
                    comment_box = elements[-1]
                    break
            except Exception:
                continue

        if not comment_box:
            print("[Facebook] Comment box not found")
            page.screenshot(path="/tmp/fb_no_comment_box.png")
            return False

        comment_box.scroll_into_view_if_needed()
        _human_delay(0.5, 1)
        comment_box.click()
        _human_delay(0.5, 1.5)
        comment_box.type(comment_text, delay=random.randint(40, 100))
        _human_delay(1, 2)

        # Press Enter to submit the single comment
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
    blocked_urls = ["checkpoint", "two_step_verification", "login"]
    try:
        return any(signal in page.url.lower() for signal in blocked_urls)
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
