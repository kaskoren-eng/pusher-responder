#!/usr/bin/env python3
"""
test_webhook.py — Send a test lead to the local webhook server.

Usage:
  python test_webhook.py <post_url> <post_content> <author_name> <group_name>

All arguments are optional — defaults are used for any omitted values.

Examples:
  python test_webhook.py "https://www.facebook.com/groups/xyz/posts/123/"
  python test_webhook.py "https://..." "content here" "John Doe" "My Group"
"""

import sys
import json
import requests

WEBHOOK_URL = "http://localhost:5000/webhook"

POST_URL     = sys.argv[1] if len(sys.argv) > 1 else "https://www.facebook.com/groups/YOUR_GROUP/posts/YOUR_POST_ID"
POST_CONTENT = sys.argv[2] if len(sys.argv) > 2 else "PASTE_REAL_POST_CONTENT_HERE"
AUTHOR_NAME  = sys.argv[3] if len(sys.argv) > 3 else "PASTE_REAL_AUTHOR_NAME_HERE"
GROUP_NAME   = sys.argv[4] if len(sys.argv) > 4 else "PASTE_REAL_GROUP_NAME_HERE"

payload = {
    "post_link":    POST_URL,
    "post_content": POST_CONTENT,
    "author_name":  AUTHOR_NAME,
    "group_name":   GROUP_NAME,
}

print(f"Sending test lead to {WEBHOOK_URL}")
print(f"Post URL: {POST_URL}")
print(f"Author:   {AUTHOR_NAME}")
print(f"Group:    {GROUP_NAME}")

try:
    resp = requests.post(WEBHOOK_URL, json=payload, timeout=10)
    print(f"\nResponse: {resp.status_code} -- {resp.json()}")
    print("Agent is now processing in the background.")
    print("Watch the terminal running webhook_listener.py for live logs.")
except requests.ConnectionError:
    print("ERROR: Could not connect to localhost:5000")
    print("Make sure the agent is running: python webhook_listener.py")
