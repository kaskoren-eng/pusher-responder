#!/usr/bin/env python3
"""
Reads and parses Pusher alerts from Telegram.
"""

import re
import requests


def get_new_messages(bot_token: str, chat_id: str, offset: int = 0) -> list:
    """Fetch new messages from Telegram bot."""
    url = f"https://api.telegram.org/bot{bot_token}/getUpdates"
    params = {"offset": offset, "timeout": 30, "allowed_updates": ["message"]}
    
    try:
        response = requests.get(url, params=params, timeout=35)
        data = response.json()
        if data.get("ok"):
            return data.get("result", [])
    except Exception as e:
        print(f"[Telegram] Error fetching messages: {e}")
    return []


def parse_pusher_alert(text: str) -> dict | None:
    """
    Parse a Pusher Telegram alert into structured data.
    
    Expected format:
    Post content:
    <post text>
    
    Post link: <url>
    Keyword: #<keyword>
    Prompts: <business profile>
    Group source: <group name> (<group url>)
    """
    if "Post content:" not in text:
        return None

    result = {}

    # Extract post content (everything between "Post content:" and "Post link:")
    content_match = re.search(
        r"Post content:\s*\n(.*?)\n\s*(?:🌐\s*)?Post link:",
        text,
        re.DOTALL
    )
    if content_match:
        result["post_content"] = content_match.group(1).strip()
    else:
        return None

    # Extract post link
    link_match = re.search(r"Post link[:\s]*\(?([https://][^\s\)]+)", text)
    if link_match:
        result["post_link"] = link_match.group(1).strip()
    else:
        return None

    # Extract keyword
    keyword_match = re.search(r"Keyword:\s*(.+)", text)
    if keyword_match:
        result["keyword"] = keyword_match.group(1).strip()

    # Extract prompts (business profile)
    prompts_match = re.search(r"Prompts:\s*(.*?)(?:\nGroup source:|$)", text, re.DOTALL)
    if prompts_match:
        result["prompts"] = prompts_match.group(1).strip()

    # Extract group source
    group_match = re.search(r"Group source:\s*(.+?)(?:\s*\(|$)", text)
    if group_match:
        result["group_name"] = group_match.group(1).strip()

    group_url_match = re.search(r"Group source:.*?\((https://[^\)]+)\)", text)
    if group_url_match:
        result["group_url"] = group_url_match.group(1).strip()

    return result


def send_status_message(bot_token: str, chat_id: str, message: str):
    """Send a status update back to the user via Telegram."""
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {"chat_id": chat_id, "text": message, "parse_mode": "HTML"}
    try:
        requests.post(url, json=payload, timeout=10)
    except Exception as e:
        print(f"[Telegram] Failed to send status: {e}")
