"""Ending-alert win-probability analysis.

Crypto valuation markets (CA / pair found in the resolution criteria):
  query DexScreener via the Clawby relay -> live FDV / MCap / price ->
  deterministically match the value against the outcome buckets.

Everything else: X (Twitter) search via relay -> LLM verdict (sub2api,
optional) -> plain mention-count heuristic as the keyless fallback.
"""
import json
import logging
import re

from . import clawby, tg, translate

log = logging.getLogger("analysis")

# -- outcome bucket parsing ---------------------------------------------------

_MULT = {"K": 1e3, "M": 1e6, "B": 1e9, "T": 1e12}
_NUM = r"\$?\s*([\d,.]+)\s*([KMBT])?"


def _num(raw, suffix):
    try:
        value = float(str(raw).replace(",", ""))
    except ValueError:
        return None
    return value * _MULT.get((suffix or "").upper(), 1.0)


def parse_bucket(name):
    """Outcome name -> (lo, hi) in USD; None if not a numeric bucket.
    Handles '< $100M', '≥ $500M', '$500M+', '$100M - $125M'."""
    text = str(name).strip()
    m = re.match(rf"^[<≤]\s*{_NUM}$", text)
    if m:
        hi = _num(m.group(1), m.group(2))
        return (float("-inf"), hi) if hi is not None else None
    m = re.match(rf"^[>≥]\s*{_NUM}$", text) or re.match(rf"^{_NUM}\s*\+$", text)
    if m:
        lo = _num(m.group(1), m.group(2))
        return (lo, float("inf")) if lo is not None else None
    m = re.match(rf"^{_NUM}\s*[-–—]\s*{_NUM}$", text)
    if m:
        lo, hi = _num(m.group(1), m.group(2)), _num(m.group(3), m.group(4))
        return (lo, hi) if lo is not None and hi is not None else None
    return None


def _fmt_usd(value):
    if value is None:
        return "-"
    for suffix, mult in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(value) >= mult:
            return f"${value / mult:,.2f}{suffix}"
    return f"${value:,.4g}"


# -- criteria reference extraction --------------------------------------------

_DEXS_PAIR = re.compile(r"dexscreener\.com/([a-z0-9_-]+)/(0x[a-fA-F0-9]{40}|[1-9A-HJ-NP-Za-km-z]{32,44})", re.I)
_CA_LINE = re.compile(r"\bCA\b[^0-9A-Za-z]{0,20}(?:of\s+\$?\w+\s+is\s+)?(0x[a-fA-F0-9]{40}|[1-9A-HJ-NP-Za-km-z]{32,44})")
_ANY_EVM = re.compile(r"0x[a-fA-F0-9]{40}")
_MAX_SUPPLY = re.compile(r"Maximum\s+Supply[^0-9]{0,40}([\d,]{4,})", re.I)
# per-market resolution-price spec, e.g. "most recent 120 qualifying 1-minute
# candles" / "Length: 120 ... 1-minute timeframe" - parsed, never assumed
_SMA_N = re.compile(r"(?:most\s+recent\s+(\d+)\s+qualifying|Length:\s*(\d+))", re.I)
_SMA_TF = re.compile(r"(\d+)\s*-\s*minute\s+(?:candles?|timeframe)", re.I)
_SRC_RE = re.compile(r"Resolution\s+Source[^\[]{0,120}\[([^\]]+)\]", re.I)

# dexscreener chainId -> gmgn kline chain (candles only exist for these)
GMGN_CHAINS = {"solana": "sol", "bsc": "bsc", "ethereum": "eth", "base": "base",
               "tron": "tron", "monad": "monad", "hyperevm": "hyperevm"}


