#!/usr/bin/env python3
"""
facebook_poster.py — Pusher Responder
Opens Facebook posts via Playwright and posts comments + DMs.
Chrome is launched automatically if not already running on port 9222.
"""

import json
import os
import re
import tempfile
import time
import random
import subprocess
import threading
import requests
from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeout

SESSION_PATH = os.path.join(os.path.dirname(__file__), "..", "facebook_session.json")
CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "pusher_config.json")
RATE_LIMIT_FILE = os.path.join(os.path.dirname(__file__), "..", "rate_limit_state.json")

CDP_PORT_DEFAULT = 9222
# Real Chrome binaries only — we connect via CDP, never use Playwright's bundled browser
CHROME_PATHS = [
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome",
    "/usr/bin/google-chrome-stable",
    "/opt/google/chrome/chrome",
]
MAX_COMMENTS_PER_HOUR = 5    # default — overridden by pusher_config.json
MAX_COMMENTS_PER_DAY = 30
MAX_DMS_PER_HOUR = 3         # default — overridden by pusher_config.json
MAX_SESSION_HOURS = 6
MAX_CONSECUTIVE_FAILURES = 3

_SCREENSHOT_DIR = os.path.join(os.path.dirname(__file__), "..", "screenshots")
os.makedirs(_SCREENSHOT_DIR, exist_ok=True)

_rate_lock = threading.Lock()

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


def _load_chrome_config() -> tuple:
    """Return (cdp_port, profile_dir, display) from pusher_config.json."""
    try:
        with open(CONFIG_PATH) as f:
            cfg = json.load(f)
        port = int(cfg.get("chrome_debug_port", CDP_PORT_DEFAULT))
        default_profile = f"/tmp/chrome-profile-{port}"
        profile_dir = cfg.get("chrome_profile_dir") or default_profile
        display = cfg.get("chrome_display", ":1")
        return port, profile_dir, display
    except Exception:
        return CDP_PORT_DEFAULT, f"/tmp/chrome-profile-{CDP_PORT_DEFAULT}", ":1"


