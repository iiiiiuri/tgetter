#!/bin/bash
set -euo pipefail

BASE="${TGETTER_HOME:-$HOME/tgetter}"
cd "$BASE"
chmod +x "$BASE/start.sh"

if ! python3 -c 'import venv' 2>/dev/null; then
  echo "módulo venv indisponível"
  exit 1
fi

if [ ! -x "$BASE/.venv/bin/python" ]; then
  python3 -m venv --without-pip "$BASE/.venv"
fi
if ! "$BASE/.venv/bin/python" -m pip --version >/dev/null 2>&1; then
  curl -fsSL https://bootstrap.pypa.io/get-pip.py | "$BASE/.venv/bin/python"
fi
"$BASE/.venv/bin/python" -m pip install --upgrade pip
"$BASE/.venv/bin/python" -m pip install -r "$BASE/requirements.txt"

mkdir -p "$BASE/data" "$HOME/.config/systemd/user"

if [ ! -f "$BASE/.env" ]; then
  cat > "$BASE/.env" <<'EOF'
TGETTER_HOST=0.0.0.0
TGETTER_PORT=8787
QBIT_HOST=http://127.0.0.1:8080
QBIT_USERNAME=admin
QBIT_PASSWORD=
EOF
  chmod 600 "$BASE/.env"
fi

MEDIA_ROOT="${TGETTER_MEDIA_ROOT:-$HOME/Downloads/torrents}"

if [ -f "$BASE/data/settings.json" ]; then
  echo "mantendo settings.json existente"
else
cat > "$BASE/data/settings.json" <<EOF
{
  "qbit": {
    "host": "http://127.0.0.1:8080",
    "username": "admin",
    "password": ""
  },
  "folders": [
    {"label": "Filmes", "path": "$MEDIA_ROOT/Filmes"},
    {"label": "Séries", "path": "$MEDIA_ROOT/Séries"}
  ],
  "defaults": {
    "save_path": "$MEDIA_ROOT/Filmes",
    "category": "",
    "paused": false,
    "content_layout": "Original",
    "hide_xxx": true,
    "hide_unsafe": true,
    "search_type": "80%",
    "hdd_mode": true,
    "sequential": true,
    "ssd_staging": false,
    "ssd_temp_path": "/config/incomplete",
    "ssd_temp_host_path": "",
    "ssd_budget_gb": 10
  }
}
EOF
fi

install -m 644 "$BASE/deploy/tgetter.service" "$HOME/.config/systemd/user/tgetter.service"
systemctl --user daemon-reload
systemctl --user enable tgetter.service
systemctl --user restart tgetter.service

EXISTING="$(crontab -l 2>/dev/null || true)"
{
  printf '%s\n' "$EXISTING" | grep -v 'tgetter/start.sh' || true
  echo "@reboot sleep 20; $BASE/start.sh"
  echo "* * * * * $BASE/start.sh"
} | crontab -
echo "crontab do Tgetter ok"

sleep 1
systemctl --user --no-pager --full status tgetter.service || true
ss -tln | grep 8787 || true
echo "Tgetter no ar em http://$(hostname -I | awk '{print $1}'):8787"