def extract_refs(text, market_address=""):
    """Pull pair / token CA / max supply / metric out of the EN criteria."""
    text = str(text or "")
    refs = {"pair_chain": None, "pair": None, "ca": None, "max_supply": None, "metric": None}
    m = _DEXS_PAIR.search(text)
    if m:
        refs["pair_chain"], refs["pair"] = m.group(1).lower(), m.group(2)
    m = _CA_LINE.search(text)
    skip = {market_address.lower(), (refs["pair"] or "").lower()}
    if m and m.group(1).lower() not in skip:
        refs["ca"] = m.group(1)
    else:  # fallback: first EVM address that is neither the pair nor the market itself
        for cand in _ANY_EVM.findall(text):
            if cand.lower() not in skip:
                refs["ca"] = cand
                break
    m = _MAX_SUPPLY.search(text)
    if m:
        try:
            refs["max_supply"] = float(m.group(1).replace(",", ""))
        except ValueError:
            pass
    lowered = text.lower()
    if "fdv" in lowered or "fully diluted" in lowered:
        refs["metric"] = "fdv"
    elif "market cap" in lowered or "mcap" in lowered:
        refs["metric"] = "mcap"
    elif "price" in lowered:
        refs["metric"] = "price"
    m = _SMA_N.search(text)
    refs["sma_len"] = int(m.group(1) or m.group(2)) if m else None
    m = _SMA_TF.search(text)
    refs["sma_tf"] = int(m.group(1)) if m else (1 if refs["sma_len"] else None)
    m = _SRC_RE.search(text)
    refs["source_name"] = m.group(1).strip() if m else None
    return refs


# -- crypto path ---------------------------------------------------------------

async def _dexscreener_best_pair(query, chain=None):
    data = await clawby.relay("dexscreener_search", {"q": query})
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            return None
    pairs = (data or {}).get("pairs") or []
    if chain:
        chained = [p for p in pairs if str(p.get("chainId", "")).lower() == chain]
        pairs = chained or pairs
    pairs.sort(key=lambda p: (p.get("liquidity") or {}).get("usd") or 0, reverse=True)
    return pairs[0] if pairs else None


async def _sma_price(chain_id, token_ca, sma_len, tf_min):
    """True resolution-style price: SMA of the last N closes from GMGN klines.
    Returns (sma, candles_used) or None when the chain has no kline source."""
    gmgn_chain = GMGN_CHAINS.get(str(chain_id or "").lower())
    if not (gmgn_chain and token_ca and sma_len):
        return None
    res_map = {1: "1m", 5: "5m", 15: "15m", 60: "1h"}
    resolution = res_map.get(tf_min or 1)
    if not resolution:
        return None
    import time
    # GMGN kline: from/to are MILLISECONDS (catalog says seconds - verified
    # wrong), and each request caps at ~100 candles -> paginate backwards
    tf_ms = (tf_min or 1) * 60_000
    to_ms = int(time.time() * 1000)
    by_time = {}
    for _ in range(3):
        try:
            data = await clawby.relay("dex_token_kline", {
                "chain": gmgn_chain, "address": token_ca, "resolution": resolution,
                "from": to_ms - 120 * tf_ms, "to": to_ms,
            })
        except Exception:  # noqa: BLE001
            break
        if isinstance(data, str):
            try:
                data = json.loads(data)
            except ValueError:
                break
        rows = (data or {}).get("list") or ((data or {}).get("data") or {}).get("list") or []
        for r in rows:
            try:
                t, c = int(r.get("time") or 0), float(r.get("close") or 0)
                if t and c > 0:
                    by_time[t] = c
            except (TypeError, ValueError, AttributeError):
                continue
        if not rows or len(by_time) >= sma_len:
            break
        to_ms = min(by_time) - 1 if by_time else to_ms - 100 * tf_ms
    if len(by_time) < max(int(sma_len * 0.5), 5):  # too sparse to be meaningful
        return None
    closes = [c for _, c in sorted(by_time.items())][-sma_len:]
    return sum(closes) / len(closes), len(closes)


def _match_bucket(market, value):
    hit, any_bucket = None, False
    for o in market.get("outcomes") or []:
        rng = parse_bucket(o.get("name", ""))
        if not rng:
            continue
        any_bucket = True
        lo, hi = rng
        if lo <= value < hi:  # boundary goes to the higher bucket per 42 rules
            hit = (o.get("name"), lo, hi)
    return hit, any_bucket


