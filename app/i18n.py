"""Bilingual outbound-message catalog (en/zh), switched via the admin page
(settings key: msg_lang). t() reads the language with a short cache so the
60s scan cycle costs one settings lookup, not dozens."""
import time

from . import db

_cache = {"ts": 0.0, "lang": "en"}


def cur_lang():
    if time.time() - _cache["ts"] > 3:
        raw = db.get_settings()["_raw"]
        _cache.update(ts=time.time(),
                      lang="zh" if raw.get("msg_lang") == "zh" else "en")
    return _cache["lang"]


MSG = {
    "en": {
        "ending_header": ("⏳ <b>Ending Soon — {mins:.0f} min left to bet</b>\n"
                          "🕐 UTC+{tz}: {local}\n🌍 UTC: {utc}"),
        "new_header": "🆕 <b>New Market Live</b>",
        "whale_header": "🐋 <b>Whale Trade {usd}</b> {side} {ttype}",
        "criteria_title": "📋 <b>Resolution Criteria</b>",
        "criteria_more": "… (full text at the market link)",
        "links_label": "Links:",
        "more_outcomes": "▫️ … {n} more outcomes",
        "last_bet": "⏳ Last bet {ts}",
        "resolves": " · Resolves {ts}",
        "shares": "shares",
        "market_mcap": "Market MCap",
        "view_market": "View market on 42.space →",
        "overflow": ("⚠️ {n} {kind} alerts this cycle — sent the first {m}; "
                     "see the admin log for the rest"),
        "ts_full": "%b %d, %Y %H:%M:%S",
        "live_check": "🔮 <b>Live Win-Odds Check</b> ({src} · {basis})",
        "basis_supply": "price × supply {supply:,.0f}",
        "res_basis": ("Resolution basis {metric} <b>{value}</b>"
                      " (SMA{n}×{tf}m computed, {used} candles)"),
        "hits": "→ Hits ✅",
        "outside_bucket": "{prefix} outside every listed bucket",
        "above_lower": "{pct:+.1f}% above lower",
        "to_upper": "{pct:.1f}% to upper",
        "spot_migrate": ("⚠️ Spot {metric} {value} is already in <b>“{bucket}”</b>"
                         " — the SMA lags spot; bucket may migrate"),
        "spot_same": "Spot {metric} {value} · same bucket",
        "current_spot": "Current {metric} <b>{value}</b> (spot)",
        "vol_note": ", 1h move {h1}%",
        "no_kline": ("<i>⚠️ This market resolves on an SMA{n}×{tf}m average, but chain"
                     " ({chain}) has no kline source — figures above are spot estimates{vol}</i>"),
        "official_src": ("<i>⚠️ Official resolution source is “{src}” — this estimate"
                         " uses DEX aggregate prices; basis risk applies</i>"),
        "metric_price": "Price",
        "ai_read": "🔮 <b>AI Win-Odds Read</b> (X intel · not financial advice)",
        "most_likely": "Most likely: <b>“{pick}”</b>",
        "x_mentions": "🔮 <b>X Mention Count</b> (last 12 posts · not AI)",
        "footer": ("<i>💡 Run Clawby skills locally for sharper AI analysis</i>\n"
                   "<i>🌐 https://www.openclawby.com/</i>"),
        "reason_lang": "English",
        "welcome": ("👋 Welcome to the <b>42.space Prediction-Market Alert Bot</b>!\n\n"
                    "✅ <b>This chat is now subscribed.</b> You will automatically receive:\n"
                    "⏳ <b>Ending soon</b> — markets ≤16 min from last bet "
                    "(odds / resolution criteria / live win-odds check)\n"
                    "🆕 <b>New markets</b> — the moment they go live\n"
                    "🐋 <b>Whale trades</b> — single trades ≥ $500\n\n"
                    "Send /stop to unsubscribe at any time.\n\n"
                    "📡 Data: Clawby aggregated API\n🌐 https://www.openclawby.com/"),
        "goodbye": "👋 Unsubscribed. Send /start any time to re-subscribe.",
        "help_unsub": "ℹ️ Not subscribed. Send /start to receive 42.space market alerts.",
        "test_msg": "✅ ft42-bot test message — delivery OK",
    },
    "zh": {
        "ending_header": ("⏳ <b>尾盘预警 · 最后下注剩 {mins:.0f} 分钟</b>\n"
                          "🕐 UTC+{tz}: {local}\n🌍 UTC: {utc}"),
        "new_header": "🆕 <b>新预测上线</b>",
        "whale_header": "🐋 <b>大额交易 {usd}</b> {side} {ttype}",
        "criteria_title": "📋 <b>判定标准</b>",
        "criteria_more": "…(全文见盘口链接)",
        "links_label": "相关链接：",
        "more_outcomes": "▫️ … 其余 {n} 个选项",
        "last_bet": "⏳ 最后下注 {ts}",
        "resolves": " · 判定 {ts}",
        "shares": "份",
        "market_mcap": "市场 MCap",
        "view_market": "在 42.space 查看盘口 →",
        "overflow": "⚠️ 本轮 {kind} 告警共 {n} 条，已推送前 {m} 条，其余见管理台日志",
        "ts_full": "%Y年%m月%d日 %H时%M分%S秒",
        "live_check": "🔮 <b>实测胜率分析</b>（{src} · {basis}）",
        "basis_supply": "价 × 供应 {supply:,.0f}",
        "res_basis": "判定口径 {metric} <b>{value}</b>（SMA{n}×{tf}m 实算, {used}根）",
        "hits": "→ 命中 ✅",
        "outside_bucket": "{prefix} 未落入任何列出区间",
        "above_lower": "距下界 {pct:+.1f}%",
        "to_upper": "距上界 {pct:.1f}%",
        "spot_migrate": ("⚠️ 实时 {metric} {value} 已落入 <b>「{bucket}」</b>"
                         " — 均价滞后于现价，区间可能迁移"),
        "spot_same": "实时 {metric} {value} · 同区间",
        "current_spot": "当前 {metric} <b>{value}</b>（实时）",
        "vol_note": "，近1h波动 {h1}%",
        "no_kline": ("<i>⚠️ 该盘判定口径为 SMA{n}×{tf}分钟均价，"
                     "本链({chain})无K线源，上为实时估算{vol}</i>"),
        "official_src": "<i>⚠️ 官方判定源为「{src}」，本估算基于 DEX 聚合价，或有基差</i>",
        "metric_price": "价格",
        "ai_read": "🔮 <b>AI 胜率分析</b>（X 情报 · 仅供参考）",
        "most_likely": "最可能: <b>「{pick}」</b>",
        "x_mentions": "🔮 <b>X 热度统计</b>（近12条提及 · 非AI判断）",
        "footer": ("<i>💡 使用 Clawby skills 进行本地 AI 分析会更加精准</i>\n"
                   "<i>🌐 https://www.openclawby.com/</i>"),
        "reason_lang": "Simplified Chinese",
        "welcome": ("👋 欢迎使用 <b>42.space 预测市场告警机器人</b>！\n\n"
                    "✅ <b>本对话已订阅推送</b>，你将自动收到：\n"
                    "⏳ <b>尾盘预警</b> — 距最后下注 ≤16 分钟的盘口（赔率 / 判定标准 / 实测胜率分析）\n"
                    "🆕 <b>新盘上线</b> — 新预测开盘即知\n"
                    "🐋 <b>大额交易</b> — 单笔 ≥$500 的鲸鱼动向\n\n"
                    "发送 /stop 可随时退订。\n\n"
                    "📡 数据源：Clawby 聚合 API\n🌐 https://www.openclawby.com/"),
        "goodbye": "👋 已退订推送。随时发送 /start 重新订阅。",
        "help_unsub": "ℹ️ 当前未订阅。发送 /start 订阅 42.space 预测市场告警。",
        "test_msg": "✅ ft42-bot 测试消息 — 推送链路正常",
    },
}


def t(key, **kw):
    text = MSG.get(cur_lang(), MSG["en"]).get(key) or MSG["en"].get(key, key)
    return text.format(**kw) if kw else text
