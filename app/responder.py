"""Inbound command responder: self-service subscription.

/start -> subscribe this chat + welcome; /stop -> unsubscribe; /help -> info.
Private chats respond to bare commands; groups only to /cmd@<botname>.
"""
import asyncio
import logging

import httpx

from . import config, db

log = logging.getLogger("responder")

API = "https://api.telegram.org/bot{token}/{method}"

WELCOME = (
    "👋 欢迎使用 <b>42.space 预测市场告警机器人</b>！\n\n"
    "✅ <b>本对话已订阅推送</b>，你将自动收到：\n"
    "⏳ <b>尾盘预警</b> — 距最后下注 ≤16 分钟的盘口（赔率 / 中文判定标准 / 实测胜率分析）\n"
    "🆕 <b>新盘上线</b> — 新预测开盘即知\n"
    "🐋 <b>大额交易</b> — 单笔 ≥$500 的鲸鱼动向\n\n"
    "发送 /stop 可随时退订。\n\n"
    "📡 数据源：Clawby 聚合 API\n"
    "🌐 https://www.openclawby.com/"
)

GOODBYE = "👋 已退订推送。随时发送 /start 重新订阅。"
HELP_UNSUBSCRIBED = "ℹ️ 当前未订阅。发送 /start 订阅 42.space 预测市场告警。"


async def _reply(client, chat_id, text):
    text += config.invite_footer()  # CDC invite at the tail of every reply
    try:
        await client.post(
            API.format(token=config.TG_BOT_TOKEN, method="sendMessage"),
            json={"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                  "disable_web_page_preview": True},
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
                    name = chat.get("title") or chat.get("username") or chat.get("first_name") or ""
                    if cmd == "/start":
                        db.subscribe(chat_id, name)
                        log.info("subscribed %s (%s)", chat_id, name)
                        await _reply(client, chat_id, WELCOME)
                    elif cmd == "/stop":
                        db.unsubscribe(chat_id)
                        log.info("unsubscribed %s (%s)", chat_id, name)
                        await _reply(client, chat_id, GOODBYE)
                    else:  # /help
                        subscribed = str(chat_id) in set(db.active_subscribers())
                        await _reply(client, chat_id, WELCOME if subscribed else HELP_UNSUBSCRIBED)
                db.set_meta("tg_update_offset", offset)
            except Exception as exc:  # noqa: BLE001
                log.warning("responder poll error: %s", exc)
                await asyncio.sleep(10)
