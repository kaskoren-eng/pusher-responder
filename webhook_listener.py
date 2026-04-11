#!/usr/bin/env python3
"""
Webhook Listener - מקבל פוסטים מ-Make ומפעיל את הסוכן
"""

from flask import Flask, request, jsonify
import json
import os
import sys
import threading
import requests

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "core"))

from openai_generator import generate_response
from facebook_poster import post_comment_and_dm

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "pusher_config.json")

app = Flask(__name__)


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def send_telegram(bot_token: str, chat_id: str, message: str):
    try:
        requests.post(
            f"https://api.telegram.org/bot{bot_token}/sendMessage",
            json={"chat_id": chat_id, "text": message},
            timeout=10
        )
    except Exception as e:
        print(f"[Telegram] Failed to send: {e}")


def handle_post(data):
    """Process a post and respond on Facebook."""
    config = load_config()
    bot_token = config.get("telegram_bot_token", "")
    chat_id = config.get("telegram_chat_id", "")

    post_link = data.get("post_link", "")
    post_content = data.get("post_content", "")
    author_name = data.get("author_name", "")
    group_name = data.get("group_name", "")

    if not post_content or not post_link:
        print("[Agent] Missing post_content or post_link - skipping")
        return

    print(f"\n[Agent] New post received from {author_name}")
    print(f"[Agent] Content: {post_content[:100]}...")

    # Generate response
    try:
        response = generate_response(
            post_content=post_content,
            api_key=config["openai_api_key"]
        )
    except Exception as e:
        msg = f"❌ OpenAI error\nAuthor: {author_name}\nError: {e}"
        print(f"[Agent] {msg}")
        send_telegram(bot_token, chat_id, msg)
        return

    if response["comment"].strip() == "NO_RESPONSE":
        msg = f"⏭️ Post skipped — not relevant\nAuthor: {author_name}\nPost: {post_content[:120]}..."
        print("[Agent] Post not relevant — skipping")
        send_telegram(bot_token, chat_id, msg)
        return

    print(f"[Agent] Comment: {response['comment'][:100]}...")

    # Post to Facebook
    print("[Agent] Opening Facebook post...")
    is_anonymous = author_name.lower() in ("anonymous participant", "anonymous", "")
    dm_text = "" if is_anonymous else response["dm"]

    result = post_comment_and_dm(
        post_url=post_link,
        comment_text=response["comment"],
        dm_text=dm_text,
        headless=False
    )

    if result["comment_posted"]:
        msg = (
            f"✅ Comment posted\n"
            f"Author: {author_name}\n"
            f"Group: {group_name}\n"
            f"Comment: {response['comment'][:200]}\n"
            f"Link: {post_link}"
        )
    else:
        msg = (
            f"❌ Comment failed\n"
            f"Author: {author_name}\n"
            f"Error: {result.get('error', 'Unknown')}\n"
            f"Link: {post_link}"
        )

    print(f"[Agent] Comment posted: {result['comment_posted']}")
    if result.get("error"):
        print(f"[Agent] Error: {result['error']}")

    send_telegram(bot_token, chat_id, msg)


@app.route("/webhook", methods=["POST"])
def webhook():
    """Receive post data from Make."""
    try:
        data = request.json
        if not data:
            return jsonify({"status": "error", "message": "No data received"}), 400

        print(f"\n[Webhook] Received data from Make: {data}")

        thread = threading.Thread(target=handle_post, args=(data,))
        thread.daemon = True
        thread.start()

        return jsonify({"status": "ok", "message": "Processing started"}), 200

    except Exception as e:
        print(f"[Webhook] Error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/health", methods=["GET"])
def health():
    """Health check endpoint."""
    return jsonify({"status": "running"}), 200


if __name__ == "__main__":
    print("\n🦞 Pusher Webhook Listener Started")
    print("Listening on port 5000...")
    print("Webhook URL: /webhook")
    app.run(host="0.0.0.0", port=5000, debug=False)