def _ensure_chrome_running(cdp_port: int, profile_dir: str, display: str) -> tuple:
    """
    Check if Chrome CDP is up on the configured port. If not, launch it.
    Returns (ready: bool, fresh_launch: bool).
    fresh_launch=True means Chrome was just started — caller should run warm-up browsing.
    Always connects via CDP to a real Chrome binary, never Playwright's bundled browser.
    """
    cdp_url = f"http://localhost:{cdp_port}"
    try:
        resp = requests.get(f"{cdp_url}/json/version", timeout=2)
        if resp.status_code == 200:
            print(f"[Chrome] Already running on port {cdp_port}")
            return True, False
    except Exception:
        pass

    print(f"[Chrome] Not running — launching Chrome on port {cdp_port} (display {display})...")
    chrome_exe = next((p for p in CHROME_PATHS if os.path.exists(p)), None)
    if not chrome_exe:
        print("[Chrome] ERROR: Google Chrome not found. Install Google Chrome and update CHROME_PATHS.")
        return False, False

    env = os.environ.copy()
    env["DISPLAY"] = display

    subprocess.Popen(
        [
            chrome_exe,
            f"--remote-debugging-port={cdp_port}",
            f"--user-data-dir={profile_dir}",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--disable-blink-features=AutomationControlled",
        ],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    # Wait up to 15 seconds for Chrome to be ready
    for attempt in range(30):
        time.sleep(0.5)
        try:
            resp = requests.get(f"{cdp_url}/json/version", timeout=1)
            if resp.status_code == 200:
                print(f"[Chrome] Ready on port {cdp_port} (took {(attempt + 1) * 0.5:.1f}s)")
                return True, True  # fresh launch — warm-up needed
        except Exception:
            continue

    print(f"[Chrome] ERROR: Chrome launched on port {cdp_port} but did not become ready in time")
    return False, False


def _warmup_browser(page):
    """
    Simulate natural browsing after a cold Chrome start.
    Avoids the pattern of: Chrome opens → immediately opens a Facebook post.
    """
    print("[Chrome] Fresh launch — running warm-up browsing before Facebook task...")

    warmup_sites = [
        "https://www.google.com",
        "https://www.ynet.co.il",
        "https://www.walla.co.il",
    ]

    try:
        site = random.choice(warmup_sites)
        page.goto(site, wait_until="domcontentloaded", timeout=15000)
        _human_delay(3, 6)

        # Scroll down the page a few times as if reading
        for _ in range(random.randint(3, 5)):
            _human_scroll(page)
            _human_delay(1.5, 3.5)

        # Move mouse around naturally
        for _ in range(random.randint(4, 7)):
            page.mouse.move(
                random.randint(100, 1100),
                random.randint(100, 650),
            )
            time.sleep(random.uniform(0.3, 0.9))

        # Occasionally visit a second site
        if random.random() < 0.5:
            second_site = random.choice([s for s in warmup_sites if s != site])
            page.goto(second_site, wait_until="domcontentloaded", timeout=15000)
            _human_delay(2, 4)
            for _ in range(random.randint(2, 3)):
                _human_scroll(page)
                _human_delay(1, 2.5)

        # Final idle pause — simulates human finishing what they were doing before Facebook
        idle = random.uniform(15, 30)
        print(f"[Chrome] Warm-up idle pause ({idle:.0f}s)...")
        time.sleep(idle)

        print("[Chrome] Warm-up complete")
    except Exception as e:
        print(f"[Chrome] Warm-up error (non-fatal): {e}")
        # Still wait even if the browsing failed
        time.sleep(random.uniform(10, 20))


def post_comment_and_dm(post_url: str, comment_text: str, dm_text: str) -> dict:
    result = {"success": False, "comment_posted": False, "dm_sent": False, "error": ""}

    allowed, reason = _check_and_record_comment()
    if not allowed:
        print(f"[Facebook] Rate limit: {reason}")
        if "Daily limit" in reason:
            _send_telegram(
                f"[Pusher Responder] Daily comment limit reached ({MAX_COMMENTS_PER_DAY}/day). Agent stopped."
            )
        if "6-hour" in reason:
            _send_telegram(
                f"[Pusher Responder] 6-hour operation limit reached. Agent stopped for mandatory rest."
            )
        if "consecutive" in reason:
            _send_telegram(
                f"[Pusher Responder] {MAX_CONSECUTIVE_FAILURES} consecutive comment failures. Agent stopped."
            )
        result["error"] = reason
        return result

    cdp_port, profile_dir, display = _load_chrome_config()
    cdp_url = f"http://localhost:{cdp_port}"

    chrome_ready, fresh_launch = _ensure_chrome_running(cdp_port, profile_dir, display)
    if not chrome_ready:
        result["error"] = "Chrome could not be started — check that Google Chrome is installed"
        return result

    with sync_playwright() as p:
        try:
            browser = p.chromium.connect_over_cdp(cdp_url)
        except Exception as e:
            result["error"] = f"Could not connect to Chrome on {CDP_URL}: {e}"
            return result

        # Use the existing browser context — it has the manually logged-in Facebook session
        context = browser.contexts[0] if browser.contexts else browser.new_context()
        context.add_init_script(
            "Object.defineProperty(navigator, 'webdriver', {get: () => undefined})"
        )

        page = context.new_page()

        # Simulate natural browsing if Chrome was just cold-started
        if fresh_launch:
            _warmup_browser(page)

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
                page.screenshot(path=os.path.join(_SCREENSHOT_DIR, "fb_block.png"))
                print(f"[Facebook] Block detected — URL: {page.url}")
                _send_telegram(
                    f"[Pusher Responder] Security checkpoint detected on Facebook. Agent stopped. URL: {page.url}"
                )
                result["error"] = "Facebook security check detected — stopping"
                return result

            # Verify we actually landed on the target post (not redirected to feed/group home)
            current_url = page.url
            post_id = post_url.rstrip("/").split("/")[-1]
            if post_id and post_id not in current_url:
                page.screenshot(path=os.path.join(_SCREENSHOT_DIR, "fb_wrong_page.png"))
                print(f"[Facebook] Wrong page — expected post {post_id}, got: {current_url}")
                result["error"] = f"Navigation redirected away from post — landed on: {current_url}"
                return result
            print("[Facebook] Confirmed on correct post page")
            page.screenshot(path=os.path.join(_SCREENSHOT_DIR, "fb_post_loaded.png"))

            # Check for join button on post page itself
            _ensure_group_membership(page, post_url)

            # Dismiss overlays
            _dismiss_overlays(page)

            # Post comment
            comment_posted, had_review = _post_comment(page, comment_text)
            result["comment_posted"] = comment_posted

            if comment_posted:
                _reset_consecutive_failures()
            else:
                failures = _record_comment_failure()
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    _send_telegram(
                        f"[Pusher Responder] {MAX_CONSECUTIVE_FAILURES} consecutive comment failures. Agent stopped."
                    )
                    result["error"] = f"{MAX_CONSECUTIVE_FAILURES} consecutive failures — stopping"
                    return result

            # 45–180s delay between comment and DM (guide requirement: Layer 5)
            if comment_posted and dm_text:
                print("[Facebook] Waiting before sending DM (45–180s)...")
                _human_delay(45, 180)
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


# ---------------------------------------------------------------------------
# Honeypot protection
# ---------------------------------------------------------------------------

def _safe_click(page, element, label: str = "element") -> bool:
    """Click only if element is visible and enabled — skip and warn otherwise."""
    if element is None:
        print(f"[Facebook] Honeypot guard: {label} is None — skip")
        return False
    try:
        if not (element.is_visible() and element.is_enabled()):
            print(f"[Facebook] Honeypot guard: {label} not visible/enabled — skip")
            return False
    except Exception as e:
        print(f"[Facebook] Honeypot guard: could not check {label} — skip ({e})")
        return False
    _human_scroll(page)
    _mouse_move_to(page, element)
    element.click()
    return True


# ---------------------------------------------------------------------------
# Group membership
# ---------------------------------------------------------------------------

def _browse_group_page_naturally(page):
    """
    Simulate a human landing on a group page and reading it before doing anything.
    Scrolls through the page, moves the mouse around, and pauses as if reading.
    """
    # Initial landing pause — feels like the page just loaded
    _human_delay(2, 4)

    # Scroll down slowly as if reading the group description / recent posts
    for _ in range(random.randint(2, 4)):
        _human_scroll(page)
        _human_delay(1.2, 2.8)

    # Move mouse to random spots as if scanning the page
    for _ in range(random.randint(3, 5)):
        page.mouse.move(
            random.randint(150, 1100),
            random.randint(100, 600),
        )
        time.sleep(random.uniform(0.2, 0.7))

    # Scroll back up slightly — humans often do this
    if random.random() < 0.6:
        page.evaluate("window.scrollBy(0, -150)")
        _human_delay(0.8, 1.5)

    # Final reading pause before taking any action
    _human_delay(2, 4)


def _handle_join_popup(page):
    """
    After clicking Join, a confirmation popup or questions modal may appear.
    Handle it with human-like timing — read it, then interact naturally.
    """
    _human_delay(1.5, 3.0)   # pause as if the popup just appeared and we're reading it

    # Scroll within the modal slightly
    try:
        page.evaluate("window.scrollBy(0, 80)")
        _human_delay(0.5, 1.2)
    except Exception:
        pass

    # Move mouse around the modal area as if reading
    for _ in range(random.randint(2, 4)):
        page.mouse.move(
            random.randint(400, 900),
            random.randint(200, 500),
        )
        time.sleep(random.uniform(0.3, 0.8))

    _human_delay(1.0, 2.5)   # pause before deciding to click

    # Confirm / Next / Join button inside the popup
    popup_confirm_selectors = [
        "div[role='button']:has-text('Join group')",
        "div[role='button']:has-text('הצטרף לקבוצה')",
        "div[role='button']:has-text('Confirm')",
        "div[role='button']:has-text('אשר')",
        "div[role='button']:has-text('Next')",
        "div[role='button']:has-text('הבא')",
        "button:has-text('Join')",
        "button:has-text('Confirm')",
    ]

    for selector in popup_confirm_selectors:
        try:
            btn = page.query_selector(selector)
            if btn and btn.is_visible():
                _human_delay(0.5, 1.5)   # micro-pause before clicking
                if _safe_click(page, btn, f"join popup confirm ({selector})"):
                    print("[Facebook] Join popup confirmed")
                    _human_delay(2.0, 4.0)
                    return
        except Exception:
            continue


def _join_group_from_url(page, post_url: str):
    """Navigate to the group page and click Join if not a member."""
    match = re.search(r"facebook\.com/(groups/[^/]+)", post_url)
    if not match:
        return

    group_url = f"https://www.facebook.com/{match.group(1)}/"
    print(f"[Facebook] Checking group membership: {group_url}")
    page.goto(group_url, wait_until="domcontentloaded", timeout=30000)

    # Read the group page naturally before doing anything
    _browse_group_page_naturally(page)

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
            if btn and btn.is_visible():
                # Scroll the button into view and pause before clicking
                btn.scroll_into_view_if_needed()
                _human_delay(1.0, 2.5)   # hesitation before clicking Join

                print("[Facebook] Joining group...")
                if _safe_click(page, btn, "Join group button"):
                    # Handle any popup or questions modal that appears after clicking
                    _handle_join_popup(page)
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
            if btn and btn.is_visible():
                # Pause and move mouse naturally before clicking
                btn.scroll_into_view_if_needed()
                _human_delay(1.5, 3.0)

                print("[Facebook] Joining group from post page...")
                if _safe_click(page, btn, "Join group (post page)"):
                    # Handle the popup with human timing
                    _handle_join_popup(page)
                    _human_delay(2, 4)
                    page.goto(post_url, wait_until="domcontentloaded", timeout=30000)
                    _human_delay(4, 6)
                    return
        except Exception:
            continue


# ---------------------------------------------------------------------------
# Overlays / triggers
# ---------------------------------------------------------------------------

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
            if btn:
                _safe_click(page, btn, f"overlay dismiss ({selector})")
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
                if _safe_click(page, btn, f"comment trigger ({selector})"):
                    print(f"[Facebook] Comment trigger clicked: {selector}")
                    return
        except Exception:
            continue
    page.screenshot(path=os.path.join(_SCREENSHOT_DIR, "fb_no_trigger.png"))
    print("[Facebook] No comment trigger found — proceeding anyway")


# ---------------------------------------------------------------------------
# Comment posting
# ---------------------------------------------------------------------------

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
            _human_scroll(page)
            page.evaluate("window.scrollBy(0, 400)")
            _human_delay(1, 2)
            comment_box = _find_comment_box(page)

        if not comment_box:
            page.screenshot(path=os.path.join(_SCREENSHOT_DIR, "fb_no_comment_box.png"))
            print("[Facebook] Comment box not found")
            return False, False

        # Click to activate the editor
        comment_box.scroll_into_view_if_needed()
        _human_delay(0.5, 1.0)
        if not _safe_click(page, comment_box, "comment box"):
            print("[Facebook] Comment box click blocked by honeypot guard")
            return False, False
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

        # Type comment with human-like delays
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
                if _safe_click(page, first_in_group, f"radio[{name}]"):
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
                    if _safe_click(page, cb, "participation checkbox"):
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
                    if _safe_click(page, label, "group rules label"):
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
            if _safe_click(page, submit_btn, "Participation Review Submit"):
                print("[Facebook] Participation Review submitted")
                return True
    except Exception:
        pass

    try:
        fallback_btn = page.query_selector("button:has-text('Submit')")
        if _safe_click(page, fallback_btn, "Submit (fallback)"):
            print("[Facebook] Participation Review submitted (fallback)")
            return True
    except Exception as e:
        print(f"[Facebook] Could not submit modal: {e}")

    return False


# ---------------------------------------------------------------------------
# DM sending
# ---------------------------------------------------------------------------

def _send_dm(page, dm_text: str) -> bool:
    """Attempt to send a DM to the post author."""
    try:
        allowed, reason = _check_and_record_dm()
        if not allowed:
            print(f"[Facebook] DM rate limit: {reason}")
            return False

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

        if not _safe_click(page, author_link, "author link"):
            print("[Facebook] Author link click blocked by honeypot guard")
            return False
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

        if not _safe_click(page, msg_button, "Message button"):
            print("[Facebook] Message button click blocked by honeypot guard")
            return False
        _human_delay(2, 3)

        messenger_input = page.wait_for_selector(
            "div[role='textbox'][aria-label*='message']",
            timeout=5000
        )
        if not messenger_input:
            return False

        if not _safe_click(page, messenger_input, "Messenger input"):
            return False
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


# ---------------------------------------------------------------------------
# Block detection
# ---------------------------------------------------------------------------

def _check_for_block(page) -> bool:
    """Check if Facebook is showing a security challenge — URL only to avoid false positives."""
    blocked_urls = ["checkpoint", "two_step_verification", "login"]
    try:
        return any(signal in page.url.lower() for signal in blocked_urls)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Human-like behaviour helpers
# ---------------------------------------------------------------------------

def _mouse_move_to(page, element):
    """Move mouse to element center via a curved path with jitter — simulates human hand movement."""
    try:
        box = element.bounding_box()
        if not box:
            return
        target_x = box["x"] + box["width"] / 2 + random.uniform(-4, 4)
        target_y = box["y"] + box["height"] / 2 + random.uniform(-4, 4)

        # Start from a random nearby position
        start_x = target_x + random.uniform(-200, 200)
        start_y = target_y + random.uniform(-150, 150)
        start_x = max(0, min(start_x, 1280))
        start_y = max(0, min(start_y, 800))

        # Move in steps using smooth ease-in-out with per-step jitter
        steps = random.randint(8, 16)
        for i in range(1, steps + 1):
            t = i / steps
            ease = t * t * (3 - 2 * t)  # smoothstep
            x = start_x + (target_x - start_x) * ease + random.uniform(-2, 2)
            y = start_y + (target_y - start_y) * ease + random.uniform(-2, 2)
            page.mouse.move(x, y)
            time.sleep(random.uniform(0.008, 0.025))

        # Final precise position
        page.mouse.move(target_x, target_y)
    except Exception:
        pass


def _human_scroll(page):
    """Small random scroll up/down to simulate a human reading the page."""
    if page is None:
        return
    direction = random.choice([-1, 1])
    amount = random.randint(50, 200)
    try:
        page.evaluate(f"window.scrollBy(0, {direction * amount})")
        time.sleep(random.uniform(0.2, 0.5))
    except Exception:
        pass


def _type_humanly(page, text: str):
    """Type text word by word with randomised delays to avoid bot detection."""
    _human_scroll(page)
    words = text.split(" ")
    for i, word in enumerate(words):
        for char in word:
            page.keyboard.type(char)
            time.sleep(random.uniform(0.03, 0.12))
        if i < len(words) - 1:
            page.keyboard.type(" ")
            # Delay between words
            time.sleep(random.uniform(0.2, 0.6))
            # Occasional mid-sentence thinking pause (~15% of word boundaries)
            if random.random() < 0.15:
                time.sleep(random.uniform(0.5, 1.5))


def _human_delay(min_sec: float, max_sec: float):
    """Random sleep to simulate human timing."""
    time.sleep(random.uniform(min_sec, max_sec))


# ---------------------------------------------------------------------------
# Rate limiting
# ---------------------------------------------------------------------------

def _load_rate_state() -> dict:
    if os.path.exists(RATE_LIMIT_FILE):
        try:
            with open(RATE_LIMIT_FILE) as f:
                return json.load(f)
        except Exception:
            pass
    return {"hourly_comments": [], "daily_comments": [], "hourly_dms": [], "session_start": 0, "consecutive_failures": 0}


def _save_rate_state(state: dict):
    try:
        with open(RATE_LIMIT_FILE, "w") as f:
            json.dump(state, f)
    except Exception as e:
        print(f"[RateLimit] Could not save state: {e}")


def _load_config_limits() -> tuple:
    """Return (max_comments_per_hour, max_dms_per_hour, max_comments_per_day, max_session_hours, max_consecutive_failures)."""
    try:
        with open(CONFIG_PATH) as f:
            cfg = json.load(f)
        return (
            cfg.get("max_comments_per_hour", MAX_COMMENTS_PER_HOUR),
            cfg.get("max_dms_per_hour", MAX_DMS_PER_HOUR),
            cfg.get("max_comments_per_day", MAX_COMMENTS_PER_DAY),
            cfg.get("max_session_hours", MAX_SESSION_HOURS),
            cfg.get("max_consecutive_failures", MAX_CONSECUTIVE_FAILURES),
        )
    except Exception:
        return MAX_COMMENTS_PER_HOUR, MAX_DMS_PER_HOUR, MAX_COMMENTS_PER_DAY, MAX_SESSION_HOURS, MAX_CONSECUTIVE_FAILURES


def _check_and_record_comment() -> tuple:
    """Returns (allowed: bool, reason: str). Records the comment if allowed."""
    max_per_hour, _, max_daily, max_sess_hrs, max_consec = _load_config_limits()
    now = time.time()
    with _rate_lock:
        state = _load_rate_state()

        state["hourly_comments"] = [t for t in state.get("hourly_comments", []) if now - t < 3600]
        state["daily_comments"] = [t for t in state.get("daily_comments", []) if now - t < 86400]

        if state.get("consecutive_failures", 0) >= max_consec:
            _save_rate_state(state)
            return False, f"{max_consec} consecutive failures — manual review required"

        session_start = state.get("session_start", 0)
        if session_start and (now - session_start) > max_sess_hrs * 3600:
            if (now - session_start) < 12 * 3600:
                _save_rate_state(state)
                return False, f"{max_sess_hrs}-hour operation limit reached — rest required"
            else:
                state["session_start"] = now

        if len(state["hourly_comments"]) >= max_per_hour:
            _save_rate_state(state)
            return False, f"Hourly limit reached ({max_per_hour}/hour)"

        if len(state["daily_comments"]) >= max_daily:
            _save_rate_state(state)
            return False, f"Daily limit reached ({max_daily}/day)"

        if not session_start:
            state["session_start"] = now
        state["hourly_comments"].append(now)
        state["daily_comments"].append(now)
        _save_rate_state(state)
    return True, ""


def _check_and_record_dm() -> tuple:
    """Returns (allowed: bool, reason: str). Records the DM if allowed."""
    _, max_dms_per_hour, _, _, _ = _load_config_limits()
    now = time.time()
    with _rate_lock:
        state = _load_rate_state()
        state["hourly_dms"] = [t for t in state.get("hourly_dms", []) if now - t < 3600]

        if len(state["hourly_dms"]) >= max_dms_per_hour:
            _save_rate_state(state)
            return False, f"DM hourly limit reached ({max_dms_per_hour}/hour)"

        state["hourly_dms"].append(now)
        _save_rate_state(state)
    return True, ""


def _record_comment_failure() -> int:
    """Increments consecutive failure counter and returns the new count."""
    with _rate_lock:
        state = _load_rate_state()
        state["consecutive_failures"] = state.get("consecutive_failures", 0) + 1
        _save_rate_state(state)
    print(f"[RateLimit] Consecutive failures: {state['consecutive_failures']}")
    return state["consecutive_failures"]


def _reset_consecutive_failures():
    with _rate_lock:
        state = _load_rate_state()
        if state.get("consecutive_failures", 0) > 0:
            state["consecutive_failures"] = 0
            _save_rate_state(state)


# ---------------------------------------------------------------------------
# Telegram notifications
# ---------------------------------------------------------------------------

def _send_telegram(message: str):
    try:
        with open(CONFIG_PATH) as f:
            cfg = json.load(f)
        token = cfg.get("telegram_bot_token", "")
        chat_id = cfg.get("telegram_chat_id", "")
        if not token or not chat_id:
            print("[Telegram] Bot token or chat ID not configured — skipping notification")
            return
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message},
            timeout=10,
        )
    except Exception as e:
        print(f"[Telegram] Failed to send notification: {e}")
