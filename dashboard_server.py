#!/usr/bin/env python3
"""
Pusher Agent Hub — central management dashboard for all client agents.
Runs on port 8080. Zero changes required to any existing agent code.
"""

from flask import Flask, jsonify, render_template, request, abort
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
import re
import sqlite3
import subprocess
import tempfile
import threading
from datetime import datetime, timedelta

import requests

app = Flask(__name__)

HUB_DIR = os.path.dirname(os.path.abspath(__file__))
CLIENTS_PATH = os.path.join(HUB_DIR, "clients.json")
ONBOARDING_DIR = os.path.join(HUB_DIR, "onboarding")

# In-memory process registry: { client_id: subprocess.Popen }
_processes: dict = {}
_lock = threading.Lock()

# ── Onboarding checklist definition (same for all clients) ────────────────────

ONBOARDING_CHECKLIST = [
    {"section": "1. Gather Client Information", "steps": [
        {"id": "gather_business_name", "label": "Business name"},
        {"id": "gather_description",   "label": "Business description (2–5 sentences)"},
        {"id": "gather_tone",          "label": "Response tone"},
        {"id": "gather_contact",       "label": "Contact number (WhatsApp)"},
        {"id": "gather_language",      "label": "Response language"},
        {"id": "gather_keywords",      "label": "Target keywords for Pusher"},
        {"id": "gather_links",         "label": "Links to include in comments"},
        {"id": "gather_intent",        "label": "What qualifies as a relevant post"},
    ]},
    {"section": "2. Accounts & Credentials", "steps": [
        {"id": "acct_facebook",  "label": "Dedicated Facebook account created & warmed up (2–3 weeks)"},
        {"id": "acct_openai",    "label": "OpenAI API key obtained"},
        {"id": "acct_telegram",  "label": "Telegram bot created (token + chat ID)"},
        {"id": "acct_pusher",    "label": "Pusher account configured with keywords"},
        {"id": "acct_make",      "label": "Make.com account ready"},
    ]},
    {"section": "3. Server / Hosting Setup", "steps": [
        {"id": "server_deploy",  "label": "Agent deployed on stable server"},
        {"id": "server_deps",    "label": "Dependencies installed (pip + playwright install chromium)"},
        {"id": "server_expose",  "label": "Port exposed via ngrok or domain"},
        {"id": "server_url",     "label": "Public webhook URL noted"},
    ]},
    {"section": "4. Configure pusher_config.json", "steps": [
        {"id": "config_filled",  "label": "All fields filled and verified"},
        {"id": "config_limits",  "label": "Rate limits set conservatively (≤8 comments/hr for new accounts)"},
    ]},
    {"section": "5. Write System Prompt", "steps": [
        {"id": "prompt_relevant",  "label": "Relevant post intents defined"},
        {"id": "prompt_skip",      "label": "NO_RESPONSE cases defined"},
        {"id": "prompt_structure", "label": "5-part comment structure written"},
        {"id": "prompt_tone",      "label": "Tone and length requirements set"},
        {"id": "prompt_links",     "label": "Client links added with usage rules"},
        {"id": "prompt_examples",  "label": "At least 1–2 example responses added"},
    ]},
    {"section": "6. Facebook Session Setup", "steps": [
        {"id": "session_run",    "label": "setup_session.py run on the server"},
        {"id": "session_login",  "label": "Logged in manually with dedicated account"},
        {"id": "session_verify", "label": "facebook_session.json created and verified"},
    ]},
    {"section": "7. Make.com Scenario Setup", "steps": [
        {"id": "make_scenario",  "label": "New Make.com scenario created for this client"},
        {"id": "make_trigger",   "label": "Trigger: Pusher → HTTP module"},
        {"id": "make_action",    "label": "Action: POST to /webhook with correct JSON fields"},
        {"id": "make_secret",    "label": "(Optional) X-Webhook-Secret header configured"},
        {"id": "make_active",    "label": "Scenario activated and test payload confirmed"},
    ]},
    {"section": "8. Pusher Configuration", "steps": [
        {"id": "pusher_active",  "label": "Pusher account active with correct keywords"},
        {"id": "pusher_webhook", "label": "Pusher pointed at Make.com webhook URL"},
        {"id": "pusher_groups",  "label": "Correct Facebook groups being scanned"},
    ]},
    {"section": "9. Test End-to-End", "steps": [
        {"id": "test_manual",     "label": "Manual test payload sent to /webhook — comment posted"},
        {"id": "test_telegram",   "label": "Telegram notification received"},
        {"id": "test_irrelevant", "label": "Irrelevant post tested — correctly skipped"},
        {"id": "test_dashboard",  "label": "/dashboard shows activity correctly"},
        {"id": "test_health",     "label": "/health returns running"},
    ]},
    {"section": "10. Safety Check Before Go-Live", "steps": [
        {"id": "safe_age",    "label": "Facebook account is 2–3+ weeks old"},
        {"id": "safe_groups", "label": "Account joined target groups manually"},
        {"id": "safe_limits", "label": "max_comments_per_hour ≤ 8"},
        {"id": "safe_delays", "label": "Delays set to minimum 45s (recommended 120–180s)"},
        {"id": "safe_brief",  "label": "Client briefed on checkpoint/soft-block recovery"},
    ]},
    {"section": "11. Handoff to Client", "steps": [
        {"id": "handoff_telegram",    "label": "Client has Telegram bot access"},
        {"id": "handoff_dashboard",   "label": "Dashboard URL shared"},
        {"id": "handoff_explained",   "label": "Agent behavior explained (auto-runs, skips irrelevant)"},
        {"id": "handoff_recovery",    "label": "Soft-block recovery steps documented"},
        {"id": "handoff_expectation", "label": "Expectations set (skip rate is normal)"},
    ]},
]

