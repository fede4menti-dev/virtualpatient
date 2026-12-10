#!/usr/bin/env bash
# Runs every time the codespace starts: launches the demo backend and the web app in the
# background, logging to /tmp. The web app opens in a browser tab through GitHub's private
# port forwarding. Demo mode only: no patient data, no login, grade D results.
set -euo pipefail
cd "$(dirname "$0")/.."
export PATH="$HOME/.local/bin:$PATH"
if ! curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1; then
  setsid nohup uv run vp-api-demo >/tmp/vp-api.log 2>&1 < /dev/null &
fi
if ! curl -fsS http://127.0.0.1:5173/ >/dev/null 2>&1; then
  (cd apps/web && setsid nohup npx -y pnpm@10.28.0 dev --port 5173 --strictPort \
    >/tmp/vp-web.log 2>&1 < /dev/null &)
fi
for _ in $(seq 1 180); do
  if curl -fsS http://127.0.0.1:8000/health >/dev/null 2>&1 \
    && curl -fsS http://127.0.0.1:5173/ >/dev/null 2>&1; then
    echo "VirtualPatient demo is running on port 5173 (Ports tab)."
    exit 0
  fi
  sleep 1
done
echo "The demo did not start. See /tmp/vp-api.log and /tmp/vp-web.log"
exit 1
