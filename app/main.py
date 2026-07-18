"""FastAPI app: admin page + settings API + background scanner."""
import asyncio
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import Depends, FastAPI, Form, HTTPException, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials

from . import clawby, config, db, responder, scanner, tg

logging.basicConfig(level=logging.INFO,
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
# httpx logs every request URL at INFO; for Telegram calls that URL embeds the
# bot token, so keep httpx at WARNING to stop the token leaking into the journal.
logging.getLogger("httpx").setLevel(logging.WARNING)

security = HTTPBasic()
ADMIN_HTML = (Path(__file__).parent / "admin.html").read_text(encoding="utf-8")


def require_admin(credentials: HTTPBasicCredentials = Depends(security)):
    good = secrets.compare_digest(credentials.password, config.ADMIN_PASSWORD)
    if not (credentials.username == "admin" and good):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED,
                            headers={"WWW-Authenticate": "Basic"})
    return True


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    tasks = [asyncio.create_task(scanner.scanner_loop()),
             asyncio.create_task(responder.responder_loop())]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(title="ft42-tg-bot", lifespan=lifespan)


@app.get("/health")
async def health():
    return {"ok": True, "last_cycle_ts": db.get_meta("last_cycle_ts"),
            "live_markets": db.get_meta("live_markets")}


@app.get("/", include_in_schema=False)
async def root():
    return RedirectResponse("/admin")


@app.get("/admin", response_class=HTMLResponse)
async def admin_page(_: bool = Depends(require_admin)):
    return ADMIN_HTML


@app.get("/api/state")
async def api_state(_: bool = Depends(require_admin)):
    settings = db.get_settings()
    return {
        "settings": settings["_raw"],
        "status": {
            "last_cycle_ts": db.get_meta("last_cycle_ts"),
            "live_markets": db.get_meta("live_markets"),
            "last_error": db.get_meta("last_error"),
            "now": int(time.time()),
            "credits": clawby.credits_snapshot(),
            "tg_configured": bool(config.TG_BOT_TOKEN and config.TG_CHAT_ID),
            "subscribers": db.subscriber_count(),
        },
        "recent_alerts": db.recent_alerts(20),
    }


@app.post("/api/settings")
async def api_save(payload: dict, _: bool = Depends(require_admin)):
    numeric = {"ending_minutes", "ending_mcap_min", "new_mcap_min",
               "new_window_min", "trade_usd_min"}
    updates = {}
    for key in config.DEFAULT_SETTINGS:
        if key not in payload:
            continue
        value = payload[key]
        if key in numeric:
            try:
                value = float(value)
                if value < 0:
                    raise ValueError
            except (TypeError, ValueError):
                return JSONResponse({"ok": False, "error": f"invalid {key}"}, status_code=400)
            value = f"{value:g}"
        elif key.endswith("_enabled"):
            value = "1" if value in (True, "1", "true", "on") else "0"
        updates[key] = value
    db.save_settings(updates)
    return {"ok": True, "saved": list(updates)}


_models_cache = {"ts": 0.0, "data": []}


@app.get("/api/models")
async def api_models(_: bool = Depends(require_admin)):
    """OpenRouter model catalog for the admin dropdown (cached 1h; on fetch
    failure the stale list is served so the dropdown keeps working)."""
    if time.time() - _models_cache["ts"] > 3600 or not _models_cache["data"]:
        try:
            async with httpx.AsyncClient(timeout=20) as client:
                resp = await client.get("https://openrouter.ai/api/v1/models")
                resp.raise_for_status()
                models = sorted(
                    ({"id": m["id"], "name": m.get("name") or m["id"]}
                     for m in resp.json().get("data", []) if m.get("id")),
                    key=lambda m: m["id"])
            _models_cache.update(ts=time.time(), data=models)
        except Exception as exc:  # noqa: BLE001
            logging.getLogger("main").warning("model list fetch failed: %s", exc)
    return {"models": _models_cache["data"]}


@app.post("/api/test-send")
async def api_test(_: bool = Depends(require_admin)):
    from .i18n import t as _t
    ok = await tg.send(_t("test_msg"), kind="test")
    return {"ok": ok}
