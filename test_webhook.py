#!/usr/bin/env python3
"""
test_webhook.py — Send a fake lead to the local webhook server.

Usage:
  python test_webhook.py
  python test_webhook.py <facebook_post_url>

Replace POST_URL below with a real Facebook post you want the agent to respond to.
The agent will generate a real GPT-4o comment and post it, so use a post you control
or one where a test comment is acceptable.
"""

import sys
import json
import requests

WEBHOOK_URL = "http://localhost:5000/webhook"

POST_URL = sys.argv[1] if len(sys.argv) > 1 else "https://www.facebook.com/groups/YOUR_GROUP/posts/YOUR_POST_ID"

payload = {
    "post_link": POST_URL,
    "post_content": (
        "שלום לכולם, אני מחפש שירות טוב לעסק שלי. "
        "מישהו יכול להמליץ? תודה רבה!"
    ),
    "author_name": "ישראל ישראלי",
    "group_name": "קבוצת בדיקה",
}

print(f"Sending test lead to {WEBHOOK_URL}")
print(f"Post URL: {POST_URL}")
print(f"Payload: {json.dumps(payload, ensure_ascii=False, indent=2)}\n")

try:
    resp = requests.post(WEBHOOK_URL, json=payload, timeout=10)
    print(f"Response: {resp.status_code} — {resp.json()}")
    print("\nAgent is now processing in the background.")
    print("Watch the terminal running webhook_listener.py for live logs.")
except requests.ConnectionError:
    print("ERROR: Could not connect to localhost:5000")
    print("Make sure the agent is running: python webhook_listener.py")
