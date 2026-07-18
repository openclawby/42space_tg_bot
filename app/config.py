"""Environment configuration (secrets & deploy-time constants).

Runtime-tunable thresholds live in the DB (editable via the admin page);
this module only holds what requires a restart to change.
"""
import os


CLAWBY_API_KEY = os.environ.get("CLAWBY_API_KEY", "")
CLAWBY_BASE = os.environ.get("CLAWBY_BASE", "https://api.openclawby.com")

TG_BOT_TOKEN = os.environ.get("TG_BOT_TOKEN", "")
TG_CHAT_ID = os.environ.get("TG_CHAT_ID", "")

# Chat whitelist: when set (comma-separated), the bot ONLY speaks in these
# chats — alerts fan out to whitelisted chats only, and commands from anywhere
# else are ignored silently (no reply is itself the point: a reply would be
# speaking outside the allowed channels). Empty = legacy open mode.
# Entry forms:  "-100123"           whole chat (any topic)
#               "-100123:456"      ONLY that forum topic of the supergroup
# TG_CHAT_ID entries (same syntax) are always allowed.
TG_ALLOWED_CHATS = {c.strip() for c in os.environ.get("TG_ALLOWED_CHATS", "").split(",")
                    if c.strip()}


def parse_chat(entry):
    """'chat[:topic]' -> (chat_id_str, thread_id_int_or_None)."""
    entry = str(entry).strip()
    if ":" in entry:
        chat, _, thread = entry.partition(":")
        try:
            return chat.strip(), int(thread)
        except ValueError:
            return chat.strip(), None
    return entry, None


def _csv(value):
    return [c.strip() for c in str(value or "").split(",") if c.strip()]


def tg_chat_entries(settings_raw=None):
    """Alert targets: admin-page setting overrides the env value."""
    return _csv((settings_raw or {}).get("tg_chat_id") or TG_CHAT_ID)


def allowed_entries(settings_raw=None):
    """Whitelist: admin-page setting overrides the env value."""
    override = (settings_raw or {}).get("tg_allowed_chats")
    return set(_csv(override)) if override else set(TG_ALLOWED_CHATS)


def chat_allowed(chat_id, thread_id=None, settings_raw=None):
    whitelist = allowed_entries(settings_raw)
    if not whitelist:
        return True
    allowed = whitelist | set(tg_chat_entries(settings_raw))
    keys = {str(chat_id)}
    if thread_id is not None:
        keys.add(f"{chat_id}:{thread_id}")
    # entry "chat" whitelists every topic; "chat:topic" only that topic
    for entry in allowed:
        e_chat, e_thread = parse_chat(entry)
        if e_thread is None and e_chat == str(chat_id):
            return True
        if f"{e_chat}:{e_thread}" in keys:
            return True
    return False

# Community invite appended to the end of every outgoing Telegram message
# (alerts + command replies). Override the text/url via env, or set
# CDC_INVITE_URL="" to switch the footer off entirely.
CDC_INVITE_URL = os.environ.get("CDC_INVITE_URL", "https://42.space/join/CDCClub")
CDC_INVITE_TEXT = os.environ.get("CDC_INVITE_TEXT", "🎟️ Join the CDC Community")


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
    # AI backend (OpenRouter) for translation + win-probability analysis.
    # Env vars only seed the very first boot; afterwards the DB row set from
    # the admin page is the source of truth (swappable at runtime, no restart).
    "openrouter_api_key": os.environ.get("OPENROUTER_API_KEY", ""),
    "openrouter_model": os.environ.get("OPENROUTER_MODEL", "tencent/hy3"),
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
    # -- messaging channels & language (admin-editable, hot-reload) ----------
    "msg_lang": "en",                       # en | zh — outbound message language
    "tg_chat_id": "",                       # override env TG_CHAT_ID ("chat[:topic]")
    "tg_allowed_chats": "",                 # override env TG_ALLOWED_CHATS
    "discord_enabled": "1",
    "discord_webhook": os.environ.get("DISCORD_WEBHOOK", ""),
    # AI win-odds prompt template; placeholders: {question} {outcomes} {posts}
    # {reason_lang} (reason_lang follows msg_lang automatically)
    "ai_prompt_pick": (
        "Prediction market question: {question}\n"
        "Outcomes: {outcomes}\n"
        "Recent X posts:\n{posts}\n\n"
        "Based ONLY on the evidence above, which outcome is most likely to win? "
        'Reply as JSON: {{"pick": "<exact outcome name>", '
        '"reason": "<one short sentence in {reason_lang}>"}}'),
}