def _bucket_line(hit, value, prefix):
    if not hit:
        return f"{prefix} 未落入任何列出区间"
    lo, hi = hit[1], hit[2]
    pos = []
    if lo != float("-inf") and value:
        pos.append(f"距下界 {(value - lo) / value * 100:+.1f}%")
    if hi != float("inf") and value:
        pos.append(f"距上界 {(hi - value) / value * 100:.1f}%")
    return f"{prefix} <b>「{tg.esc(hit[0])}」</b>" + ("  (" + " · ".join(pos) + ")" if pos else "")


async def crypto_verdict(market, criteria_text):
    refs = extract_refs(criteria_text, market.get("address", ""))
    if not (refs["pair"] or refs["ca"]) or not refs["metric"]:
        return None
    pair = None
    if refs["pair"]:
        pair = await _dexscreener_best_pair(refs["pair"], refs["pair_chain"])
    if pair is None and refs["ca"]:
        pair = await _dexscreener_best_pair(refs["ca"], refs["pair_chain"])
    if pair is None:
        return None
    price = float(pair.get("priceUsd") or 0)
    if refs["metric"] == "fdv":
        value_spot = price * refs["max_supply"] if (refs["max_supply"] and price) else float(pair.get("fdv") or 0)
        basis = (f"价 × 供应 {refs['max_supply']:,.0f}" if refs["max_supply"] else "DexScreener fdv")
    elif refs["metric"] == "mcap":
        value_spot = float(pair.get("marketCap") or pair.get("fdv") or 0)
        basis = "DexScreener marketCap"
    else:
        value_spot = price
        basis = "DexScreener price"
    if not value_spot:
        return None
    metric_label = {"fdv": "FDV", "mcap": "MCap", "price": "价格"}[refs["metric"]]
    src = f"{pair.get('dexId', '?')}@{pair.get('chainId', '?')}"
    h1 = (pair.get("priceChange") or {}).get("h1")

    # per-market resolution basis: real SMA when a kline source exists
    sma_result = None
    if refs["sma_len"] and price:
        token_for_kline = refs["ca"] or (pair.get("baseToken") or {}).get("address")
        sma_result = await _sma_price(pair.get("chainId"), token_for_kline,
                                      refs["sma_len"], refs["sma_tf"])

    lines = [f"🔮 <b>实测胜率分析</b>（{tg.esc(src)} · {tg.esc(basis)}）"]
    if sma_result:
        sma, used = sma_result
        value_sma = value_spot * (sma / price)  # every metric here scales linearly with price
        hit_sma, _ = _match_bucket(market, value_sma)
        hit_spot, _ = _match_bucket(market, value_spot)
        lines.append(f"判定口径 {metric_label} <b>{_fmt_usd(value_sma)}</b>"
                     f"（SMA{refs['sma_len']}×{refs['sma_tf']}m 实算, {used}根）")
        lines.append(_bucket_line(hit_sma, value_sma, "→ 命中 ✅"))
        if hit_spot and hit_sma and hit_spot[0] != hit_sma[0]:
            lines.append(f"⚠️ 实时 {metric_label} {_fmt_usd(value_spot)} 已落入 "
                         f"<b>「{tg.esc(hit_spot[0])}」</b> — 均价滞后于现价，区间可能迁移")
        else:
            lines.append(f"实时 {metric_label} {_fmt_usd(value_spot)} · 同区间")
    else:
        hit_spot, any_bucket = _match_bucket(market, value_spot)
        if not any_bucket:
            return None
        lines.append(f"当前 {metric_label} <b>{_fmt_usd(value_spot)}</b>（实时）")
        lines.append(_bucket_line(hit_spot, value_spot, "→ 命中 ✅"))
        if refs["sma_len"]:
            vol_note = f"，近1h波动 {h1}%" if h1 is not None else ""
            lines.append(f"<i>⚠️ 该盘判定口径为 SMA{refs['sma_len']}×{refs['sma_tf']}分钟均价，"
                         f"本链({tg.esc(str(pair.get('chainId')))})无K线源，上为实时估算{vol_note}</i>")
    # official resolution chart differs from our data source -> basis-risk note
    src_name = refs.get("source_name") or ""
    if src_name and "dex screener" not in src_name.lower() and "dexscreener" not in src_name.lower():
        lines.append(f"<i>⚠️ 官方判定源为「{tg.esc(src_name)}」，本估算基于 DEX 聚合价，或有基差</i>")
    return "\n".join(lines)


