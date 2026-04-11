#!/usr/bin/env python3
"""
Generates Facebook comments and DMs using a configured OpenAI Assistant.
"""

import time
from openai import OpenAI

ASSISTANT_ID = "asst_YOUR_ASSISTANT_ID_HERE"


def generate_response(post_content: str, api_key: str) -> dict:
    """
    Send post content to the configured OpenAI Assistant and return comment + DM.

    Returns:
        {"comment": "...", "dm": "..."}
    """
    client = OpenAI(api_key=api_key)

    thread = client.beta.threads.create()

    client.beta.threads.messages.create(
        thread_id=thread.id,
        role="user",
        content=post_content
    )

    run = client.beta.threads.runs.create(
        thread_id=thread.id,
        assistant_id=ASSISTANT_ID
    )

    # Poll until complete
    while run.status in ("queued", "in_progress"):
        time.sleep(1)
        run = client.beta.threads.runs.retrieve(thread_id=thread.id, run_id=run.id)

    if run.status != "completed":
        raise RuntimeError(f"Assistant run failed with status: {run.status}")

    messages = client.beta.threads.messages.list(thread_id=thread.id, order="desc")
    raw = messages.data[0].content[0].text.value.strip()

    return _parse_response(raw)


def _parse_response(raw: str) -> dict:
    """Parse the COMMENT / DM format from assistant output."""
    if "COMMENT:" in raw and "DM:" in raw:
        parts = raw.split("DM:")
        comment = parts[0].replace("COMMENT:", "").strip()
        dm = parts[1].strip()
    else:
        comment = raw
        dm = raw

    return {"comment": comment, "dm": dm}
