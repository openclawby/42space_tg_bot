"""Telegram sender: HTML messages, 4096-char chunking, batched alerts."""
import asyncio
import html
import logging

import httpx

from . import config, db

log = logging.getLogger("tg")

API = "https://api.telegram.org/bot{token}/{method}"
LIMIT = 4000  # headroom under Telegram's 4096

# closes every outgoing message so stacked alerts don't blur together;
# styled apart from scanner's inner DIVIDER (plain ━ run) on purpose
END_DIVIDER = "━━━━━━━ ✦ ━━━━━━━"


def esc(text):
    return html.escape(str(text), quote=False)


def _chat_ids(settings_raw=None):
    """Alert fan-out = core chats (admin setting, env fallback) + self-service
    subscribers from the DB, deduped — then gated by the chat whitelist:
    stale subscribers outside it are skipped, no DB cleanup needed."""
    core = config.tg_chat_entries(settings_raw)
    merged = list(dict.fromkeys(core + db.active_subscribers()))
    return [c for c in merged
            if config.chat_allowed(*config.parse_chat(c), settings_raw=settings_raw)]


async def send(text, kind="info"):
    """Send one message to every subscribed chat (auto-chunked), then mirror
    it to the Discord webhook if configured. Logs to DB."""
    from . import discord
    db.log_alert(kind, text)
    text += config.invite_footer()  # CDC invite at the tail of every alert
    text += f"\n\n{END_DIVIDER}"
    settings_raw = db.get_settings()["_raw"]
    await discord.send(text)        # independent channel; never blocks TG
    chats = _chat_ids(settings_raw)
    if not config.TG_BOT_TOKEN or not chats:
        log.warning("TG not configured; alert only logged")
        return False
    chunks = _chunk(text)
    ok = True
    async with httpx.AsyncClient(timeout=20) as client:
        for entry in chats:
            chat_id, thread_id = config.parse_chat(entry)
            payload_base = {"chat_id": chat_id, "parse_mode": "HTML",
                            "disable_web_page_preview": True}
            if thread_id is not None:      # forum supergroup: target the topic
                payload_base["message_thread_id"] = thread_id
            for chunk in chunks:
                try:
                    resp = await client.post(
                        API.format(token=config.TG_BOT_TOKEN, method="sendMessage"),
                        json={**payload_base, "text": chunk},
                    )
                    body = resp.json()
                    if not body.get("ok"):
                        # bot blocked / chat deleted -> drop the dead subscriber
                        if body.get("error_code") in (403, 400):
                            if db.unsubscribe(entry):
                                log.info("auto-unsubscribed dead chat %s (%s)",
                                         entry, body.get("description", ""))
                                break
                        log.error("TG send to %s failed: %s", entry, body)
                        ok = False
                except Exception as exc:  # noqa: BLE001
                    log.error("TG send to %s error: %s", entry, exc)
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
