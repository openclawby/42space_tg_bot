"""SQLite storage: settings, dedup state, alert log.

Plain sqlite3 with a lock — operations are millisecond-scale and the app is
a single 60s-cycle process, so no async driver is warranted.
"""
import sqlite3
import threading
import time

from . import config

_lock = threading.Lock()
_conn = None


def init():
    global _conn
    _conn = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    _conn.row_factory = sqlite3.Row
    with _lock, _conn:
        _conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS seen_markets (address TEXT PRIMARY KEY, first_seen_ts INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS ending_alerted (address TEXT PRIMARY KEY, alerted_ts INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS market_state (
                address TEXT PRIMARY KEY,
                volume REAL NOT NULL DEFAULT 0,
                last_activity_ts INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS seen_trades (k TEXT PRIMARY KEY, ts INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS alerts_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts INTEGER NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS criteria_cache (
                address TEXT PRIMARY KEY, zh TEXT NOT NULL, ts INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS subscribers (
                chat_id TEXT PRIMARY KEY,
                name TEXT NOT NULL DEFAULT '',
                active INTEGER NOT NULL DEFAULT 1,
                subscribed_ts INTEGER NOT NULL
            );
            """
        )
        for k, v in config.DEFAULT_SETTINGS.items():
            _conn.execute("INSERT OR IGNORE INTO settings(key,value) VALUES(?,?)", (k, v))


# -- settings ---------------------------------------------------------------

def get_settings():
    with _lock:
        rows = _conn.execute("SELECT key,value FROM settings").fetchall()
    s = {r["key"]: r["value"] for r in rows}

    def num(key, cast=float):
        try:
            return cast(s.get(key, config.DEFAULT_SETTINGS.get(key, "0")))
        except ValueError:
            return cast(config.DEFAULT_SETTINGS.get(key, "0"))

    return {
        "ending_enabled": s.get("ending_enabled", "1") == "1",
        "ending_minutes": num("ending_minutes"),
        "ending_mcap_min": num("ending_mcap_min"),
        "new_enabled": s.get("new_enabled", "1") == "1",
        "new_mcap_min": num("new_mcap_min"),
        "new_window_min": num("new_window_min"),
        "trade_enabled": s.get("trade_enabled", "1") == "1",
        "trade_usd_min": num("trade_usd_min"),
        "trade_exclude_types": {
            t.strip().upper() for t in s.get("trade_exclude_types", "").split(",") if t.strip()
        },
        "mute_keywords": [
            k.strip().lower() for k in s.get("mute_keywords", "").split(",") if k.strip()
        ],
        "_raw": s,
    }


def save_settings(updates):
    with _lock, _conn:
        for k, v in updates.items():
            if k in config.DEFAULT_SETTINGS:
                _conn.execute("REPLACE INTO settings(key,value) VALUES(?,?)", (k, str(v)))


# -- dedup state ------------------------------------------------------------

def seen_markets_empty():
    with _lock:
        return _conn.execute("SELECT 1 FROM seen_markets LIMIT 1").fetchone() is None


def is_market_seen(address):
    with _lock:
        return _conn.execute("SELECT 1 FROM seen_markets WHERE address=?", (address,)).fetchone() is not None


def mark_market_seen(address):
    with _lock, _conn:
        _conn.execute("INSERT OR IGNORE INTO seen_markets(address,first_seen_ts) VALUES(?,?)",
                      (address, int(time.time())))


def was_ending_alerted(address):
    with _lock:
        return _conn.execute("SELECT 1 FROM ending_alerted WHERE address=?", (address,)).fetchone() is not None


def mark_ending_alerted(address):
    with _lock, _conn:
        _conn.execute("INSERT OR IGNORE INTO ending_alerted(address,alerted_ts) VALUES(?,?)",
                      (address, int(time.time())))


def get_market_state(address):
    with _lock:
        row = _conn.execute("SELECT volume,last_activity_ts FROM market_state WHERE address=?",
                            (address,)).fetchone()
    return (row["volume"], row["last_activity_ts"]) if row else (None, 0)


def set_market_state(address, volume, last_activity_ts):
    with _lock, _conn:
        _conn.execute("REPLACE INTO market_state(address,volume,last_activity_ts) VALUES(?,?,?)",
                      (address, float(volume), int(last_activity_ts)))


def is_trade_seen(key):
    with _lock:
        return _conn.execute("SELECT 1 FROM seen_trades WHERE k=?", (key,)).fetchone() is not None


def mark_trade_seen(key):
    with _lock, _conn:
        _conn.execute("INSERT OR IGNORE INTO seen_trades(k,ts) VALUES(?,?)", (key, int(time.time())))


# -- alert log / meta -------------------------------------------------------

def log_alert(kind, text):
    with _lock, _conn:
        _conn.execute("INSERT INTO alerts_log(ts,kind,text) VALUES(?,?,?)",
                      (int(time.time()), kind, text[:1500]))


def recent_alerts(limit=20):
    with _lock:
        rows = _conn.execute("SELECT ts,kind,text FROM alerts_log ORDER BY id DESC LIMIT ?",
                             (limit,)).fetchall()
    return [dict(r) for r in rows]


def subscribe(chat_id, name=""):
    with _lock, _conn:
        _conn.execute(
            "INSERT INTO subscribers(chat_id,name,active,subscribed_ts) VALUES(?,?,1,?) "
            "ON CONFLICT(chat_id) DO UPDATE SET active=1, name=excluded.name",
            (str(chat_id), name[:80], int(time.time())))


def unsubscribe(chat_id):
    with _lock, _conn:
        cur = _conn.execute("UPDATE subscribers SET active=0 WHERE chat_id=?", (str(chat_id),))
    return cur.rowcount > 0


def active_subscribers():
    with _lock:
        rows = _conn.execute("SELECT chat_id FROM subscribers WHERE active=1").fetchall()
    return [r["chat_id"] for r in rows]


def subscriber_count():
    with _lock:
        row = _conn.execute("SELECT COUNT(*) AS n FROM subscribers WHERE active=1").fetchone()
    return int(row["n"])


def get_criteria(address):
    with _lock:
        row = _conn.execute("SELECT zh FROM criteria_cache WHERE address=?", (address,)).fetchone()
    return row["zh"] if row else None


def set_criteria(address, zh):
    with _lock, _conn:
        _conn.execute("REPLACE INTO criteria_cache(address,zh,ts) VALUES(?,?,?)",
                      (address, zh, int(time.time())))


def set_meta(key, value):
    with _lock, _conn:
        _conn.execute("REPLACE INTO meta(key,value) VALUES(?,?)", (key, str(value)))


def get_meta(key, default=""):
    with _lock:
        row = _conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def prune():
    """Keep the DB small: trades 7d, alert log last 500 rows."""
    cutoff = int(time.time()) - 7 * 86400
    with _lock, _conn:
        _conn.execute("DELETE FROM seen_trades WHERE ts < ?", (cutoff,))
        _conn.execute(
            "DELETE FROM alerts_log WHERE id NOT IN (SELECT id FROM alerts_log ORDER BY id DESC LIMIT 500)"
        )
