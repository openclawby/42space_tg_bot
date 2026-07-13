"""Environment configuration (secrets & deploy-time constants).

Runtime-tunable thresholds live in the DB (editable via the admin page);
this module only holds what requires a restart to change.
"""
import os


CLAWBY_API_KEY = os.environ.get("CLAWBY_API_KEY", "")
CLAWBY_BASE = os.environ.get("CLAWBY_BASE", "https://api.openclawby.com")

TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "")
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "")

# Community invite appended to the end of every outgoing Telegram message
# (alerts + command replies). Override the text/url via env, or set
# CDC_INVITE_URL="" to switch the footer off entirely.
CDC_INVITE_URL = os.environ.get("CDC_INVITE_URL", "https://42.space/join/CDCClub")
CDC_INVITE_TEXT = os.environ.get("CDC_INVITE_TEXT", "🎟️ 加入 CDC 社区")


def invite_footer():
    """HTML footer line appended to outgoing TG messages ('' when disabled).

    Bare URL (not an <a> tag) so it stays visible/copyable when forwarded in
    groups; safe under parse_mode=HTML as it has no markup characters.
    """
    if not CDC_INVITE_URL:
        return ""
    return f"\n\n{CDC_INVITE_TEXT} · {CDC_INVITE_URL}"


ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD", "change-me")

DB_PATH = os.environ.get("DB_PATH", "ft42bot.db")
SCAN_INTERVAL = int(os.environ.get("SCAN_INTERVAL", "60"))          # seconds
RELAY_MIN_GAP = float(os.environ.get("RELAY_MIN_GAP", "3.2"))       # seconds between relay calls (free plan: 20/min)
ACTIVITY_BUDGET = int(os.environ.get("ACTIVITY_BUDGET", "8"))       # max ft42_activity calls per cycle
MARKET_URL_TMPL = os.environ.get("MARKET_URL_TMPL", "https://www.42.space/event/{address}")
TZ_OFFSET_HOURS = int(os.environ.get("TZ_OFFSET_HOURS", "8"))       # display timezone (UTC+8)
MARKET_LOCALE = os.environ.get("MARKET_LOCALE", "zh")               # 42.space official translation locale
CRITERIA_MAX_CHARS = int(os.environ.get("CRITERIA_MAX_CHARS", "700"))

# Default runtime settings (seeded into DB on first start; edit in admin page)
DEFAULT_SETTINGS = {
    "ending_enabled": "1",
    "ending_minutes": "16",        # alert when ends within N minutes
    "ending_mcap_min": "100",      # min Total MCap (USDT) for ending alerts
    "new_enabled": "1",
    "new_mcap_min": "0",           # min Total MCap (USDT) for new-market alerts
    "new_window_min": "30",        # how fresh createdAt must be to count as "new"
    "trade_enabled": "1",
    "trade_usd_min": "500",        # X: alert trades with collateral >= X USDT
    "trade_exclude_types": "FINALISE,CLAIM",
    # comma-separated keywords; matching markets are muted for NEW + ENDING
    # alerts (trades unaffected). Matched against EN question + zh title.
    "mute_keywords": "BTC price range,BTC 价格区间",
}
