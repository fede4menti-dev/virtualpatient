#!/usr/bin/env bash
# Start the local demo (backend + web app) from ONE Terminal window.
# Usage, from the repo folder:   ./demo.sh
# Ctrl+C stops both. Local only: nothing is reachable from other computers.
set -euo pipefail
cd "$(dirname "$0")"

if [ -f "$HOME/.local/bin/env" ]; then
  # Makes a freshly installed uv visible in this window.
  # shellcheck disable=SC1091
  source "$HOME/.local/bin/env"
fi

for tool in uv npx; do
  if ! command -v "$tool" >/dev/null 2>&1; then
    if [ "$tool" = uv ]; then
      echo "uv is not installed. Install it with:"
      echo "  curl -LsSf https://astral.sh/uv/install.sh | sh"
    else
      echo "Node.js is not installed. Get the LTS installer from https://nodejs.org"
    fi
    echo "Then quit Terminal (Cmd+Q), open it again and run ./demo.sh"
    exit 1
  fi
done

if command -v lsof >/dev/null 2>&1; then
  for port in 8000 5173; do
    if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
      echo "Port $port is already in use, most likely by a demo started earlier:"
      lsof -nP -iTCP:"$port" -sTCP:LISTEN | tail -n +2
      echo
      echo "Go to that Terminal window and press Ctrl+C (or close the window),"
      echo "then run ./demo.sh again."
      exit 1
    fi
  done
fi

echo "Starting the backend (the first run downloads what it needs, a few minutes)..."
uv run vp-api-demo &
API_PID=$!
trap 'kill "$API_PID" 2>/dev/null || true' EXIT INT TERM

for _ in $(seq 1 600); do
  if curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1; then
    break
  fi
  if ! kill -0 "$API_PID" 2>/dev/null; then
    echo "The backend stopped while starting. The lines above say why."
    exit 1
  fi
  sleep 1
done
if ! curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1; then
  echo "The backend did not start within 10 minutes. The lines above say why."
  exit 1
fi
echo "Backend running."

cd apps/web
npx -y pnpm@10.28.0 install
echo
echo "Opening http://localhost:5173 . Keep this window open; Ctrl+C stops everything."
npx -y pnpm@10.28.0 dev --open
