# Pusher Responder — Project Context

## What This Project Does

An automated Facebook lead-response agent. Pusher (a lead-scraping service) detects relevant Facebook posts and sends them to **Make** (make.com). Make forwards the data to this project's Flask webhook. The agent then:

1. Receives the post via `/webhook`
2. Generates a human-sounding comment + DM using OpenAI GPT-4o
3. Opens the Facebook post via Playwright (headless Chromium)
4. Posts the comment publicly
5. Sends a DM to the post author

The agent acts as the **digital sales rep** of the configured business — not a bot. Every response must feel personal and directly reference something specific from the post.

---

## Architecture

```
Pusher (scraper) → Make (automation) → POST /webhook → Flask (webhook_listener.py)
                                                              ↓
                                                   openai_generator.py
                                                   (GPT-4o, system_prompt.txt)
                                                              ↓
                                                   facebook_poster.py
                                                   (Playwright, facebook_session.json)
```

**Entry point:** `webhook_listener.py` — Flask app on port 5000  
**Routes:**
- `POST /webhook` — receives post data from Make, processes in background thread
- `GET /health` — health check

---

## File Structure

```
pusher-responder/
├── CLAUDE.md                  — this file
├── webhook_listener.py        — Flask entry point, receives Make webhooks
├── setup_session.py           — one-time Facebook session setup (run manually)
├── pusher_config.json         — runtime config (secrets + business profile)
├── facebook_session.json      — saved Playwright browser session (git-ignored)
├── requirements.txt           — openai, playwright, requests, flask
├── core/
│   ├── openai_generator.py    — GPT-4o response generation
│   └── facebook_poster.py     — Playwright comment + DM automation
├── docs/
│   └── safety_guide.md        — Facebook rate limit rules
└── prompts/
    └── system_prompt.txt      — OpenAI system prompt (business identity + tone)
```

---

## Configuration (`pusher_config.json`)

Key fields:

| Field | Purpose |
|---|---|
| `openai_api_key` | GPT-4o access |
| `openai_model` | model to use (e.g. `gpt-4o`) |
| `facebook_cookies_path` | path to session file |
| `business_name` | used in system prompt context |
| `business_description` | what the business does |
| `response_tone` | tone instructions for responses |
| `contact_number` | included in DMs |
| `language` | response language (e.g. Hebrew) |
| `max_comments_per_hour` | rate limit (safe default: 8) |
| `max_dms_per_hour` | rate limit (safe default: 3) |
| `min_delay_seconds` / `max_delay_seconds` | random delay range between actions |

---

## Webhook Payload (from Make)

```json
{
  "url": "https://www.facebook.com/...",
  "description": "full post text",
  "author_name": "Jane Doe",
  "group_name": "Group Name",
  "posted_at": "2024-01-01T12:00:00"
}
```

The agent skips posts where `url` or `description` is missing. If OpenAI returns `NO_RESPONSE`, the post is considered irrelevant and skipped.

---

## OpenAI Response Format

The system prompt in `prompts/system_prompt.txt` instructs GPT-4o to return:

```
COMMENT: <public comment text>
DM: <private message text>
```

`openai_generator.py` parses this split. If the format is missing, the raw output is used for both.

---

## Facebook Automation (Playwright)

- Uses a **saved session** (`facebook_session.json`) — no login on every run
- To create/refresh the session: `python setup_session.py` (opens real browser, log in manually)
- Runs headless by default (`headless=True` in `webhook_listener.py`)
- Locale: `he-IL`, timezone: `Asia/Jerusalem` (Israeli user profile)
- Anti-detection: disables `navigator.webdriver`, randomizes typing speed and delays
- Block detection: checks for checkpoint URLs and "unusual activity" text after every navigation

---

## Safety Rules

See `docs/safety_guide.md` for full details. Critical limits:
- Max **8 comments/hour** (hard stop at 12)
- **45–180 second** random delay between actions
- Max **6 hours** continuous operation
- Agent **stops immediately** if Facebook shows a checkpoint, CAPTCHA, or block message

---

## Running

```bash
# Start the webhook server
python webhook_listener.py

# One-time session setup (only if facebook_session.json is missing or expired)
python setup_session.py
```

---

## Key Development Notes

- `core/` modules are imported via `sys.path.insert` in `webhook_listener.py` — no package install needed
- Posting runs in a **daemon thread** so Make's webhook call returns immediately (avoids timeout)
- The `prompts/system_prompt.txt` is the primary lever for tuning response quality — edit this to change business tone/identity
- Facebook selectors in `facebook_poster.py` may need updating if Facebook changes its DOM — marked with `# may need updating`
- There is currently **no rate-limiting enforcement** in code — the config fields exist but are not actively checked in the webhook loop
