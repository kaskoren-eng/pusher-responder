# Facebook Anti-Bot Awareness Guide

> **MANDATORY READ** — Before making any change to `facebook_poster.py` or any file
> that touches browser automation, read this file in full.
> Every decision must be evaluated against the detection layers described here.

---

## How Facebook Detects Bots (EDM System)

Facebook's anti-bot system (internally called "External Data Misuse" / EDM) does not
work as a simple block/allow rule. It builds a **Risk Score** from multiple layers
simultaneously. You must stay low on ALL layers at the same time.

---

## Layer 1 — Browser Fingerprint

Facebook runs client-side scripts before any login to fingerprint the environment.

**What they check:**
- `navigator.webdriver` — Playwright/Selenium sets this to `true` automatically
- Canvas & WebGL rendering — each real GPU produces a unique signature; headless browsers produce a generic one
- Presence of automation-specific variables in `window` object
- Whether native browser functions like `setTimeout` or `fetch` have been modified

**Rules for this project:**
- NEVER use `playwright.chromium.launch()` — this opens a fake Chromium that exposes all of the above
- ALWAYS use `playwright.chromium.connect_over_cdp("http://localhost:9222")` to connect to a real Chrome instance
- Chrome must be launched manually with: `google-chrome --remote-debugging-port=9222 --user-data-dir=/tmp/chrome-profile`

---

## Layer 2 — Behavioral Analysis

Facebook uses Biometric Interaction Analysis to verify that a human is operating the browser.

**What they check:**
- Mouse movement — humans move in curves with acceleration and micro-jitters, not straight lines
- Keystroke dynamics — humans vary speed between letters and words, especially on harder words
- Scroll patterns — humans scroll, pause, scroll back, and move erratically before acting

**Rules for this project:**
- Every `click()` must be preceded by a simulated mouse movement with curve/jitter
- Typing must have random delays between characters AND between words
- Occasional mid-sentence pauses (500ms–1500ms) must simulate thinking
- Before every action, add a short random scroll to simulate reading behavior
- Never jump directly to an element — simulate natural page reading first

---

## Layer 3 — Network & Infrastructure

Facebook maintains a reputation database for all IP addresses.

**What they check:**
- Whether the IP belongs to a residential ISP or a data center (AWS, Google Cloud, VPS)
- TLS/SSL handshake signature (JA3) — each browser has a specific negotiation pattern; bot libraries use generic defaults
- Data center IPs accessing user-facing pages are flagged immediately

**Rules for this project:**
- The current setup runs on a VPS — this is a known risk
- If a Residential Proxy is added in the future, route ALL browser traffic through it
- Never change the TLS configuration of the Chrome instance — let it use its native settings
- Do not add custom headers or intercept network requests unless absolutely necessary

---

## Layer 4 — Honeypots

Facebook hides invisible elements in the HTML to catch crawlers and bots.

**What they do:**
- Place invisible links, buttons, or form fields in the DOM
- A human never sees or clicks them
- A bot that reads the DOM and clicks all elements will trigger them instantly

**Rules for this project:**
- ALWAYS check `element.is_visible() and element.is_enabled()` before ANY click
- Never iterate over all elements and click them
- If an element is not visible — skip it completely and log a warning
- Never interact with elements that have `display:none`, `visibility:hidden`, or `opacity:0`

---

## Layer 5 — Graph-Based AI & Activity Velocity

Facebook's unique advantage is the Social Graph — it monitors not just actions but patterns.

**What they check:**
- Rate of "meaningful" actions (comments, DMs, likes) — not just raw requests per second
- Clusters of similar accounts acting in patterns (same timing, same IP range)
- Accounts with no mutual friends sending mass messages
- Consistent intervals between actions (bots are too regular)

**Rules for this project:**
- Max 5 comments per hour
- Max 30 comments per day (tracked in local JSON)
- Max 3 DMs per hour
- Delays between actions must be random: 45–180 seconds (never fixed intervals)
- Never run more than 6 hours straight — build in a mandatory rest period
- If daily limit is reached, stop the agent and notify the user via Telegram

---

## Layer 6 — Account Trust Score

Facebook assigns a Trust Score to every account based on its history.

**What affects it:**
- Account age — older accounts get more tolerance
- Organic activity history — real posts, real friends, real interactions
- Previous violations or checkpoints on the account
- Whether the account has completed identity verification

**Rules for this project:**
- Always use an established, aged Facebook account — never a fresh account
- After any soft block or warning, stop all automation for 48–72 hours
- Do manual organic activity (likes, scrolling, a real comment) before restarting automation
- If a CAPTCHA or checkpoint appears — stop immediately, alert user via Telegram, do not attempt to bypass

---

## Shadow Throttling — The Silent Killer

Facebook does not always ban immediately. Instead they may:
- Make the site load slowly
- Limit search results silently
- Reduce the reach of posted comments without notifying the user

**This means:** lack of a ban does not mean the account is safe.
Monitor engagement on comments regularly to detect shadow throttling.

---

## Emergency Stop Rules

Stop the agent immediately and alert the user via Telegram if ANY of the following occur:
- A CAPTCHA or security challenge appears
- Facebook shows a "suspicious activity" warning
- Login is required mid-session (session expired or forced logout)
- Comment posting fails 3 times in a row
- Daily limit of 30 comments is reached

---

## Quick Reference — Do and Don't

| Do | Don't |
|---|---|
| Connect to real Chrome via CDP | Launch Playwright Chromium directly |
| Check `is_visible()` before every click | Click elements found only in DOM |
| Use random delays between all actions | Use fixed intervals between actions |
| Run on aged, trusted Facebook accounts | Run on new or unverified accounts |
| Stop immediately on any warning | Retry through a CAPTCHA or checkpoint |
| Scroll naturally before acting | Jump directly to target elements |
| Track daily limits in a local file | Rely only on hourly rate limits |