TOTAL_STEPS = sum(len(s["steps"]) for s in ONBOARDING_CHECKLIST)


# ── Helpers ───────────────────────────────────────────────────────────────────

def load_clients() -> list:
    with open(CLIENTS_PATH, "r", encoding="utf-8") as f:
        return json.load(f)


def _find_client(client_id: str) -> dict:
    for c in load_clients():
        if c["id"] == client_id:
            return c
    abort(404, description=f"Client '{client_id}' not found")


def save_clients(clients: list):
    dir_ = os.path.dirname(CLIENTS_PATH)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=dir_, delete=False, suffix=".tmp"
    ) as tmp:
        json.dump(clients, tmp, indent=2, ensure_ascii=False)
        tmp_path = tmp.name
    os.replace(tmp_path, CLIENTS_PATH)


CONFIG_FIELDS = [
    "telegram_bot_token", "telegram_chat_id",
    "openai_api_key", "openai_model",
    "facebook_email", "facebook_password", "facebook_profile_name", "facebook_cookies_path",
    "business_name", "business_description", "response_tone", "contact_number", "language",
    "website_url", "whatsapp_url",
    "max_comments_per_hour", "max_dms_per_hour", "min_delay_seconds", "max_delay_seconds",
    "max_comments_per_day", "max_session_hours", "max_consecutive_failures",
    "proxy_host", "proxy_port", "proxy_username", "proxy_password",
    "chrome_debug_port", "chrome_display", "chrome_profile_dir",
    "sheets_credentials_path", "sheets_id", "sheets_tab", "sheets_poll_interval_seconds",
]

CLIENT_FIELDS = ("name", "port", "color", "dir", "python", "entry")


def ping_agent(client: dict) -> bool:
    try:
        r = requests.get(f"http://localhost:{client['port']}/health", timeout=2)
        return r.status_code == 200
    except Exception:
        return False


def _empty_stats() -> dict:
    return {"total": 0, "commented": 0, "skipped": 0, "error": 0}


def fetch_agent_stats(client: dict) -> dict:
    try:
        r = requests.get(f"http://localhost:{client['port']}/stats", timeout=2)
        if r.status_code == 200:
            today = r.json().get("today", {})
            return {
                "total":     today.get("total", 0),
                "commented": today.get("commented", 0),
                "skipped":   today.get("skipped", 0),
                "error":     today.get("error", 0),
            }
    except Exception:
        pass

    db_path = os.path.join(client["dir"], "activity.db")
    if not os.path.exists(db_path):
        return _empty_stats()
    try:
        conn = sqlite3.connect(db_path)
        conn.row_factory = sqlite3.Row
        since = (datetime.utcnow() - timedelta(days=1)).strftime("%Y-%m-%d %H:%M:%S")
        rows = conn.execute(
            "SELECT status, COUNT(*) as n FROM activity WHERE received_at >= ? GROUP BY status",
            (since,)
        ).fetchall()
        conn.close()
        counts = {r["status"]: r["n"] for r in rows}
        return {
            "total":     sum(counts.values()),
            "commented": counts.get("commented", 0),
            "skipped":   counts.get("skipped", 0),
            "error":     counts.get("error", 0),
        }
    except Exception:
        return _empty_stats()


def is_process_alive(client_id: str) -> bool:
    with _lock:
        proc = _processes.get(client_id)
    if proc is None:
        return False
    return proc.poll() is None


