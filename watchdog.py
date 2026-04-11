#!/usr/bin/env python3
"""
Watchdog — pings the webhook server every 60 seconds.
Sends a Telegram alert if the server goes down.
Run this in a separate terminal alongside webhook_listener.py
"""

import time
import json
import requests

CONFIG_PATH = "pusher_config.json"
HEALTH_URL = "http://localhost:5000/health"
CHECK_INTERVAL = 60  # seconds

def load_config():
    with open(CONFIG_PATH) as f:
        return json.load(f)

def send_telegram(token, chat_id, message):
    try:
        requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": message},
            timeout=10
        )
    except Exception:
        pass

def run():
    config = load_config()
    token = config.get("telegram_bot_token", "")
    chat_id = config.get("telegram_chat_id", "")

    print("👁️  Watchdog started — monitoring webhook server...")
    server_was_down = False

    while True:
        try:
            r = requests.get(HEALTH_URL, timeout=5)
            if r.status_code == 200:
                if server_was_down:
                    send_telegram(token, chat_id, "✅ Server is back online")
                    print("✅ Server recovered")
                    server_was_down = False
            else:
                raise Exception(f"Status {r.status_code}")
        except Exception:
            if not server_was_down:
                send_telegram(token, chat_id, "🔴 Pusher agent server is DOWN — webhook not reachable")
                print("🔴 Server is down — Telegram alert sent")
                server_was_down = True

        time.sleep(CHECK_INTERVAL)

if __name__ == "__main__":
    run()
