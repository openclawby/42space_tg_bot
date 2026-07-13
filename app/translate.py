"""Criteria translation: anything -> Simplified Chinese.

Chain: already-Chinese -> zhconv (local, free) | English -> sub2api LLM (if
configured) -> Google free endpoint -> give up (original text). Results are
cached per market in SQLite by the caller.
"""
import json
import logging
import os
import re

import httpx

try:
    from zhconv import convert as _zhconv
except ImportError:  # dependency missing: degrade to no-op
    def _zhconv(text, _locale):
        return text

log = logging.getLogger("translate")

SUB2API_BASE = os.environ.get("SUB2API_BASE", "")       # e.g. http://127.0.0.1:8080/v1
SUB2API_KEY = os.environ.get("SUB2API_KEY", "")
SUB2API_MODEL = os.environ.get("SUB2API_MODEL", "gpt-4o-mini")

_CJK = re.compile(r"[一-鿿]")


def cjk_ratio(text):
    if not text:
        return 0.0
    return len(_CJK.findall(text)) / max(len(text), 1)


def to_simplified(text):
    """Traditional/mixed Chinese -> Simplified (local, instant)."""
    return _zhconv(text, "zh-cn")


async def _via_sub2api(text):
    if not (SUB2API_BASE and SUB2API_KEY):
        return None
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                f"{SUB2API_BASE.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {SUB2API_KEY}"},
                json={
                    "model": SUB2API_MODEL,
                    "messages": [
                        {"role": "system",
                         "content": "Translate the user's text into Simplified Chinese. "
                                    "Keep line breaks, numbers, dates and URLs exactly as-is. "
                                    "Output only the translation."},
                        {"role": "user", "content": text},
                    ],
                    "temperature": 0,
                },
            )
            resp.raise_for_status()
            out = resp.json()["choices"][0]["message"]["content"].strip()
            return out or None
    except Exception as exc:  # noqa: BLE001
        log.warning("sub2api translate failed: %s", exc)
        return None


async def _via_google(text):
    """Free gtx endpoint; fine for low volume, no key needed."""
    try:
        async with httpx.AsyncClient(timeout=20) as client:
            resp = await client.get(
                "https://translate.googleapis.com/translate_a/single",
                params={"client": "gtx", "sl": "auto", "tl": "zh-CN",
                        "dt": "t", "q": text},
            )
            resp.raise_for_status()
            data = json.loads(resp.text)
            segments = [seg[0] for seg in (data[0] or []) if seg and seg[0]]
            out = "".join(segments).strip()
            return out or None
    except Exception as exc:  # noqa: BLE001
        log.warning("google translate failed: %s", exc)
        return None


async def to_chinese(text):
    """Best-effort translate to Simplified Chinese; falls back to original."""
    if not text or not text.strip():
        return ""
    if cjk_ratio(text) > 0.25:          # already Chinese: just normalize script
        return to_simplified(text)
    translated = await _via_sub2api(text) or await _via_google(text)
    if translated:
        return to_simplified(translated)
    return text
