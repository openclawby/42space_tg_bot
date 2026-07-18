"""OpenRouter chat-completion client shared by translation and analysis.

Key + model are read from DB settings on every call so the admin page can
swap them at runtime with no restart (env OPENROUTER_* only seeds first boot).
"""
import logging

import httpx

from . import db

log = logging.getLogger("llm")

CHAT_URL = "https://openrouter.ai/api/v1/chat/completions"


def creds():
    s = db.get_settings()["_raw"]
    return (s.get("openrouter_api_key", "").strip(),
            s.get("openrouter_model", "").strip())


def configured():
    key, model = creds()
    return bool(key and model)


async def chat(messages, temperature=0, timeout=60):
    """One chat completion; returns the content string, or None on any
    failure (callers all have keyless/degraded fallbacks)."""
    key, model = creds()
    if not (key and model):
        return None
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(
                CHAT_URL,
                headers={"Authorization": f"Bearer {key}"},
                json={"model": model, "messages": messages,
                      "temperature": temperature},
            )
            resp.raise_for_status()
            out = resp.json()["choices"][0]["message"]["content"]
            return (out or "").strip() or None
    except Exception as exc:  # noqa: BLE001
        log.warning("openrouter chat failed (model=%s): %s", model, exc)
        return None
