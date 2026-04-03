#!/usr/bin/env python3
"""
Generates personalized Facebook comments and DMs using OpenAI.
"""

from openai import OpenAI


def generate_response(
    post_content: str,
    business_prompts: str,
    business_name: str,
    business_description: str,
    contact_link: str,
    tone: str,
    language: str,
    api_key: str,
    model: str = "gpt-5-mini"
) -> dict:
    """
    Generate a public comment and a private DM for a Facebook post.
    
    Returns:
        {
            "comment": "...",  # public post comment
            "dm": "..."        # private direct message
        }
    """
    client = OpenAI(api_key=api_key)

    system_prompt = f"""
You are responding on behalf of a business owner on Facebook.

Business context:
{business_prompts if business_prompts else f"Business: {business_name}. {business_description}"}

Your job:
1. Write a SHORT public comment (2-4 sentences) that:
   - References something specific from the post (shows you read it)
   - Positions the business as a relevant solution
   - Sounds human and {tone}, NOT like a bot or ad
   - Does NOT include the contact link (save that for DM)
   - Language: {language}

2. Write a warm private DM (3-5 sentences) that:
   - Opens personally, mentions what they're looking for
   - Briefly explains how the business can help
   - Ends with the contact link: {contact_link}
   - Sounds like a real person reaching out, not a sales pitch
   - Language: {language}

Return your response in this exact format:
COMMENT:
<public comment here>

DM:
<private message here>
"""

    user_prompt = f"""
Post content:
{post_content}

Generate the comment and DM now.
"""

    response = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt}
        ],
      # slight variation to avoid repetitive patterns
        max_completion_tokens=500
    )

    raw = response.choices[0].message.content.strip()
    return _parse_response(raw)


def _parse_response(raw: str) -> dict:
    """Parse the COMMENT / DM format from OpenAI output."""
    comment = ""
    dm = ""

    if "COMMENT:" in raw and "DM:" in raw:
        parts = raw.split("DM:")
        comment_part = parts[0].replace("COMMENT:", "").strip()
        dm_part = parts[1].strip()
        comment = comment_part
        dm = dm_part
    else:
        # Fallback: use entire response as comment
        comment = raw
        dm = raw

    return {"comment": comment, "dm": dm}
