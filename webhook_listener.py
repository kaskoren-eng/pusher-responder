#!/usr/bin/env python3
"""
Webhook Listener — receives posts from Make.com and runs the agent pipeline.
"""

from flask import Flask, request, jsonify, render_template
import json
import os
import sys
import threading
import time
import requests
from datetime import datetime, timedelta

sys.stdout.reconfigure(encoding="utf-8", errors="replace")
sys.stderr.reconfigure(encoding="utf-8", errors="replace")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "core"))

from openai_generator import generate_response
from facebook_poster import post_comment_and_dm
from activity_log import init_db, log, stats, recent, daily_summary_text, already_commented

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


def handle_post(data) -> str:
    """
    Process a post and respond on Facebook.
    Returns status: 'commented', 'skipped', 'declined', 'error', 'invalid'
    """
    config = load_config()
    bot_token    = config.get("telegram_bot_token", "")
    chat_id      = config.get("telegram_chat_id", "")
    post_link    = data.get("post_link", "")
    post_content = data.get("post_content", "")
    author_name  = data.get("author_name", "")
    group_name   = data.get("group_name", "")

    if not post_content or not post_link:
        print("[Agent] Missing post_content or post_link — skipping")
        return "invalid"

    if already_commented(post_link):
        print(f"[Agent] Already commented on this post — skipping: {post_link}")
        return "duplicate"

    print(f"\n[Agent] New post from: {post_link}")
    print(f"[Agent] Author: {author_name} | Group: {group_name}")

    # Generate response
    try:
        response = generate_response(
            post_content=post_content,
            api_key=config["openai_api_key"],
            author_name=author_name,
        )
    except Exception as e:
        msg = f"❌ OpenAI error\nAuthor: {author_name}\nError: {e}"
        print(f"[Agent] {msg}")
        send_telegram(bot_token, chat_id, msg)
        log(post_link, post_content, author_name, group_name, "error", error_text=str(e))
        return "error"

    if response["comment"].strip() == "NO_RESPONSE":
        msg = f"⏭️ Post skipped — not relevant\nAuthor: {author_name}\nPost: {post_content[:120]}..."
        print("[Agent] Post not relevant — skipping")
        send_telegram(bot_token, chat_id, msg)
        log(post_link, post_content, author_name, group_name, "skipped")
        return "skipped"

    print(f"[Agent] Comment generated ({len(response['comment'])} chars)")

    # Post to Facebook
    is_anonymous = author_name.lower() in ("anonymous participant", "anonymous", "")
    dm_text = "" if is_anonymous else response["dm"]

    result = post_comment_and_dm(
        post_url=post_link,
        comment_text=response["comment"],
        dm_text=dm_text,
    )

    if result["comment_posted"]:
        msg = (
            f"✅ Comment posted\n"
            f"Author: {author_name}\n"
            f"Group: {group_name}\n"
            f"Comment: {response['comment'][:200]}\n"
            f"Link: {post_link}"
        )
        send_telegram(bot_token, chat_id, msg)
        log(post_link, post_content, author_name, group_name, "commented", comment_text=response["comment"])
        return "commented"
    else:
        error = result.get("error", "Unknown")
        msg = (
            f"❌ Comment failed\n"
            f"Author: {author_name}\n"
            f"Error: {error}\n"
            f"Link: {post_link}"
        )
        send_telegram(bot_token, chat_id, msg)
        log(post_link, post_content, author_name, group_name, "error", error_text=error)
        return "error"


def _daily_summary_loop(bot_token: str, chat_id: str):
    """Send a daily summary to Telegram every day at 09:00."""
    while True:
        now = datetime.now()
        # Seconds until next 09:00
        next_run = now.replace(hour=9, minute=0, second=0, microsecond=0)
        if now >= next_run:
            next_run = next_run + timedelta(days=1)
        wait = (next_run - now).total_seconds()
        time.sleep(wait)
        try:
            send_telegram(bot_token, chat_id, daily_summary_text())
            print("[Agent] Daily summary sent to Telegram")
        except Exception as e:
            print(f"[Agent] Daily summary error: {e}")


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/webhook", methods=["POST"])
def webhook():
    """Receive post data from Make.com."""
    try:
        config = load_config()
        secret = config.get("webhook_secret", "")
        if secret and request.headers.get("X-Webhook-Secret") != secret:
            return jsonify({"status": "unauthorized"}), 401

        data = request.json
        if not data:
            return jsonify({"status": "error", "message": "No data received"}), 400
        print(f"\n[Webhook] Received post: {data.get('post_link', 'no link')}")
        thread = threading.Thread(target=handle_post, args=(data,))
        thread.daemon = True
        thread.start()
        return jsonify({"status": "ok", "message": "Processing started"}), 200
    except Exception as e:
        print(f"[Webhook] Error: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500


@app.route("/health", methods=["GET"])
def health():
    return jsonify({"status": "running"}), 200


@app.route("/dashboard", methods=["GET"])
def dashboard():
    return render_template(
        "dashboard.html",
        today=stats(1),
        week=stats(7),
        month=stats(30),
        rows=recent(100),
    )


@app.route("/stats", methods=["GET"])
def stats_api():
    """JSON stats endpoint."""
    return jsonify({
        "today": stats(1),
        "week":  stats(7),
        "month": stats(30),
    })


# ── Startup ───────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    init_db()

    config = load_config()
    bot_token = config.get("telegram_bot_token", "")
    chat_id   = config.get("telegram_chat_id", "")

    # Start daily summary thread
    if bot_token and chat_id:
        t = threading.Thread(target=_daily_summary_loop, args=(bot_token, chat_id), daemon=True)
        t.start()
        print("[Agent] Daily Telegram summary scheduled at 09:00")

    print("\n[Agent] Pusher Responder Started")
    print("Listening on port 5000...")
    print("Dashboard: http://localhost:5000/dashboard")
    app.run(host="0.0.0.0", port=5000, debug=False)
