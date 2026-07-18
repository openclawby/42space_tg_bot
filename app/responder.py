"""Inbound command responder: self-service subscription.

/start -> subscribe this chat + welcome; /stop -> unsubscribe; /help -> info.
Private chats respond to bare commands; groups only to /cmd@<botname>.
"""
import asyncio
import logging

import httpx

from . import config, db
from .i18n import t

log = logging.getLogger("responder")

API = "https://api.telegram.org/bot{token}/{method}"

async def _reply(client, chat_id, text, thread_id=None):
    text += config.invite_footer()  # CDC invite at the tail of every reply
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
               "disable_web_page_preview": True}
    if thread_id is not None:       # answer inside the topic it came from
        payload["message_thread_id"] = thread_id
    try:
        await client.post(
            API.format(token=config.TG_BOT_TOKEN, method="sendMessage"),
            json=payload,
        )
    except Exception as exc:  # noqa: BLE001
        log.warning("reply to %s failed: %s", chat_id, exc)


def _command(message):
    chat = message.get("chat") or {}
    text = (message.get("text") or "").strip().lower()
    cmd = text.split()[0] if text else ""
    base = cmd.split("@")[0]
    if base not in ("/start", "/stop", "/help"):
        return None
    if chat.get("type") != "private" and "@" not in cmd:
        return None  # in groups require explicit /cmd@botname
    return base


async def responder_loop():
    if not config.TG_BOT_TOKEN:
        log.info("responder disabled: no TG token")
        return
    offset = int(db.get_meta("tg_update_offset", "0") or 0)
    log.info("responder loop started (offset %s)", offset)
    async with httpx.AsyncClient(timeout=40) as client:
        while True:
            try:
                resp = await client.get(
                    API.format(token=config.TG_BOT_TOKEN, method="getUpdates"),
                    params={"offset": offset + 1, "timeout": 25,
                            "allowed_updates": '["message"]'},
                )
                for update in (resp.json().get("result") or []):
                    offset = max(offset, int(update.get("update_id", 0)))
                    message = update.get("message") or {}
                    cmd = _command(message)
                    if not cmd:
                        continue
                    chat = message.get("chat") or {}
                    chat_id = chat.get("id")
                    thread_id = message.get("message_thread_id")
                    name = chat.get("title") or chat.get("username") or chat.get("first_name") or ""
                    settings_raw = db.get_settings()["_raw"]
                    if not config.chat_allowed(chat_id, thread_id, settings_raw):
                        # whitelist mode: stay completely silent elsewhere —
                        # even a rejection reply would be speaking off-channel
                        log.info("ignored %s from non-whitelisted chat %s topic %s (%s)",
                                 cmd, chat_id, thread_id, name)
                        continue
                    # forum topics subscribe as "chat:topic" so alerts return
                    # to the exact topic the /start came from
                    sub_key = f"{chat_id}:{thread_id}" if thread_id else str(chat_id)
                    if cmd == "/start":
                        db.subscribe(sub_key, name)
                        log.info("subscribed %s (%s)", sub_key, name)
                        await _reply(client, chat_id, t("welcome"), thread_id)
                    elif cmd == "/stop":
                        db.unsubscribe(sub_key)
                        log.info("unsubscribed %s (%s)", sub_key, name)
                        await _reply(client, chat_id, t("goodbye"), thread_id)
                    else:  # /help
                        subscribed = sub_key in set(db.active_subscribers())
                        await _reply(client, chat_id,
                                     t("welcome") if subscribed else t("help_unsub"), thread_id)
                db.set_meta("tg_update_offset", offset)
            except Exception as exc:  # noqa: BLE001
                log.warning("responder poll error: %s", exc)
                await asyncio.sleep(10)
