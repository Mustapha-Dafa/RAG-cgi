#!/usr/bin/env bash
# Start both servers for local development (Linux / macOS / Git Bash).
#
#   ./scripts/dev.sh                 API on 8000, front end on 5173
#   API_PORT=8010 ./scripts/dev.sh   another port (the proxy follows)
#   API_ONLY=1 ./scripts/dev.sh      API alone
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

API_PORT="${API_PORT:-8000}"
WEB_PORT="${WEB_PORT:-5173}"
CONFIG="${CONFIG:-config/retrieval.yaml}"
PYTHON="${PYTHON:-}"
if [ -z "$PYTHON" ]; then
  if [ -x ".venv/Scripts/python.exe" ]; then PYTHON=".venv/Scripts/python.exe"
  elif [ -x ".venv/bin/python" ]; then PYTHON=".venv/bin/python"
  else PYTHON="python3"; fi
fi

echo "API      : http://127.0.0.1:${API_PORT}/api/health"
echo "Docs     : http://127.0.0.1:${API_PORT}/api/docs"
[ "${API_ONLY:-0}" = "1" ] || echo "Front end: http://127.0.0.1:${WEB_PORT}"
echo

if [ "${API_ONLY:-0}" = "1" ]; then
  exec "$PYTHON" app/backend/main.py --config "$CONFIG" --port "$API_PORT"
fi

"$PYTHON" app/backend/main.py --config "$CONFIG" --port "$API_PORT" &
API_PID=$!
cleanup() { echo; echo "Stopping the API (pid ${API_PID})…"; kill "$API_PID" 2>/dev/null || true; }
trap cleanup EXIT INT TERM

cd app/frontend
[ -d node_modules ] || { echo "Installing front-end dependencies (first run)…"; npm install; }
VITE_API_TARGET="http://127.0.0.1:${API_PORT}" npm run dev -- --port "$WEB_PORT"
