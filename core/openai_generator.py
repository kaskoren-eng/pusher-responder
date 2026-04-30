#!/usr/bin/env python3
"""
Generates Facebook comments and DMs using OpenAI chat completions.
System prompt is loaded from prompts/system_prompt.txt.
"""

import os
from openai import OpenAI

PROMPTS_DIR = os.path.join(os.path.dirname(__file__), "..", "prompts")


def _load_prompt(filename: str) -> str:
    path = os.path.join(PROMPTS_DIR, filename)
    with open(path, "r", encoding="utf-8") as f:
        return f.read().strip()


def generate_response(post_content: str, api_key: str, author_name: str = "") -> dict:
    """
    Send post content to OpenAI and return comment + DM.

    Returns:
        {"comment": "...", "dm": "..."}
    """
    client = OpenAI(api_key=api_key)

    system_prompt = _load_prompt("system_prompt.txt")

    user_message = post_content
    if author_name:
        user_message = f"Author name: {author_name}\n\nPost:\n{post_content}"

    response = client.chat.completions.create(
        model="gpt-4o",
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message}
        ],
        temperature=0.85,
        max_tokens=500
    )

    raw = response.choices[0].message.content.strip()
    return _parse_response(raw)


def _parse_response(raw: str) -> dict:
    """Parse the COMMENT / DM format from the response."""
    if "COMMENT:" in raw and "DM:" in raw:
        parts = raw.split("DM:")
        comment = parts[0].replace("COMMENT:", "").strip()
        dm = parts[1].strip()
    else:
        comment = raw
        dm = raw

    return {"comment": comment, "dm": dm}
