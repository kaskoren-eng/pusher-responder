#!/usr/bin/env python3
"""
facebook_poster.py — Pusher Responder
Opens Facebook posts via Playwright and posts comments + DMs.
Uses a saved browser session (run setup_session.py once to create it).
"""

import os
import re
import time
import random
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

SESSION_PATH = os.path.join(os.path.dirname(__file__), "..", "facebook_session.json")

# Comment box selectors — tried in order, first visible wins
COMMENT_BOX_SELECTORS = [
    "[role='textbox'][aria-label*='comment' i]",
    "[role='textbox'][aria-label*='תגובה']",
    "[role='textbox'][aria-label*='Comment']",
    "[aria-label='Write a comment…']",
    "[aria-label='Write a comment']",
    "div[contenteditable='true'][data-lexical-editor='true']",
    "div[contenteditable='true'][role='textbox']",
    "[data-placeholder*='Write a comment']",
    "[data-placeholder*='כתוב תגובה']",
    "[data-testid='UFI2CommentBox/input']",
    "div[contenteditable='true']",
]

PARTICIPATION_MODAL_SIGNALS = [
    "text='Participation review'",
    "text=\"You're almost ready to post\"",
    "text='Help admins get to know you'",
]

MODAL_CHECK_TIMEOUT_MS = 5_000


def post_comment_and_dm(
    post_url: str,
    comment_text: str,
    dm_text: str,
    headless: bool = True
) -> dict:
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
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )

        page = context.new_page()

        try:
            print("[Facebook] Loading saved session...")
            _human_delay(1, 2)

            # Join group first if needed
            _join_group_from_url(page, post_url)

            # Navigate to the post
            print(f"[Facebook] Opening post: {post_url[:80]}...")
            page.goto(post_url, wait_until="domcontentloaded", timeout=45000)
            _human_delay(8, 12)

            # Security check — URL only to avoid false positives
            if _check_for_block(page):
                page.screenshot(path="/tmp/fb_block_screenshot.png")
                print(f"[Facebook] Block detected — URL: {page.url}")
                result["error"] = "Facebook security check detected — stopping"
                browser.close()
                return result

            # Verify we actually landed on the target post (not redirected to feed/group home)
            current_url = page.url
            post_id = post_url.rstrip("/").split("/")[-1]
            if post_id and post_id not in current_url:
                page.screenshot(path="/tmp/fb_wrong_page.png")
                print(f"[Facebook] Wrong page — expected post {post_id}, got: {current_url}")
                result["error"] = f"Navigation redirected away from post — landed on: {current_url}"
                browser.close()
                return result
            print(f"[Facebook] Confirmed on correct post page")
            page.screenshot(path="/tmp/fb_post_loaded.png")

            # Check for join button on post page itself
            _ensure_group_membership(page, post_url)

            # Dismiss overlays
            _dismiss_overlays(page)

            # Post comment
            comment_posted, had_review = _post_comment(page, comment_text)
            result["comment_posted"] = comment_posted
            _human_delay(3, 8)

            # Send DM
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
    print(f"[Facebook] Checking group membership: {group_url}")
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
                print("[Facebook] Joining group from post page...")
                btn.click()
                _human_delay(4, 6)
                page.goto(post_url, wait_until="domcontentloaded", timeout=30000)
                _human_delay(4, 6)
                return
        except Exception:
            continue


def _dismiss_overlays(page):
    """Dismiss cookie banners only — never close buttons (they close the post modal)."""
    dismiss_selectors = [
        "[data-testid='cookie-policy-manage-dialog-accept-button']",
        "[data-cookiebanner='accept_button']",
        "button[title='Allow essential and optional cookies']",
        "button[title='Allow all cookies']",
    ]
    for selector in dismiss_selectors:
        try:
            btn = page.query_selector(selector)
            if btn and btn.is_visible():
                btn.click()
                _human_delay(0.5, 1)
        except Exception:
            continue


def _click_comment_trigger(page):
    """Click the 'Comment' button in the post action bar to open the comment input."""
    trigger_selectors = [
        "[aria-label='Leave a comment']",
        "[aria-label='כתוב תגובה']",
        "div[role='button']:has-text('Comment')",
        "span:has-text('Comment')",
    ]
    for selector in trigger_selectors:
        try:
            btn = page.query_selector(selector)
            if btn and btn.is_visible():
                btn.click()
                print(f"[Facebook] Comment trigger clicked: {selector}")
                return
        except Exception:
            continue
    page.screenshot(path="/tmp/fb_no_trigger.png")
    print("[Facebook] No comment trigger found — proceeding anyway")


