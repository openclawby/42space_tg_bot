"""Telegram sender: HTML messages, 4096-char chunking, batched alerts."""
import asyncio
import html
import logging

import httpx

from . import config, db

log = logging.getLogger("tg")

API = "https://api.telegram.org/bot{token}/{method}"
LIMIT = 4000  # headroom under Telegram's 4096


def esc(text):
    return html.escape(str(text), quote=False)


def _chat_ids():
    """Alert fan-out = env TG_CHAT_ID list (admin core) + self-service
    subscribers from the DB, deduped."""
    env_chats = [c.strip() for c in str(config.TG_CHAT_ID).split(",") if c.strip()]
    return list(dict.fromkeys(env_chats + db.active_subscribers()))


async def send(text, kind="info"):
    """Send one message to every subscribed chat (auto-chunked). Logs to DB."""
    db.log_alert(kind, text)
    text += config.invite_footer()  # CDC invite at the tail of every alert
    chats = _chat_ids()
    if not config.TG_BOT_TOKEN or not chats:
        log.warning("TG not configured; alert only logged")
        return False
    chunks = _chunk(text)
    ok = True
    async with httpx.AsyncClient(timeout=20) as client:
        for chat_id in chats:
            for chunk in chunks:
                try:
                    resp = await client.post(
                        API.format(token=config.TG_BOT_TOKEN, method="sendMessage"),
                        json={
                            "chat_id": chat_id,
                            "text": chunk,
                            "parse_mode": "HTML",
                            "disable_web_page_preview": True,
                        },
                    )
                    body = resp.json()
                    if not body.get("ok"):
                        # bot blocked / chat deleted -> drop the dead subscriber
                        if body.get("error_code") in (403, 400):
                            if db.unsubscribe(chat_id):
                                log.info("auto-unsubscribed dead chat %s (%s)",
                                         chat_id, body.get("description", ""))
                                break
                        log.error("TG send to %s failed: %s", chat_id, body)
                        ok = False
                except Exception as exc:  # noqa: BLE001
                    log.error("TG send to %s error: %s", chat_id, exc)
                    ok = False
            await asyncio.sleep(0.05)  # stay far under Telegram's 30 msg/s cap
    return ok


def _chunk(text):
    if len(text) <= LIMIT:
        return [text]
    chunks, current = [], []
    size = 0
    for block in text.split("\n\n"):
        blen = len(block) + 2
        if size + blen > LIMIT and current:
            chunks.append("\n\n".join(current))
            current, size = [], 0
        if blen > LIMIT:  # single oversized block: hard split
            for i in range(0, len(block), LIMIT):
                chunks.append(block[i:i + LIMIT])
            continue
        current.append(block)
        size += blen
    if current:
        chunks.append("\n\n".join(current))
    return chunks
