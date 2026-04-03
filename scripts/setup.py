#!/usr/bin/env python3
"""
Pusher Responder - First-time setup wizard
Run this once to configure the agent for a client.
"""

import json
import os

CONFIG_PATH = os.path.expanduser("~/.openclaw/skills/pusher-responder/pusher_config.json")


def setup():
    print("\n🦞 Pusher Responder - Setup Wizard\n")
    print("This will configure the agent for your client.\n")

    config = {}

    # Telegram
    print("--- Telegram ---")
    config["telegram_bot_token"] = input("Telegram Bot Token: ").strip()
    config["telegram_chat_id"] = input("Telegram Chat ID (where Pusher sends alerts): ").strip()

    # OpenAI
    print("\n--- OpenAI ---")
    config["openai_api_key"] = input("OpenAI API Key: ").strip()
    config["openai_model"] = input("Model (default: gpt-4o): ").strip() or "gpt-4o"

    # Facebook
    print("\n--- Facebook ---")
    config["facebook_cookies_path"] = input(
        "Path to Facebook cookies JSON file (export from browser): "
    ).strip()

    # Business Profile
    print("\n--- Business Profile ---")
    print("This tells the AI how to respond on behalf of your client.")
    config["business_name"] = input("Business name: ").strip()
    config["business_description"] = input(
        "Describe the business (what do you offer, who is it for): "
    ).strip()
    config["response_tone"] = input(
        "Tone (e.g. professional, friendly, direct): "
    ).strip() or "professional and direct"
    config["contact_link"] = input(
        "Contact link (WhatsApp / Calendly / website): "
    ).strip()
    config["language"] = input("Response language (e.g. Hebrew, English): ").strip() or "Hebrew"

    # Rate Limits
    print("\n--- Rate Limits (Facebook Safety) ---")
    config["max_comments_per_hour"] = int(
        input("Max comments per hour (recommended: 8-10): ").strip() or "8"
    )
    config["max_dms_per_hour"] = int(
        input("Max DMs per hour (recommended: 3): ").strip() or "3"
    )
    config["min_delay_seconds"] = int(
        input("Min delay between actions in seconds (recommended: 45): ").strip() or "45"
    )
    config["max_delay_seconds"] = int(
        input("Max delay between actions in seconds (recommended: 180): ").strip() or "180"
    )

    # Save
    os.makedirs(os.path.dirname(CONFIG_PATH), exist_ok=True)
    with open(CONFIG_PATH, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)

    print(f"\n✅ Config saved to {CONFIG_PATH}")
    print("\nRun `python scripts/run_agent.py` to start the agent.")


if __name__ == "__main__":
    setup()
