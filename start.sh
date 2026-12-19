#!/bin/bash
set -euo pipefail
BASE="${TGETTER_HOME:-$HOME/tgetter}"
cd "$BASE"
mkdir -p "$BASE/data"

if [ -f "$BASE/.env" ]; then
  set -a
  # shellcheck disable=SC1091
  . "$BASE/.env"
  set +a
fi

exec 9>"$BASE/data/tgetter.lock"
if ! flock -n 9; then
  echo "Tgetter já está rodando"
  exit 0
fi

HOST="${TGETTER_HOST:-0.0.0.0}"
PORT="${TGETTER_PORT:-8787}"
exec "$BASE/.venv/bin/python" -m uvicorn app.main:app --host "$HOST" --port "$PORT"
