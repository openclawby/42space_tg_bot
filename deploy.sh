#!/usr/bin/env bash
# Deploy ft42-tg-bot to the EC2 box.
# Usage: DEPLOY_HOST=ubuntu@your-server ./deploy.sh [path/to/key.pem]
set -euo pipefail
cd "$(dirname "$0")"

PEM="${1:-$HOME/.ssh/your-key.pem}"
HOST="${DEPLOY_HOST:?set DEPLOY_HOST=ubuntu@your-server}"
DEST="/home/ubuntu/ft42-tg-bot"

[ -f "$PEM" ] || { echo "pem not found: $PEM  (pass it as arg1)"; exit 1; }

echo ">>> rsync project"
rsync -az -e "ssh -i $PEM -o StrictHostKeyChecking=accept-new" \
  --exclude .venv --exclude '__pycache__' --exclude '*.db' --exclude .env \
  ./ "$HOST:$DEST/"

echo ">>> remote setup"
ssh -i "$PEM" "$HOST" bash -s <<'REMOTE'
set -euo pipefail
cd /home/ubuntu/ft42-tg-bot
python3 -m venv .venv 2>/dev/null || true
./.venv/bin/pip install -q -U pip
./.venv/bin/pip install -q -r requirements.txt
if [ ! -f .env ]; then
  cp .env.example .env
  echo "!!! FIRST DEPLOY: edit /home/ubuntu/ft42-tg-bot/.env then: sudo systemctl restart ft42bot"
fi
sudo cp ft42bot.service /etc/systemd/system/ft42bot.service
sudo systemctl daemon-reload
sudo systemctl enable ft42bot >/dev/null 2>&1
sudo systemctl restart ft42bot
sleep 2
sudo systemctl --no-pager -l status ft42bot | head -12
REMOTE

echo ">>> done. admin: http://<your-server>:8642/admin (user: admin)"
echo ">>> logs:  ssh -i $PEM $HOST 'journalctl -u ft42bot -f'"
