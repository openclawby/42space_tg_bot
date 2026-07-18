"""Discord webhook mirror: every alert tg.send() pushes also lands in Discord.

Webhook URL + enable switch live in the admin settings (hot-editable).
Telegram-HTML is converted to Discord markdown; messages are chunked under
Discord's 2000-char content cap.
"""
import html as _html
import logging
import re

import httpx

from . import db

log = logging.getLogger("discord")

LIMIT = 1900        # headroom under Discord's 2000-char cap

_TAG_MAP = [
    (re.compile(r"</?b>|</?strong>"), "**"),
    (re.compile(r"</?i>|</?em>"), "*"),
    (re.compile(r"</?u>"), "__"),
    (re.compile(r"</?code>"), "`"),
]
_A_TAG = re.compile(r'<a\s+href="([^"]+)"[^>]*>(.*?)</a>', re.S)
_BLOCKQUOTE = re.compile(r"<blockquote[^>]*>(.*?)</blockquote>", re.S)
_OTHER_TAGS = re.compile(r"<[^>]+>")


def html_to_discord(text):
    """Telegram-HTML -> Discord markdown (best effort, lossless on content)."""
    text = _A_TAG.sub(lambda m: f"{m.group(2).strip()} ({m.group(1)})", text)
    text = _BLOCKQUOTE.sub(
        lambda m: "\n".join(f"> {ln}" for ln in m.group(1).strip().splitlines()),
        text)
    for pattern, repl in _TAG_MAP:
        text = pattern.sub(repl, text)
    text = _OTHER_TAGS.sub("", text)
    return _html.unescape(text)


def _chunk(text):
    if len(text) <= LIMIT:
        return [text]
    chunks, current, size = [], [], 0
    for block in text.split("\n\n"):
        blen = len(block) + 2
        if size + blen > LIMIT and current:
            chunks.append("\n\n".join(current))
            current, size = [], 0
        if blen > LIMIT:
            for i in range(0, len(block), LIMIT):
                chunks.append(block[i:i + LIMIT])
            continue
        current.append(block)
        size += blen
    if current:
        chunks.append("\n\n".join(current))
    return chunks


async def send(text_html):
    """Mirror one alert to the Discord webhook; never raises."""
    raw = db.get_settings()["_raw"]
    if raw.get("discord_enabled", "1") != "1":
        return False
    url = (raw.get("discord_webhook") or "").strip()
    if not url.startswith("https://discord.com/api/webhooks/"):
        return False
    content = html_to_discord(text_html)
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            for chunk in _chunk(content):
                resp = await client.post(url, json={"content": chunk})
                if resp.status_code == 429:          # rate limited: wait & retry once
                    delay = float((resp.json() or {}).get("retry_after", 2))
                    import asyncio
                    await asyncio.sleep(min(delay, 10))
                    resp = await client.post(url, json={"content": chunk})
                if resp.status_code >= 400:
                    log.error("discord send failed: %s %s",
                              resp.status_code, resp.text[:150])
                    return False
        return True
    except Exception as exc:  # noqa: BLE001
        log.warning("discord send error: %s", exc)
        return False
