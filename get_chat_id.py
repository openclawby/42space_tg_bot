#!/usr/bin/env python3
"""Discover your Telegram chat_id.

1. Create a bot with @BotFather, copy the token.
2. Send any message to the bot (or add it to a group and send a message).
3. Run:  TG_BOT_TOKEN=123:abc python3 get_chat_id.py
"""
import json
import os
import sys
import urllib.request

token = os.environ.get("TG_BOT_TOKEN") or (sys.argv[1] if len(sys.argv) > 1 else "")
if not token:
    sys.exit("usage: TG_BOT_TOKEN=xxx python3 get_chat_id.py")

with urllib.request.urlopen(
        f"https://api.telegram.org/bot{token}/getUpdates", timeout=15) as resp:
    data = json.load(resp)

seen = {}
for u in data.get("result", []):
    msg = u.get("message") or u.get("channel_post") or {}
    chat = msg.get("chat") or {}
    if chat.get("id"):
        seen[chat["id"]] = f"{chat.get('type')} · {chat.get('title') or chat.get('username') or chat.get('first_name')}"

if not seen:
    print("No updates found - send a message to the bot first, then rerun.")
else:
    print("chat_id candidates:")
    for cid, desc in seen.items():
        print(f"  TG_CHAT_ID={cid}    ({desc})")
