#!/usr/bin/env python3
"""
sheets_poller.py — Google Sheets poller for Pusher Responder.
Replaces Make.com. Reads new posts from the configured Google Sheet
and feeds them into the agent pipeline every N minutes.

Sheet expected columns (in any order, detected by header row):
  url, description, group_name, author_name, posted_at
  + one column named "agent_status" (created automatically if missing)
"""

import time
import threading
import os
import json
from datetime import datetime

from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError


SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]
POLL_INTERVAL_SECONDS = 300   # 5 minutes — change in config to override
STATUS_COL_HEADER = "agent_status"


def _build_service(credentials_path: str):
    creds = Credentials.from_service_account_file(credentials_path, scopes=SCOPES)
    return build("sheets", "v4", credentials=creds)


def _get_or_create_status_col(service, sheet_id: str, headers: list, sheet_name: str) -> int:
    """
    Returns the 0-based index of the agent_status column.
    Appends the header to the sheet if it doesn't exist yet.
    """
    if STATUS_COL_HEADER in headers:
        return headers.index(STATUS_COL_HEADER)

    # Append the header to the first row
    col_index = len(headers)
    col_letter = _col_letter(col_index)
    service.spreadsheets().values().update(
        spreadsheetId=sheet_id,
        range=f"{sheet_name}!{col_letter}1",
        valueInputOption="RAW",
        body={"values": [[STATUS_COL_HEADER]]}
    ).execute()
    print(f"[Sheets] Created '{STATUS_COL_HEADER}' column at column {col_letter}")
    return col_index


def _col_letter(index: int) -> str:
    """Convert 0-based column index to spreadsheet letter (0→A, 25→Z, 26→AA)."""
    result = ""
    index += 1
    while index > 0:
        index, rem = divmod(index - 1, 26)
        result = chr(65 + rem) + result
    return result


def _write_status(service, sheet_id: str, sheet_name: str, row_number: int, col_index: int, status: str):
    """Write agent_status to the correct cell (row_number is 1-based, data rows start at 2)."""
    col_letter = _col_letter(col_index)
    cell = f"{sheet_name}!{col_letter}{row_number}"
    try:
        service.spreadsheets().values().update(
            spreadsheetId=sheet_id,
            range=cell,
            valueInputOption="RAW",
            body={"values": [[status]]}
        ).execute()
    except Exception as e:
        print(f"[Sheets] Failed to write status to {cell}: {e}")


def poll_once(service, sheet_id: str, sheet_name: str, handle_post_fn) -> int:
    """
    Read the sheet, find unprocessed rows, call handle_post_fn for each.
    Returns the number of rows processed.
    """
    try:
        result = service.spreadsheets().values().get(
            spreadsheetId=sheet_id,
            range=f"{sheet_name}!A1:ZZ"
        ).execute()
    except HttpError as e:
        print(f"[Sheets] API error reading sheet: {e}")
        return 0

    rows = result.get("values", [])
    if not rows:
        print("[Sheets] Sheet is empty")
        return 0

    headers = [h.strip().lower() for h in rows[0]]
    status_col = _get_or_create_status_col(service, sheet_id, headers, sheet_name)

    # Column index helpers
    def col(name):
        return headers.index(name) if name in headers else None

    url_col         = col("url")
    desc_col        = col("description")
    group_col       = col("group_name")
    author_col      = col("author_name")
    posted_at_col   = col("posted_at")

    if url_col is None or desc_col is None:
        print("[Sheets] Required columns 'url' and 'description' not found in sheet headers")
        return 0

    processed = 0
    for i, row in enumerate(rows[1:], start=2):   # row 2 is first data row (1-based)
        # Pad row to cover all columns
        while len(row) <= max(filter(None, [url_col, desc_col, group_col, author_col, status_col])):
            row.append("")

        status = row[status_col].strip() if len(row) > status_col else ""
        if status:
            continue   # already processed

        post_link    = row[url_col].strip()         if url_col is not None else ""
        post_content = row[desc_col].strip()        if desc_col is not None else ""
        group_name   = row[group_col].strip()       if group_col is not None and len(row) > group_col else ""
        author_name  = row[author_col].strip()      if author_col is not None and len(row) > author_col else ""
        posted_at    = row[posted_at_col].strip()   if posted_at_col is not None and len(row) > posted_at_col else ""

        if not post_link or not post_content:
            _write_status(service, sheet_id, sheet_name, i, status_col, "invalid_row")
            continue

        print(f"[Sheets] Processing row {i}: {author_name} — {post_content[:60]}...")

        data = {
            "post_link":    post_link,
            "post_content": post_content,
            "author_name":  author_name,
            "group_name":   group_name,
            "posted_at":    posted_at,
        }

        outcome = handle_post_fn(data)   # returns status string
        _write_status(service, sheet_id, sheet_name, i, status_col, outcome)
        processed += 1

    return processed


def start_poller(config: dict, handle_post_fn):
    """
    Start the background polling thread.
    handle_post_fn(data: dict) -> str  (returns outcome status)
    """
    credentials_path = config.get("sheets_credentials_path", "")
    sheet_id         = config.get("sheets_id", "")
    sheet_name       = config.get("sheets_tab", "Sheet1")
    interval         = config.get("sheets_poll_interval_seconds", POLL_INTERVAL_SECONDS)

    if not credentials_path or not sheet_id:
        print("[Sheets] sheets_credentials_path or sheets_id not configured — poller disabled")
        return

    if not os.path.exists(credentials_path):
        print(f"[Sheets] Credentials file not found: {credentials_path} — poller disabled")
        return

    def loop():
        print(f"[Sheets] Poller started — checking every {interval}s")
        service = _build_service(credentials_path)
        while True:
            try:
                print(f"[Sheets] Polling at {datetime.now().strftime('%H:%M:%S')}...")
                n = poll_once(service, sheet_id, sheet_name, handle_post_fn)
                if n:
                    print(f"[Sheets] Processed {n} new row(s)")
                else:
                    print("[Sheets] No new rows")
            except Exception as e:
                print(f"[Sheets] Poller error: {e}")
            time.sleep(interval)

    t = threading.Thread(target=loop, daemon=True)
    t.start()