def _post_comment(page, comment_text: str) -> tuple:
    """
    Find the comment box, type the comment, submit it.
    Returns: (comment_posted: bool, had_participation_review: bool)
    """
    had_participation_review = False

    try:
        # Replace newlines with spaces — Enter submits in Facebook
        comment_text = comment_text.replace("\n", " ").strip()

        # Click the "Comment" action bar button first — this expands the comment input
        _click_comment_trigger(page)
        _human_delay(3.0, 5.0)

        # Find comment box
        comment_box = _find_comment_box(page)

        if not comment_box:
            page.evaluate("window.scrollBy(0, 400)")
            _human_delay(1, 2)
            comment_box = _find_comment_box(page)

        if not comment_box:
            page.screenshot(path="/tmp/fb_no_comment_box.png")
            print("[Facebook] Comment box not found")
            return False, False

        # Click to activate the editor
        comment_box.scroll_into_view_if_needed()
        _human_delay(0.5, 1.0)
        comment_box.click()
        _human_delay(0.8, 1.5)

        # Verify it's editable
        try:
            editable = comment_box.get_attribute("contenteditable")
            if editable != "true":
                print("[Facebook] Box not editable — trying JS click")
                page.evaluate("el => el.click()", comment_box)
                _human_delay(0.8, 1.5)
        except Exception:
            pass

        # Type comment character by character
        print(f"[Facebook] Typing comment ({len(comment_text)} chars)...")
        _type_humanly(page, comment_text)
        _human_delay(1.0, 2.5)

        # Submit
        page.keyboard.press("Enter")
        _human_delay(2.0, 4.0)

        # Handle Participation Review modal if it appears
        had_participation_review = _handle_participation_review(page)
        if had_participation_review:
            _human_delay(2.0, 4.0)

        print("[Facebook] ✅ Comment posted")
        return True, had_participation_review

    except Exception as e:
        print(f"[Facebook] Comment failed: {e}")
        return False, had_participation_review


def _find_comment_box(page):
    """Try each selector, return first visible element found."""
    for selector in COMMENT_BOX_SELECTORS:
        try:
            elements = page.query_selector_all(selector)
            for el in elements:
                if el.is_visible():
                    label = el.get_attribute("aria-label") or ""
                    if "what" not in label.lower() and "מה" not in label:
                        print(f"[Facebook] Comment box found: {selector}")
                        return el
        except Exception:
            continue
    return None


def _handle_participation_review(page) -> bool:
    """Detects and fills Facebook's Participation Review modal if it appears."""
    print("[Facebook] Checking for Participation Review modal...")

    modal_detected = False
    for signal in PARTICIPATION_MODAL_SIGNALS:
        try:
            page.wait_for_selector(signal, timeout=MODAL_CHECK_TIMEOUT_MS)
            modal_detected = True
            print("[Facebook] Participation Review modal detected")
            break
        except PlaywrightTimeout:
            continue

    if not modal_detected:
        return False

    _human_delay(1.0, 2.0)

    # Radio buttons — select first option in each group
    try:
        radio_buttons = page.query_selector_all("input[type='radio']")
        processed_names = set()
        for radio in radio_buttons:
            name = radio.get_attribute("name")
            if not name or name in processed_names:
                continue
            first_in_group = page.query_selector(f"input[type='radio'][name='{name}']")
            if first_in_group and first_in_group.is_visible():
                first_in_group.click()
                processed_names.add(name)
                _human_delay(0.3, 0.7)
    except Exception as e:
        print(f"[Facebook] Radio handling error: {e}")

    _human_delay(0.5, 1.0)

    # Checkboxes — check first non-rules option
    try:
        checkboxes = page.query_selector_all("input[type='checkbox']")
        first_checked = False
        for cb in checkboxes:
            cb_id = cb.get_attribute("id") or ""
            label_el = page.query_selector(f"label[for='{cb_id}']")
            label_text = (label_el.inner_text() if label_el else "").lower()
            is_rules = any(w in label_text for w in ["agree", "rules", "חוקי", "מסכים"])
            if not is_rules and not first_checked:
                if not cb.is_checked():
                    cb.click()
                    _human_delay(0.3, 0.6)
                first_checked = True
    except Exception as e:
        print(f"[Facebook] Checkbox handling error: {e}")

    _human_delay(0.5, 1.0)

    # Agree to group rules — required for Submit to enable
    try:
        for label_text in ["I agree to the group rules", "agree to the group rules"]:
            try:
                label = page.get_by_text(label_text, exact=False)
                if label.is_visible():
                    label.click()
                    print("[Facebook] Group rules checkbox checked")
                    break
            except Exception:
                continue
    except Exception as e:
        print(f"[Facebook] Could not check group rules: {e}")

    _human_delay(1.0, 1.5)

    # Submit
    try:
        submit_btn = page.get_by_role("button", name="Submit")
        if submit_btn.is_visible():
            submit_btn.click()
            print("[Facebook] Participation Review submitted")
            return True
    except Exception:
        pass

    try:
        page.click("button:has-text('Submit')")
        print("[Facebook] Participation Review submitted (fallback)")
        return True
    except Exception as e:
        print(f"[Facebook] Could not submit modal: {e}")
        return False


def _send_dm(page, dm_text: str) -> bool:
    """Attempt to send a DM to the post author."""
    try:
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
    """Check if Facebook is showing a security challenge — URL only to avoid false positives."""
    blocked_urls = ["checkpoint", "two_step_verification", "login"]
    try:
        return any(signal in page.url.lower() for signal in blocked_urls)
    except Exception:
        return False


def _type_humanly(page, text: str):
    """Type text character by character with random delay to avoid bot detection."""
    for char in text:
        page.keyboard.type(char)
        time.sleep(random.uniform(0.03, 0.12))


def _human_delay(min_sec: float, max_sec: float):
    """Random sleep to simulate human timing."""
    time.sleep(random.uniform(min_sec, max_sec))
