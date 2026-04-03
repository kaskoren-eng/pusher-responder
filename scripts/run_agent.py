#!/usr/bin/env python3
"""
Pusher Responder - Main Agent Loop
Polls Telegram, generates responses, posts to Facebook.
"""

import json
import os
import time
import random
from datetime import datetime, timedelta
from collections import deque

from telegram_reader import get_new_messages, parse_pusher_alert, send_status_message
from openai_generator import generate_response
from facebook_poster import post_comment_and_dm

CONFIG_PATH = os.path.expanduser("~/.openclaw/skills/pusher-responder/pusher_config.json")
STATE_PATH = os.path.expanduser("~/.openclaw/skills/pusher-responder/state.json")


def load_config() -> dict:
    if not os.path.exists(CONFIG_PATH):
        print("❌ Config not found. Run `python scripts/setup.py` first.")
        exit(1)
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def load_state() -> dict:
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, "r") as f:
            return json.load(f)
    return {"last_update_id": 0}


def save_state(state: dict):
    os.makedirs(os.path.dirname(STATE_PATH), exist_ok=True)
    with open(STATE_PATH, "w") as f:
        json.dump(state, f)


class RateLimiter:
    """Tracks actions per hour to stay within safe limits."""

    def __init__(self, max_comments_per_hour: int, max_dms_per_hour: int):
        self.max_comments = max_comments_per_hour
        self.max_dms = max_dms_per_hour
        self.comment_times = deque()
        self.dm_times = deque()

    def _prune(self, queue: deque):
        cutoff = datetime.now() - timedelta(hours=1)
        while queue and queue[0] < cutoff:
            queue.popleft()

    def can_comment(self) -> bool:
        self._prune(self.comment_times)
        return len(self.comment_times) < self.max_comments

    def can_dm(self) -> bool:
        self._prune(self.dm_times)
        return len(self.dm_times) < self.max_dms

    def record_comment(self):
        self.comment_times.append(datetime.now())

    def record_dm(self):
        self.dm_times.append(datetime.now())

    def status(self) -> str:
        self._prune(self.comment_times)
        self._prune(self.dm_times)
        return (
            f"Comments this hour: {len(self.comment_times)}/{self.max_comments} | "
            f"DMs this hour: {len(self.dm_times)}/{self.max_dms}"
        )


def run():
    config = load_config()
    state = load_state()

    limiter = RateLimiter(
        max_comments_per_hour=config.get("max_comments_per_hour", 8),
        max_dms_per_hour=config.get("max_dms_per_hour", 3),
    )

    bot_token = config["telegram_bot_token"]
    chat_id = config["telegram_chat_id"]

    print("\n🦞 Pusher Responder Agent Started")
    print(f"Polling Telegram for Pusher alerts...")
    print(f"Rate limits: {limiter.status()}\n")

    send_status_message(bot_token, chat_id, "🦞 Pusher Responder agent is now running.")

    offset = state.get("last_update_id", 0) + 1

    try:
        while True:
            messages = get_new_messages(bot_token, chat_id, offset)

            for update in messages:
                offset = update["update_id"] + 1
                state["last_update_id"] = update["update_id"]
                save_state(state)

                msg = update.get("message", {})
                text = msg.get("text", "")

                if not text:
                    continue

                alert = parse_pusher_alert(text)
                if not alert:
                    continue

                print(f"\n📬 New Pusher alert received")
                print(f"   Keyword: {alert.get('keyword', 'N/A')}")
                print(f"   Group: {alert.get('group_name', 'N/A')}")
                print(f"   Post: {alert.get('post_content', '')[:80]}...")

                # Check rate limits
                if not limiter.can_comment():
                    print("⏸️  Comment rate limit reached — skipping this alert")
                    send_status_message(
                        bot_token, chat_id,
                        "⏸️ Rate limit reached. Skipping alert for now."
                    )
                    continue

                # Generate response
                print("🤖 Generating response with OpenAI...")
                try:
                    response = generate_response(
                        post_content=alert["post_content"],
                        business_prompts=alert.get("prompts", ""),
                        business_name=config.get("business_name", ""),
                        business_description=config.get("business_description", ""),
                        contact_link=config.get("contact_link", ""),
                        tone=config.get("response_tone", "professional"),
                        language=config.get("language", "Hebrew"),
                        api_key=config["openai_api_key"],
                        model=config.get("openai_model", "gpt-4o")
                    )
                except Exception as e:
                    print(f"❌ OpenAI error: {e}")
                    continue

                print(f"💬 Comment: {response['comment'][:100]}...")
                print(f"📩 DM: {response['dm'][:100]}...")

                # Human-like delay before posting
                delay = random.randint(
                    config.get("min_delay_seconds", 45),
                    config.get("max_delay_seconds", 180)
                )
                print(f"⏳ Waiting {delay}s before posting (human simulation)...")
                time.sleep(delay)

                # Post to Facebook
                print("🌐 Opening Facebook post...")
                post_result = post_comment_and_dm(
                    post_url=alert["post_link"],
                    comment_text=response["comment"],
                    dm_text=response["dm"] if limiter.can_dm() else "",
                    cookies_path=config["facebook_cookies_path"],
                    headless=True
                )

                if post_result["comment_posted"]:
                    limiter.record_comment()
                if post_result["dm_sent"]:
                    limiter.record_dm()

                # Report back via Telegram
                status_lines = ["✅ Pusher Responder — action taken"]
                status_lines.append(f"📝 Comment posted: {'✅' if post_result['comment_posted'] else '❌'}")
                status_lines.append(f"📩 DM sent: {'✅' if post_result['dm_sent'] else '❌'}")
                if post_result.get("error"):
                    status_lines.append(f"⚠️ Error: {post_result['error']}")
                status_lines.append(f"\n{limiter.status()}")

                send_status_message(bot_token, chat_id, "\n".join(status_lines))

                print(f"\n{limiter.status()}\n")

            # Poll every 15 seconds
            time.sleep(15)

    except KeyboardInterrupt:
        print("\n🛑 Agent stopped by user.")
        send_status_message(bot_token, chat_id, "🛑 Pusher Responder agent stopped.")
        save_state(state)


if __name__ == "__main__":
    run()
