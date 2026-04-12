#!/usr/bin/env python3
"""
activity_log.py — SQLite activity logger for Pusher Responder.
"""

import sqlite3
import os
from datetime import datetime, timedelta

DB_PATH = os.path.join(os.path.dirname(__file__), "..", "activity.db")


def _conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with _conn() as c:
        c.execute("""
            CREATE TABLE IF NOT EXISTS activity (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                received_at  TEXT DEFAULT (datetime('now')),
                post_url     TEXT,
                post_content TEXT,
                author_name  TEXT,
                group_name   TEXT,
                status       TEXT,
                comment_text TEXT,
                error_text   TEXT
            )
        """)
        c.commit()


def log(post_url, post_content, author_name, group_name, status, comment_text="", error_text=""):
    with _conn() as c:
        c.execute(
            """INSERT INTO activity
               (post_url, post_content, author_name, group_name, status, comment_text, error_text)
               VALUES (?,?,?,?,?,?,?)""",
            (post_url, post_content, author_name, group_name, status, comment_text, error_text)
        )
        c.commit()


def already_commented(post_url: str) -> bool:
    """Return True if we have already successfully commented on this post."""
    with _conn() as c:
        row = c.execute(
            "SELECT 1 FROM activity WHERE post_url = ? AND status = 'commented' LIMIT 1",
            (post_url,)
        ).fetchone()
    return row is not None


def stats(days: int) -> dict:
    since = (datetime.utcnow() - timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    with _conn() as c:
        rows = c.execute(
            "SELECT status, COUNT(*) as n FROM activity WHERE received_at >= ? GROUP BY status",
            (since,)
        ).fetchall()
    counts = {r["status"]: r["n"] for r in rows}
    return {
        "total":     sum(counts.values()),
        "commented": counts.get("commented", 0),
        "skipped":   counts.get("skipped",   0),
        "declined":  counts.get("declined",  0),
        "error":     counts.get("error",     0),
    }


def recent(limit=100) -> list:
    with _conn() as c:
        rows = c.execute(
            """SELECT received_at, author_name, group_name, status,
                      post_url, post_content, comment_text, error_text
               FROM activity ORDER BY id DESC LIMIT ?""",
            (limit,)
        ).fetchall()
    return [dict(r) for r in rows]


def daily_summary_text() -> str:
    today = stats(1)
    week  = stats(7)
    month = stats(30)

    def block(label, s):
        return (
            f"{label}\n"
            f"  Received:  {s['total']}\n"
            f"  Commented: {s['commented']}\n"
            f"  Skipped:   {s['skipped']}\n"
            f"  Declined:  {s['declined']}\n"
            f"  Errors:    {s['error']}"
        )

    return (
        "📊 Pusher Agent Summary\n\n"
        + block("📅 Today",      today) + "\n\n"
        + block("📆 This week",  week)  + "\n\n"
        + block("🗓️ This month", month)
    )