def _build_client_status(c: dict) -> dict:
    online = ping_agent(c)
    today_stats = fetch_agent_stats(c)
    ob = _load_onboarding_state(c["id"])
    done_count = sum(1 for s in ONBOARDING_CHECKLIST for step in s["steps"] if ob.get(step["id"]))
    return {
        "id":         c["id"],
        "name":       c["name"],
        "color":      c["color"],
        "port":       c["port"],
        "online":     online,
        "running":    is_process_alive(c["id"]),
        "stats":      today_stats,
        "onboarding": {"done": done_count, "total": TOTAL_STEPS},
    }


# ── Onboarding state I/O ──────────────────────────────────────────────────────

def _onboarding_path(client_id: str) -> str:
    return os.path.join(ONBOARDING_DIR, f"{client_id}.json")


def _load_onboarding_state(client_id: str) -> dict:
    path = _onboarding_path(client_id)
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_onboarding_state(client_id: str, state: dict):
    os.makedirs(ONBOARDING_DIR, exist_ok=True)
    path = _onboarding_path(client_id)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    return render_template("hub.html")


@app.route("/api/clients")
def api_clients():
    clients = load_clients()
    with ThreadPoolExecutor(max_workers=10) as ex:
        results = list(ex.map(_build_client_status, clients))
    return jsonify(results)


@app.route("/api/clients/<client_id>/start", methods=["POST"])
def start_client(client_id):
    client = _find_client(client_id)

    if is_process_alive(client_id):
        return jsonify({"status": "already_running"})

    entry = client.get("entry", "webhook_listener.py")
    script = os.path.join(client["dir"], entry)
    python_exe = client.get("python", "python")

    proc = subprocess.Popen(
        [python_exe, script],
        cwd=client["dir"],
        creationflags=subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    with _lock:
        _processes[client_id] = proc

    return jsonify({"status": "started", "pid": proc.pid})


@app.route("/api/clients/<client_id>/stop", methods=["POST"])
def stop_client(client_id):
    with _lock:
        proc = _processes.get(client_id)

    if proc is None or proc.poll() is not None:
        return jsonify({"status": "not_running"})

    try:
        proc.terminate()
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()

    with _lock:
        _processes.pop(client_id, None)

    return jsonify({"status": "stopped"})


@app.route("/api/clients/<client_id>/logs")
def client_logs(client_id):
    client = _find_client(client_id)
    db_path = os.path.join(client["dir"], "activity.db")
    limit = min(int(request.args.get("limit", 50)), 200)

    if not os.path.exists(db_path):
        return jsonify([])

    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    rows = conn.execute(
        """SELECT received_at, author_name, group_name, status,
                  post_url, post_content, comment_text, error_text
           FROM activity ORDER BY id DESC LIMIT ?""",
        (limit,)
    ).fetchall()
    conn.close()
    return jsonify([dict(r) for r in rows])


@app.route("/api/clients/<client_id>/onboarding", methods=["GET"])
def get_onboarding(client_id):
    _find_client(client_id)
    state = _load_onboarding_state(client_id)

    sections = []
    done_count = 0
    for section in ONBOARDING_CHECKLIST:
        steps = []
        for step in section["steps"]:
            done = bool(state.get(step["id"]))
            if done:
                done_count += 1
            steps.append({"id": step["id"], "label": step["label"], "done": done})
        section_done = all(s["done"] for s in steps)
        sections.append({
            "section": section["section"],
            "done": section_done,
            "steps": steps,
        })

    return jsonify({"sections": sections, "done_count": done_count, "total": TOTAL_STEPS})


@app.route("/api/clients/<client_id>/onboarding/<step_id>", methods=["POST"])
def toggle_onboarding_step(client_id, step_id):
    _find_client(client_id)

    # Validate step_id exists
    valid_ids = {step["id"] for s in ONBOARDING_CHECKLIST for step in s["steps"]}
    if step_id not in valid_ids:
        abort(404, description=f"Step '{step_id}' not found")

    body = request.get_json(silent=True) or {}
    done = bool(body.get("done", True))

    state = _load_onboarding_state(client_id)
    state[step_id] = done
    _save_onboarding_state(client_id, state)

    return jsonify({"status": "ok", "step_id": step_id, "done": done})


@app.route("/api/clients/<client_id>/onboarding/section", methods=["POST"])
def toggle_section(client_id):
    _find_client(client_id)
    body = request.get_json(silent=True) or {}
    section_name = body.get("section")
    done = bool(body.get("done", True))

    target = next((s for s in ONBOARDING_CHECKLIST if s["section"] == section_name), None)
    if not target:
        abort(404, description="Section not found")

    state = _load_onboarding_state(client_id)
    for step in target["steps"]:
        state[step["id"]] = done
    _save_onboarding_state(client_id, state)

    return jsonify({"status": "ok", "section": section_name, "done": done})


@app.route("/clients/<client_id>/settings")
def client_settings_page(client_id):
    client = _find_client(client_id)
    config = {}
    config_path = os.path.join(client["dir"], "pusher_config.json")
    if os.path.exists(config_path):
        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)
    system_prompt = ""
    prompt_path = os.path.join(client["dir"], "prompts", "system_prompt.txt")
    if os.path.exists(prompt_path):
        with open(prompt_path, "r", encoding="utf-8") as f:
            system_prompt = f.read()
    return render_template("settings.html", client=client, config=config, system_prompt=system_prompt)


