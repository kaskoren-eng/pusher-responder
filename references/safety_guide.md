# Safety Guide — Avoiding Facebook Blocks

## Why Facebook Blocks Accounts

Facebook uses behavioral analysis, not just content filters. It looks for:
- Too many actions in a short time
- Consistent timing patterns (e.g., exactly every 60 seconds)
- Actions from an unusual device/IP
- New accounts acting like power users
- Multiple DMs to strangers in a short window

## Safe Defaults

| Action | Safe Limit | Hard Limit |
|--------|-----------|------------|
| Comments per hour | 8 | 12 |
| DMs per hour | 3 | 5 |
| Min delay between actions | 45s | — |
| Max delay between actions | 180s | — |
| Max continuous hours | 6 | 8 |

## What the Agent Does to Stay Safe

1. **Random delays** — every action waits a random time (not fixed intervals)
2. **Human typing** — types character by character with random speed
3. **Session reuse** — uses existing Chrome cookies, not a fresh login every time
4. **Block detection** — checks for checkpoint/security pages after every navigation
5. **Rate tracking** — counts actions per rolling 60-minute window

## Red Flags — Agent Stops Immediately If:

- Facebook shows a checkpoint URL
- Page contains "We've temporarily blocked" or "unusual activity"
- Login page appears (session expired)
- CAPTCHA is detected

In all these cases, the agent:
1. Stops all actions
2. Sends a Telegram alert to the user
3. Saves state and exits cleanly

## How to Export Facebook Cookies

The agent needs a `cookies.json` file from the client's browser.
Use the Chrome extension **"Cookie Editor"** or **"EditThisCookie"**:

1. Install the extension
2. Go to facebook.com while logged in
3. Open the extension → Export → Copy JSON
4. Save as `facebook_cookies.json`
5. Provide the path in setup

Cookies expire over time. If the agent reports "not logged in", re-export the cookies.

## Recovery After a Soft Block

If Facebook temporarily limits the account:
1. Stop the agent for 24-48 hours
2. Log in manually and do a few natural actions
3. Reduce rate limits before restarting
4. Consider lowering `max_comments_per_hour` to 5
