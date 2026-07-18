"""The 60s scan cycle: one market snapshot feeds three detectors.

A. ending-soon:  ends within N minutes  -> odds/Resolution/Pool/Volume/MCap
B. new-market:   first-seen & fresh createdAt -> market info
C. big-trade:    volume-delta gated ft42_activity -> trades >= X USDT
"""
import asyncio
import logging
import time
from datetime import datetime, timedelta, timezone

from . import analysis, clawby, config, db, tg, translate
from .i18n import cur_lang, t

log = logging.getLogger("scanner")

DISPLAY_TZ = timezone(timedelta(hours=config.TZ_OFFSET_HOURS))
TRADE_EMOJI = {"MINT": "🟢", "BUY": "🟢", "REDEEM": "🔴", "SELL": "🔴"}


# -- helpers ----------------------------------------------------------------

def _parse_iso(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def _fmt_ts(dt):
    if not dt:
        return "-"
    return dt.astimezone(DISPLAY_TZ).strftime("%m-%d %H:%M")


def _fmt_full(dt, tz):
    """Verbose timestamp, format follows the message language."""
    return dt.astimezone(tz).strftime(t("ts_full"))


def _fmt_usd(value):
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        return "-"
    if v >= 1_000_000:
        return f"${v/1_000_000:.2f}M"
    if v >= 1_000:
        return f"${v/1_000:.1f}K"
    return f"${v:,.2f}"


def _market_link(market):
    address = market.get("address", "")
    try:
        return config.MARKET_URL_TMPL.format(address=address,
                                             slug=market.get("slug") or address)
    except (KeyError, IndexError):
        return f"https://www.42.space/event/{address}"


def _pool_usd(market):
    """Collateral pool estimate: sum(outcome payout x mintedQuantity)."""
    total = 0.0
    for o in market.get("outcomes") or []:
        try:
            total += float(o.get("payout") or 0) * float(o.get("mintedQuantity") or 0)
        except (TypeError, ValueError):
            continue
    return total


MEDALS = ("🥇", "🥈", "🥉")
DIVIDER = "━━━━━━━━━━━━━━"


def _bar(frac, width=8):
    filled = max(0, min(width, round(frac * width)))
    return "▰" * filled + "▱" * (width - filled)


def _title_text(market):
    """zh: official localized title (fallback question); en: the question."""
    if cur_lang() == "zh":
        tr = market.get("translation") or {}
        title = tr.get("title") or market.get("question", "?")
        return translate.to_simplified(str(title))
    return str(market.get("question", "?"))


def _is_muted(market, settings):
    """Keyword mute for new/ending alerts; matches EN question + zh title,
    both normalized to lowercase Simplified so either script hits."""
    keywords = settings.get("mute_keywords") or []
    if not keywords:
        return False
    hay = translate.to_simplified(
        f"{market.get('question', '')} {(market.get('translation') or {}).get('title', '')}"
    ).lower()
    return any(k in hay for k in keywords)


def _title_line(market):
    """Headline as plain bold+underline text (no link — Telegram renders links
    in low-contrast blue; the event link moved to the footer)."""
    return f"📌 <b><u>{tg.esc(_title_text(market))}</u></b>"


def _footer(market):
    """Last content line of every alert: the event link."""
    return f'🔗 <a href="{_market_link(market)}">' + t("view_market") + "</a>"


import re

_MD_LINK = re.compile(r"\[([^\]]+)\]\(([^)]*)\)")
_BARE_URL = re.compile(r"https?://\S+")



def _flatten_criteria(raw):
    """Markdown -> plain text ready for translation; URLs pulled out so the
    translator cannot mangle them (re-appended verbatim afterwards)."""
    links = []

    def md_repl(m):
        if m.group(2):
            links.append(m.group(2))
        return m.group(1)

    raw = _MD_LINK.sub(md_repl, raw)

    def url_repl(m):
        links.append(m.group(0).rstrip(".,)"))
        return ""

    raw = _BARE_URL.sub(url_repl, raw)
    lines = []
    for line in raw.splitlines():
        line = line.strip().replace("**", "")
        if not line:
            continue
        if line.startswith("#"):
            lines.append(f"[{line.lstrip('#').strip()}]")
        else:
            lines.append(line)
    return "\n".join(lines), list(dict.fromkeys(links))


def _raw_criteria_en(market):
    """EN source text for machine parsing (CA / pair / metric keywords)."""
    return "\n".join([str(market.get("description") or ""),
                      str(market.get("ancillaryData") or "")])


async def _criteria_text(market):
    """Resolution criteria in the active language. en: EN source flattened
    locally (free). zh: translated via the translate chain + cached per
    market (cache stores zh only, so switching languages is safe)."""
    plain, links = _flatten_criteria(_raw_criteria_en(market))
    if not plain:
        return ""
    if cur_lang() == "zh":
        addr = market.get("address", "")
        cached = db.get_criteria(addr) if addr else None
        if cached is not None:
            text = cached
        else:
            text = await translate.to_chinese(plain[:1600])
            if addr:
                db.set_criteria(addr, text)
    else:
        text = plain[:1600]
    if links:
        text += "\n" + t("links_label") + "\n" + "\n".join(links)
    return text


async def _criteria_quote(market):
    text = await _criteria_text(market)
    if not text:
        return ""
    # truncate the body only - the links section is never dropped
    label = t("links_label")
    if label in text:
        body, links_part = text.split("\n" + label, 1)
        links_part = "\n" + label + links_part
    else:
        body, links_part = text, ""
    if len(body) > config.CRITERIA_MAX_CHARS:
        body = body[:config.CRITERIA_MAX_CHARS].rsplit("\n", 1)[0] + "\n" + t("criteria_more")
    return (t("criteria_title") + f"\n<blockquote expandable>{tg.esc(body)}"
            f"{tg.esc(links_part)}</blockquote>")


# -- effective trading cutoff -----------------------------------------------

# matches both phrasings seen in the wild:
#   "The market closes for trading at **July 19 2026 19:00:00 UTC**"
#   "**Market Closure:** Trading closes early at **July 12, 2026 23:00:00 UTC**"
_CLOSURE_RE = re.compile(r"closes?\s+(?:early\s+)?(?:for\s+trading\s+)?at[:\s*]*"
                         r"([A-Za-z]+\s+\d{1,2},?\s+\d{4}[\s,]+[\d:]+)\s*UTC",
                         re.IGNORECASE)
_MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june",
     "july", "august", "september", "october", "november", "december"])}