@app.route("/clients/new")
def new_client_page():
    return render_template("wizard.html")


@app.route("/api/clients", methods=["POST"])
def create_client():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    if not name:
        return jsonify({"error": "name is required"}), 400
    if not data.get("port"):
        return jsonify({"error": "port is required"}), 400
    if not data.get("dir"):
        return jsonify({"error": "dir is required"}), 400
    if not data.get("python"):
        return jsonify({"error": "python is required"}), 400

    clients = load_clients()
    existing_ids = {c["id"] for c in clients}
    base_id = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "client"
    client_id, i = base_id, 2
    while client_id in existing_ids:
        client_id = f"{base_id}_{i}"; i += 1

    client_dir = data["dir"]
    os.makedirs(client_dir, exist_ok=True)

    config = {k: v for k, v in data.items() if k in CONFIG_FIELDS}
    config_path = os.path.join(client_dir, "pusher_config.json")
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=client_dir, delete=False, suffix=".tmp"
    ) as tmp:
        json.dump(config, tmp, indent=2, ensure_ascii=False)
        tmp_path = tmp.name
    os.replace(tmp_path, config_path)

    prompt_dir = os.path.join(client_dir, "prompts")
    os.makedirs(prompt_dir, exist_ok=True)
    prompt_path = os.path.join(prompt_dir, "system_prompt.txt")
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=prompt_dir, delete=False, suffix=".tmp"
    ) as tmp:
        tmp.write(data.get("system_prompt") or "")
        tmp_path = tmp.name
    os.replace(tmp_path, prompt_path)

    new_client = {
        "id": client_id, "name": name, "port": int(data["port"]),
        "color": data.get("color") or "#1877f2", "dir": client_dir,
        "python": data["python"], "entry": data.get("entry") or "webhook_listener.py",
    }
    clients.append(new_client)
    save_clients(clients)
    return jsonify({"ok": True, "id": client_id})


@app.route("/api/clients/<client_id>/settings", methods=["POST"])
def save_client_settings(client_id):
    data = request.get_json(silent=True) or {}
    clients = load_clients()
    client = next((c for c in clients if c["id"] == client_id), None)
    if client is None:
        return jsonify({"error": "Client not found"}), 404

    for field in CLIENT_FIELDS:
        if field in data:
            client[field] = data[field]

    client_dir = client["dir"]
    config_path = os.path.join(client_dir, "pusher_config.json")
    config = {}
    if os.path.exists(config_path):
        with open(config_path, "r", encoding="utf-8") as f:
            config = json.load(f)
    for field in CONFIG_FIELDS:
        if field in data:
            config[field] = data[field]
    os.makedirs(client_dir, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        "w", encoding="utf-8", dir=client_dir, delete=False, suffix=".tmp"
    ) as tmp:
        json.dump(config, tmp, indent=2, ensure_ascii=False)
        tmp_path = tmp.name
    os.replace(tmp_path, config_path)

    if "system_prompt" in data:
        prompt_dir = os.path.join(client_dir, "prompts")
        os.makedirs(prompt_dir, exist_ok=True)
        prompt_path = os.path.join(prompt_dir, "system_prompt.txt")
        with tempfile.NamedTemporaryFile(
            "w", encoding="utf-8", dir=prompt_dir, delete=False, suffix=".tmp"
        ) as tmp:
            tmp.write(data["system_prompt"])
            tmp_path = tmp.name
        os.replace(tmp_path, prompt_path)

    save_clients(clients)
    return jsonify({"ok": True})


# ── Startup ───────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    os.makedirs(ONBOARDING_DIR, exist_ok=True)
    print("\n[Hub] Pusher Agent Hub starting on port 8080")
    print("[Hub] Dashboard: http://localhost:8080/")
    app.run(host="0.0.0.0", port=8080, debug=False)
