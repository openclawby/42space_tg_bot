# ft42-tg-bot — 42.space Prediction-Market Telegram Alert Bot

> 🌐 [中文](./README.zh-CN.md) · **English**

A self-hosted Telegram bot that monitors [42.space](https://www.42.space) prediction markets in real time — **ending-soon / new-market / big-trade alerts** — and pushes them to your Telegram, with self-serve subscription for group members. Built on the Clawby aggregated API (`ft42_*` endpoints), **single-process FastAPI + SQLite**, no extra database required.

---

## ✨ Features

| Feature | Description |
|---|---|
| ⏳ Ending-soon | When the last-bet time is ≤N minutes away (default 16) and total market cap meets the threshold → pushes all odds, resolution criteria, pool, volume, total MCap |
| 🆕 New market | Pushes as soon as a new market opens (the first cycle seeds silently, no spam) |
| 🐋 Big trade | Volume-delta gated; single trades ≥ $X (default 500) → pushed |
| 🔧 Admin panel | `/admin` web page (Basic Auth): tune every threshold live, view status / API quota / recent alerts, one-click test push |
| 🌏 Chinese translation | *(optional)* Translate English resolution criteria into Chinese via any OpenAI-compatible endpoint; shows English as-is when not configured |
| 🎟️ Invite footer | *(optional)* Appends a community invite link to the end of every message |

> Users send `/start` to the bot in Telegram to self-subscribe and `/stop` to unsubscribe — no admin action needed.

---

## 🚀 Quick Start (local)

### 1. Prerequisites
- **Python 3.10+**
- A **Telegram Bot Token** (how-to below)
- A **Clawby API Key** (`ft42_*` data source, from [openclawby.com](https://www.openclawby.com))

### 2. Create a Telegram bot
1. In Telegram, open [@BotFather](https://t.me/BotFather), send `/newbot`, and follow the prompts to get your **bot token** (looks like `123456:ABC-DEF...`).
2. Send any message to your new bot (or add it to a group and post one) — this lets it read a chat id.

### 3. Install dependencies
```bash
cd 42space_tg_bot
python3 -m venv .venv
./.venv/bin/pip install -r requirements.txt
```

### 4. Configure
```bash
cp .env.example .env
```
Edit `.env` and fill in at least `CLAWBY_API_KEY`, `TG_BOT_TOKEN`, `ADMIN_PASSWORD`. See the **Configuration (.env)** section below for all variables.

### 5. Get your TG_CHAT_ID (optional but recommended)
```bash
TG_BOT_TOKEN=your_token python3 get_chat_id.py
```
It lists candidate chat ids; put the one(s) you want into `TG_CHAT_ID` in `.env` (comma-separated).
> You can also leave it blank and just send `/start` to the bot in Telegram to self-subscribe.

### 6. Run
```bash
set -a; source .env; set +a
./.venv/bin/uvicorn app.main:app --port 8642
```
- Admin panel: <http://127.0.0.1:8642/admin> (username `admin`, password = your `ADMIN_PASSWORD`)
- Send `/start` to the bot in Telegram → once you get the welcome message you're subscribed and will start receiving alerts.

---

## 🔧 Configuration (.env)

| Variable | Required | Description |
|---|:---:|---|
| `CLAWBY_API_KEY` | ✅ | Clawby aggregated-API key (`ft42_*` data source). Free tier ~20 calls/min. |
| `TG_BOT_TOKEN` | ✅ | Bot token from @BotFather. |
| `TG_CHAT_ID` | ➖ | Default broadcast chat id(s), comma-separated. Leave blank to rely purely on `/start` self-subscription. |
| `ADMIN_PASSWORD` | ✅ | Password for the `/admin` panel (username is always `admin`). **Change this.** |
| `SUB2API_BASE`<br>`SUB2API_KEY`<br>`SUB2API_MODEL` | ➖ | An **OpenAI-compatible** endpoint for Chinese translation. Point it at your own relay or any official LLM (OpenAI, etc.) with its base url / api key / model name. **Leave blank to skip translation** and show the English criteria as-is. |
| `CDC_INVITE_URL`<br>`CDC_INVITE_TEXT` | ➖ | Invite footer appended to every message. Set `CDC_INVITE_URL` empty to disable it. |
| `SCAN_INTERVAL` / `RELAY_MIN_GAP` / `ACTIVITY_BUDGET` / `MARKET_LOCALE` / `TZ_OFFSET_HOURS` / … | ➖ | Scan frequency, rate limiting, timezone, and other tuning knobs; defaults shown in `.env.example`. |

> ⚠️ **`.env` is loaded by systemd's `EnvironmentFile`, which does NOT support inline `#` comments**; wrap values containing spaces in double quotes (e.g. `CDC_INVITE_TEXT="🎟️ Join CDC"`). Just follow the format in `.env.example`.

---

## 🖥️ Deploy to a server (production, systemd)

Get a Linux server (Ubuntu, etc.) and use the bundled `deploy.sh` for a one-shot deploy: **rsync upload → create venv & install deps → install and start the systemd service.**

### One-command deploy
Run from your **local** project directory:
```bash
DEPLOY_HOST=ubuntu@YOUR_SERVER_IP \
DEPLOY_KEY=~/.ssh/your_key.pem \
./deploy.sh
```
Supported environment variables:
- **`DEPLOY_HOST`** (required): `user@host`, e.g. `ubuntu@1.2.3.4`
- `DEPLOY_KEY`: SSH private key path (default `~/.ssh/id_rsa`); can also be the first argument: `./deploy.sh ~/.ssh/your_key.pem`
- `DEPLOY_DEST`: remote install directory (default `/home/ubuntu/ft42-tg-bot`)

On the first deploy the script creates a remote `.env` from `.env.example` and tells you to fill it in:
```bash
ssh -i ~/.ssh/your_key.pem ubuntu@YOUR_SERVER_IP
nano /home/ubuntu/ft42-tg-bot/.env      # fill in your keys
sudo systemctl restart ft42bot
```
> If you change `DEPLOY_DEST` or the remote user isn't `ubuntu`, update `WorkingDirectory` / `ExecStart` / `EnvironmentFile` in `ft42bot.service` to match.

### Service management
```bash
sudo systemctl status ft42bot      # status
sudo systemctl restart ft42bot     # restart
journalctl -u ft42bot -f           # live logs
```

### Manual deploy (without deploy.sh)
1. Copy the project to the server, e.g. `/home/ubuntu/ft42-tg-bot`
2. `python3 -m venv .venv && ./.venv/bin/pip install -r requirements.txt`
3. `cp .env.example .env` and fill it in
4. `sudo cp ft42bot.service /etc/systemd/system/ && sudo systemctl daemon-reload && sudo systemctl enable --now ft42bot`

> 🔒 **Security note:** the admin panel listens on `0.0.0.0:8642` by default. For public access, allow only your own IP in the firewall/security group and **strongly** put it behind nginx + HTTPS; or don't expose it at all and use an SSH tunnel: `ssh -L 8642:localhost:8642 user@your-server`, then open <http://localhost:8642/admin> locally.

---

## 🧠 How it works

- Each cycle (`SCAN_INTERVAL` seconds): **1× `ft42_markets`** (shared by all three detectors) + **≤`ACTIVITY_BUDGET`× `ft42_activity`** (only for markets whose volume changed).
- A global `RELAY_MIN_GAP` (default 3.2s) throttle keeps you safely under the free-tier 20 calls/min.
- Dedup: ending-soon once per market, new-market by first-seen, trades idempotent by txHash; **restarts never re-alert** (state stored in SQLite).
- Both alerts and self-subscription replies append the invite footer (can be disabled).

### Alert-metric assumptions (edit `scanner.py` if they differ from the 42.space page)
- **Pool** = Σ(outcome.payout × mintedQuantity), an estimate of the collateral pool; **Total MCap** = the API's `totalMarketCap`
- **Odds %** = that outcome's price ÷ the sum of all outcomes' prices (normalized)
- Market link format `https://www.42.space/event/{contract_address}`, overridable via `MARKET_URL_TMPL`
- Trade types: `FINALISE,CLAIM` excluded by default; everything else alerts once `collateral ≥ X` (configurable in the admin panel)

### 💰 Cost note
The Clawby free tier is ~20 calls/min, billed per call. With default settings the baseline is roughly **1,500–3,000 calls/day** (depending on market activity). If your alert volume is high, use a higher-tier key, or raise `SCAN_INTERVAL` / lower `ACTIVITY_BUDGET`.

---

## 🩺 Troubleshooting

| Symptom | What to check |
|---|---|
| **No alerts for a while after startup** | Usually normal — the first cycle seeds existing markets silently without pushing, and only markets meeting a threshold (ending countdown / MCap / trade size) fire. Use the admin panel's "test push" or `curl http://127.0.0.1:8642/health` (check `last_cycle_ts` / `live_markets`) to confirm scanning and delivery work. |
| **No messages at all** | ① Make sure you sent `/start` to the bot (self-subscribe), or that `TG_CHAT_ID` in `.env` is correct; ② check send logs with `journalctl -u ft42bot -f`; ③ verify `TG_BOT_TOKEN`. |
| **Criteria shown in English** | `SUB2API_*` isn't configured — that's expected. Fill in any OpenAI-compatible base / key / model to translate into Chinese. |
| **429 / rate-limit in logs** | Free tier is 20 calls/min. Raise `RELAY_MIN_GAP` (longer gap between calls) or lower `ACTIVITY_BUDGET`. |
| **Can't open the admin panel** | Confirm port `8642` is reachable (or use an SSH tunnel), the username is `admin`, and the password is `ADMIN_PASSWORD` from `.env`. |
| **Config change has no effect** | Threshold changes apply live once saved in the admin panel; changes to **code or `.env`** need `sudo systemctl restart ft42bot`. |

---

## 📁 Project layout
```
app/
  main.py        FastAPI entry: admin panel + settings API + background scanner
  scanner.py     Core scan loop, three detectors, alert rendering
  clawby.py      Clawby relay client (rate limiting + retry)
  tg.py          Telegram sender (HTML, auto-chunking, multi-subscriber)
  responder.py   Handles /start /stop /help self-subscription
  analysis.py    Market analysis (odds, technical indicators, etc.)
  translate.py   English criteria → Chinese (optional LLM) + Traditional→Simplified
  db.py          SQLite state & dedup
  config.py      Environment variables & default settings
  admin.html     Admin panel page
get_chat_id.py   Helper script: discover a chat id
deploy.sh        One-command server deploy
ft42bot.service  systemd unit file
requirements.txt Dependencies
```

---

## ⚠️ Disclaimer
This project is for information aggregation and alerting only and **does not constitute investment advice**. Prediction markets carry risk; make your own decisions.