def _parse_closure_text(text):
    m = _CLOSURE_RE.search(text or "")
    if not m:
        return None
    token = m.group(1).replace(",", " ")
    parts = token.split()
    if len(parts) < 4:
        return None
    month = _MONTHS.get(parts[0].lower())
    if not month:
        return None
    try:
        day, year = int(parts[1]), int(parts[2])
        hms = [int(x) for x in parts[3].split(":")]
        while len(hms) < 3:
            hms.append(0)
        return datetime(year, month, day, hms[0], hms[1], hms[2], tzinfo=timezone.utc)
    except (ValueError, IndexError):
        return None


def _effective_end(market):
    """Real last-bet time: the 'Market Closure / closes for trading at' line in
    the source criteria wins (some markets carry a placeholder endDate years
    out); fallback is endDate."""
    closure = (_parse_closure_text(str(market.get("description") or ""))
               or _parse_closure_text(str(market.get("ancillaryData") or "")))
    return closure or _parse_iso(market.get("endDate"))


def _odds_lines(market, max_lines=12):
    """Ranked odds: medal + relative bar + bold pct + name + raw price."""
    outcomes = market.get("outcomes") or []
    prices = []
    for o in outcomes:
        try:
            prices.append(max(float(o.get("price") or 0), 0.0))
        except (TypeError, ValueError):
            prices.append(0.0)
    total = sum(prices) or 1.0
    ranked = sorted(zip(outcomes, prices), key=lambda x: x[1], reverse=True)
    peak = ranked[0][1] if ranked and ranked[0][1] > 0 else 1.0
    lines = []
    for i, (o, p) in enumerate(ranked[:max_lines]):
        pct = p / total * 100
        tag = MEDALS[i] if i < len(MEDALS) else "▫️"
        lines.append(f"{tag} {_bar(p / peak)} <b>{pct:.1f}%</b> {tg.esc(o.get('name', '?'))}"
                     f" <code>{p:.3g}</code>")
    if len(ranked) > max_lines:
        lines.append(t("more_outcomes", n=len(ranked) - max_lines))
    return "\n".join(lines)


