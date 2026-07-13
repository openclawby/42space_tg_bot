"""Clawby relay client with pacing for the 20-calls/min free-plan limit."""
import asyncio
import json
import logging
import time

import httpx

from . import config

log = logging.getLogger("clawby")

_last_call = 0.0
_pace_lock = asyncio.Lock()


async def relay(name, params, retries=2):
    """POST /api/relay with global pacing + retry. Returns the `data` payload."""
    global _last_call
    async with _pace_lock:
        wait = config.RELAY_MIN_GAP - (time.monotonic() - _last_call)
        if wait > 0:
            await asyncio.sleep(wait)
        _last_call = time.monotonic()

    body = {"name": name, "params": params}
    async with httpx.AsyncClient(timeout=25) as client:
        for attempt in range(retries + 1):
            try:
                resp = await client.post(
                    f"{config.CLAWBY_BASE}/api/relay",
                    headers={"X-API-Key": config.CLAWBY_API_KEY,
                             "Content-Type": "application/json"},
                    json=body,
                )
                if resp.status_code == 429:
                    raise httpx.HTTPStatusError("rate limited", request=resp.request, response=resp)
                resp.raise_for_status()
                payload = resp.json()
                credits = payload.get("credits") or {}
                if credits.get("remaining") is not None:
                    _remember_credits(credits)
                data = payload.get("data")
                if isinstance(data, str):
                    # relay returns large upstream bodies as a JSON-encoded string
                    try:
                        data = json.loads(data)
                    except ValueError:
                        pass
                return data
            except Exception as exc:  # noqa: BLE001 - retry then surface
                if attempt >= retries:
                    log.warning("relay %s failed: %s", name, exc)
                    raise
                await asyncio.sleep(5 * (attempt + 1))


_credits_cache = {}


def _remember_credits(credits):
    _credits_cache.update(credits)
    _credits_cache["at"] = int(time.time())


def credits_snapshot():
    return dict(_credits_cache)


LIST_PAGE = 15   # relay truncates bodies at ~200KB; zh translations fatten each market (adaptive halving below handles outliers)
MIN_PAGE = 3


async def list_live_markets(max_calls=24):
    """All live markets, truncation-safe: halve the page size whenever a page
    comes back unparseable (oversized), grow it back on success."""
    out, offset, page_size, calls = [], 0, LIST_PAGE, 0
    while calls < max_calls:
        calls += 1
        data = await relay("ft42_markets", {
            "status": "live", "order": "end_timestamp", "ascending": True,
            "limit": page_size, "offset": offset,
            "locale": config.MARKET_LOCALE,  # official zh translation: title + resolution criteria
        })
        if not isinstance(data, dict):  # truncated page: retry same offset, smaller
            if page_size <= MIN_PAGE:
                log.error("markets page at offset %s unparseable even at %d; got %d markets",
                          offset, page_size, len(out))
                break
            page_size = max(page_size // 2, MIN_PAGE)
            continue
        page = data.get("data") or []
        out.extend(page)
        if not (data.get("pagination") or {}).get("hasMore") or not page:
            break
        offset += len(page)
        page_size = min(page_size * 2, LIST_PAGE)  # recover after a slim stretch
    return out


async def market_activity(market_address, start_ts, limit=100):
    data = await relay("ft42_activity", {
        "market": market_address, "start": int(start_ts), "limit": limit,
    })
    if isinstance(data, dict):
        return data.get("data") or []
    return data or []
