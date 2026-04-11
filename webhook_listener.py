#!/usr/bin/env python3
"""
Webhook Listener - מקבל פוסטים מ-Make ומפעיל את הסוכן
"""

from flask import Flask, request, jsonify
import json
import os
import sys
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "core"))

from openai_generator import generate_response
from facebook_poster import post_comment_and_dm

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "pusher_config.json")

app = Flask(__name__)


def load_config():
    with open(CONFIG_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def handle_post(data):
    """Process a post and respond on Facebook."""
    config = load_config()

    post_link = data.get("url", "")
    post_content = data.get("description", "")
    author_name = data.get("author_name", "")
    group_name = data.get("group_name", "")
    posted_at = data.get("posted_at", "")

    if not post_content or not post_link:
        print("[Agent] Missing url or description - skipping")
        return

    print(f"\n[Agent] New post received")
    print(f"[Agent] Author: {author_name} | Group: {group_name} | Posted: {posted_at}")
    print(f"[Agent] Content: {post_content[:100]}...")

    # Generate response
    print("[Agent] Generating response with OpenAI...")
    try:
        response = generate_response(
            post_content=post_content,
            business_prompts=config.get("business_prompts", ""),
            business_name=config.get("business_name", ""),
            business_description=config.get("business_description", ""),
            contact_link=config.get("contact_link", ""),
            tone=config.get("response_tone", "professional"),
            language=config.get("language", "Hebrew"),
            api_key=config["openai_api_key"],
            model=config.get("openai_model", "gpt-4o")
        )
    except Exception as e:
        print(f"[Agent] OpenAI error: {e}")
        return

    print(f"[Agent] Comment: {response['comment'][:100]}...")
    print(f"[Agent] DM: {response['dm'][:100]}...")

    # Post to Facebook
    print("[Agent] Opening Facebook post...")
    result = post_comment_and_dm(
        post_url=post_link,
        comment_text=response["comment"],
        dm_text=response["dm"],
        cookies_path=config.get("facebook_cookies_path", ""),
        headless=True,
        expected_profile_name=config.get("facebook_profile_name", ""),
        fb_email=config.get("facebook_email", ""),
        fb_password=config.get("facebook_password", "")
    )

    print(f"[Agent] Comment posted: {result['comment_posted']}")
    print(f"[Agent] DM sent: {result['dm_sent']}")
    if result.get("error"):
        print(f"[Agent] Error: {result['error']}")


@app.route("/webhook", methods=["POST"])
def webhook():
    """Receive post data from Make."""
    try:
        data = request.json
        if not data:
            return jsonify({"status": "error", "message": "No data received"}), 400

        print(f"\n[Webhook] Received data from Make")

        # Process in background so Make doesn't timeout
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