def _meta_quote(market):
    """Secondary facts folded into a quote block; MCap kept bold (it is the
    threshold users filter on)."""
    end_dt = _effective_end(market)
    res_dt = _parse_iso(market.get("resolutionTime"))
    line1 = (f"💰 MCap <b>{_fmt_usd(market.get('totalMarketCap'))}</b>"
             f" · Vol {_fmt_usd(market.get('volume'))}"
             f" · Pool {_fmt_usd(_pool_usd(market))}")
    line2 = t("last_bet", ts=_fmt_ts(end_dt))
    if res_dt:
        line2 += t("resolves", ts=_fmt_ts(res_dt))
    line2 += f" · 👥 {market.get('traders', 0)} · UTC+{config.TZ_OFFSET_HOURS}"
    return f"<blockquote>{line1}\n{line2}</blockquote>"


async def _market_block(market, extra_header=""):
    parts = [
        extra_header,
        DIVIDER,
        "",
        _title_line(market),
        "",
        _odds_lines(market),
    ]
    criteria = await _criteria_quote(market)
    if criteria:
        parts.append(criteria)
    parts.append(_meta_quote(market))
    return "\n".join(parts)


# -- detectors --------------------------------------------------------------

async def detect_ending(markets, settings, now):
    if not settings["ending_enabled"]:
        return []
    blocks = []
    window = settings["ending_minutes"]
    for m in markets:
        # last-bet time: explicit "closes for trading at" from the criteria
        # wins over endDate (which can be a placeholder years out)
        end_dt = _effective_end(m)
        if not end_dt:
            continue
        minutes_left = (end_dt - now).total_seconds() / 60
        if not 0 < minutes_left <= window:
            continue
        if float(m.get("totalMarketCap") or 0) < settings["ending_mcap_min"]:
            continue
        if _is_muted(m, settings):
            continue
        addr = m.get("address", "")
        if not addr or db.was_ending_alerted(addr):
            continue
        db.mark_ending_alerted(addr)
        header = t("ending_header", mins=minutes_left, tz=config.TZ_OFFSET_HOURS,
                   local=_fmt_full(end_dt, DISPLAY_TZ),
                   utc=_fmt_full(end_dt, timezone.utc))
        block = await _market_block(m, extra_header=header)
        verdict = await analysis.analyze_market(m, _raw_criteria_en(m))
        if verdict:
            block += "\n" + verdict
        blocks.append(block + "\n" + _footer(m))
    return blocks


async def detect_new(markets, settings, now, first_run):
    blocks = []
    window = timedelta(minutes=settings["new_window_min"])
    for m in markets:
        addr = m.get("address", "")
        if not addr or db.is_market_seen(addr):
            continue
        db.mark_market_seen(addr)
        if first_run or not settings["new_enabled"]:
            continue  # seed silently on first run
        # freshness = when trading actually OPENED (markets are often created
        # hours ahead of startDate; createdAt alone misses pre-created ones)
        opened = _parse_iso(m.get("startDate")) or _parse_iso(m.get("createdAt"))
        if opened and now - opened > window:
            continue  # old market that merely entered our snapshot
        if float(m.get("totalMarketCap") or 0) < settings["new_mcap_min"]:
            continue
        if _is_muted(m, settings):
            continue
        block = await _market_block(m, extra_header=t("new_header"))
        blocks.append(block + "\n" + _footer(m))
    return blocks