# -- X + AI path -----------------------------------------------------------------

async def x_ai_verdict(market):
    question = str(market.get("question") or "").strip("?？ ")
    if not question:
        return None
    try:
        data = await clawby.relay("x_search", {"query": question[:80], "sort": "Latest", "count": 12})
    except Exception:  # noqa: BLE001
        return None
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError:
            data = None
    posts = data if isinstance(data, list) else (data or {}).get("data") or (data or {}).get("posts") or []
    texts = []
    for p in posts:
        if isinstance(p, dict):
            t = (p.get("text") or p.get("full_text") or "").strip()
            if t:
                texts.append(t[:280])
    outcomes = [str(o.get("name", "")) for o in market.get("outcomes") or []]

    verdict = await _llm_pick(question, outcomes, texts) if texts else None
    if verdict:
        return ("🔮 <b>AI 胜率分析</b>（X 情报 · 仅供参考）\n"
                f"最可能: <b>「{tg.esc(verdict['pick'])}」</b>\n"
                f"<i>{tg.esc(verdict['reason'][:150])}</i>")
    # keyless / LLM-failed fallback: mention-count heuristic over fetched posts
    if texts and outcomes:
        joined = " ".join(texts).lower()
        counts = [(o, joined.count(o.lower())) for o in outcomes if len(o) >= 2]
        counts = [c for c in counts if c[1] > 0]
        if counts:
            counts.sort(key=lambda x: x[1], reverse=True)
            top = " · ".join(f"{tg.esc(n)}×{c}" for n, c in counts[:4])
            return f"🔮 <b>X 热度统计</b>（近12条提及 · 非AI判断）\n{top}"
    return None


async def _llm_pick(question, outcomes, texts):
    if not (translate.SUB2API_BASE and translate.SUB2API_KEY):
        return None
    prompt = (f"Prediction market question: {question}\n"
              f"Outcomes: {json.dumps(outcomes, ensure_ascii=False)}\n"
              f"Recent X posts:\n" + "\n".join(f"- {t}" for t in texts[:12]) +
              "\n\nBased ONLY on the evidence above, which outcome is most likely to win? "
              'Reply as JSON: {"pick": "<exact outcome name>", "reason": "<one sentence in Simplified Chinese>"}')
    try:
        import httpx
        async with httpx.AsyncClient(timeout=40) as client:
            resp = await client.post(
                f"{translate.SUB2API_BASE.rstrip('/')}/chat/completions",
                headers={"Authorization": f"Bearer {translate.SUB2API_KEY}"},
                json={"model": translate.SUB2API_MODEL, "temperature": 0,
                      "messages": [{"role": "user", "content": prompt}]},
            )
            resp.raise_for_status()
            content = resp.json()["choices"][0]["message"]["content"]
            m = re.search(r"\{.*\}", content, re.S)
            out = json.loads(m.group(0)) if m else None
            if out and out.get("pick") in outcomes:
                return {"pick": out["pick"], "reason": str(out.get("reason", ""))}
    except Exception as exc:  # noqa: BLE001
        log.warning("llm pick failed: %s", exc)
    return None


# -- entry ----------------------------------------------------------------------

FOOTER = ("<i>💡 使用 Clawby skills 进行本地 AI 分析会更加精准</i>\n"
          "<i>🌐 https://www.openclawby.com/</i>")


async def analyze_market(market, criteria_source_text):
    """Best-effort verdict section for an ending alert; never raises."""
    try:
        result = await crypto_verdict(market, criteria_source_text)
        if not result:
            result = await x_ai_verdict(market)
        return (result + "\n" + FOOTER) if result else ""
    except Exception as exc:  # noqa: BLE001
        log.warning("analysis failed for %s: %s", market.get("address", "?"), exc)
        return ""
