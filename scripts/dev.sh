#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

docker start health_id_db >/dev/null
"$ROOT/.venv/bin/alembic" upgrade head

"$ROOT/.venv/bin/uvicorn" app.main:app --reload --reload-dir app --port 8000 &
API_PID=$!

npm --prefix "$ROOT/frontend" run dev &
WEB_PID=$!

trap 'kill $API_PID $WEB_PID 2>/dev/null || true' EXIT INT TERM
wait