async def detect_trades(markets, settings, now, first_run):
    """Volume-delta gating: only markets whose cumulative volume moved get an
    ft42_activity call, capped at ACTIVITY_BUDGET per cycle."""
    blocks = []
    changed = []
    for m in markets:
        addr = m.get("address", "")
        if not addr:
            continue
        vol = float(m.get("volume") or 0)
        prev_vol, last_ts = db.get_market_state(addr)
        if prev_vol is None or first_run:
            db.set_market_state(addr, vol, int(now.timestamp()) - config.SCAN_INTERVAL)
            continue
        if vol > prev_vol + 1e-9:
            changed.append((m, prev_vol, last_ts))
    if not settings["trade_enabled"]:
        for m, _, _ in changed:
            db.set_market_state(m["address"], float(m.get("volume") or 0), int(now.timestamp()))
        return []

    for m, _prev, last_ts in changed[:config.ACTIVITY_BUDGET]:
        addr = m["address"]
        start = last_ts or int(now.timestamp()) - 300
        try:
            acts = await clawby.market_activity(addr, start_ts=start)
        except Exception:  # noqa: BLE001 - keep state, retry next cycle
            continue
        db.set_market_state(addr, float(m.get("volume") or 0), int(now.timestamp()))
        for a in acts:
            a_type = str(a.get("type", "")).upper()
            if a_type in settings["trade_exclude_types"]:
                continue
            usd = abs(float(a.get("collateral") or 0))
            if usd < settings["trade_usd_min"]:
                continue
            key = f"{a.get('transactionHash', '')}:{a.get('tokenId', '')}:{a.get('timestamp', '')}"
            if db.is_trade_seen(key):
                continue
            db.mark_trade_seen(key)
            trade_ts = datetime.fromtimestamp(int(a.get("timestamp") or 0), tz=timezone.utc)
            user = a.get("userAddress", "")
            usd_txt = f"${usd:,.0f}" if usd < 10_000 else _fmt_usd(usd)
            side = TRADE_EMOJI.get(a_type, "🔵")
            parts = [
                t("whale_header", usd=usd_txt, side=side, ttype=tg.esc(a_type)),
                DIVIDER,
                "",
                _title_line(m),
                "",
                f"🎯 <b>{tg.esc(a.get('outcome', '?'))}</b> @ <code>{float(a.get('tradePrice') or 0):.4g}</code>"
                f" · {float(a.get('size') or 0):,.0f} " + t("shares"),
            ]
            criteria = await _criteria_quote(m)
            if criteria:
                parts.append(criteria)
            parts.append(
                f"<blockquote>👤 <code>{user[:8]}…{user[-6:]}</code>"
                f" · {_fmt_ts(trade_ts)} UTC+{config.TZ_OFFSET_HOURS}"
                f" · " + t("market_mcap") + f" <b>{_fmt_usd(m.get('totalMarketCap'))}</b></blockquote>")
            parts.append(_footer(m))
            blocks.append("\n".join(parts))
    if len(changed) > config.ACTIVITY_BUDGET:
        log.info("trade scan deferred %d markets to next cycle",
                 len(changed) - config.ACTIVITY_BUDGET)
    return blocks


# -- cycle loop -------------------------------------------------------------

async def run_cycle():
    settings = db.get_settings()
    now = datetime.now(timezone.utc)
    first_run = db.seen_markets_empty()

    markets = await clawby.list_live_markets()
    db.set_meta("last_cycle_ts", int(now.timestamp()))
    db.set_meta("live_markets", len(markets))

    ending = await detect_ending(markets, settings, now)
    new = await detect_new(markets, settings, now, first_run)
    trades = await detect_trades(markets, settings, now, first_run)

    # one message per market/trade: every alert renders fully (a combined
    # message gets chunk-split and can exceed Telegram's entity cap)
    max_per_kind = 12  # flood protection: 42.space sometimes batch-launches
    for kind, blocks in (("ending", ending), ("new", new), ("trade", trades)):
        for block in blocks[:max_per_kind]:
            await tg.send(block, kind=kind)
            await asyncio.sleep(1.1)  # Telegram per-chat rate limit
        if len(blocks) > max_per_kind:
            await tg.send(t("overflow", n=len(blocks), kind=kind, m=max_per_kind),
                          kind=kind)
    if first_run:
        log.info("first run: seeded %d markets silently", len(markets))
    db.prune()
    return {"markets": len(markets), "ending": len(ending),
            "new": len(new), "trades": len(trades)}


async def scanner_loop():
    log.info("scanner loop started (interval %ss)", config.SCAN_INTERVAL)
    while True:
        started = time.monotonic()
        try:
            stats = await run_cycle()
            log.info("cycle ok: %s", stats)
            db.set_meta("last_error", "")
        except Exception as exc:  # noqa: BLE001 - loop must survive anything
            log.exception("cycle failed")
            db.set_meta("last_error", f"{int(time.time())}: {exc}")
        elapsed = time.monotonic() - started
        await asyncio.sleep(max(config.SCAN_INTERVAL - elapsed, 5))
