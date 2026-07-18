"""Criteria translation: anything -> Simplified Chinese.

Chain: already-Chinese -> zhconv (local, free) | English -> OpenRouter LLM
(key/model set in the admin page) -> Google free endpoint -> give up
(original text). Results are cached per market in SQLite by the caller.
"""
import json
import logging
import re

import httpx

from . import llm

try:
    from zhconv import convert as _zhconv
except ImportError:  # dependency missing: degrade to no-op
    def _zhconv(text, _locale):
        return text

log = logging.getLogger("translate")

_CJK = re.compile(r"[一-鿿]")


def cjk_ratio(text):
    if not text:
        return 0.0
    return len(_CJK.findall(text)) / max(len(text), 1)


def to_simplified(text):
    """Traditional/mixed Chinese -> Simplified (local, instant)."""
    return _zhconv(text, "zh-cn")


async def _via_openrouter(text):
    return await llm.chat([
        {"role": "system",
         "content": "Translate the user's text into Simplified Chinese. "
                    "Keep line breaks, numbers, dates and URLs exactly as-is. "
                    "Output only the translation."},
        {"role": "user", "content": text},
    ])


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
    translated = await _via_openrouter(text) or await _via_google(text)
    if translated:
        return to_simplified(translated)
    return text
