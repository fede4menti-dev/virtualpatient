#!/usr/bin/env bash
# Start the full development stack: database, login server, API and web app.
#   tools/dev-up.sh          start (builds images the first time; takes a few minutes)
#   tools/dev-up.sh down     stop (data is kept)
set -euo pipefail
cd "$(dirname "$0")/.."
COMPOSE=(docker compose -f docker-compose.dev.yml)
if [ "${1:-}" = "down" ]; then
  "${COMPOSE[@]}" down
  exit 0
fi
tools/dev-env.sh
"${COMPOSE[@]}" up -d --build --wait
pw=$(grep '^VP_DEV_USER_PASSWORD=' .env | cut -d= -f2)
cat <<MSG

VirtualPatient is running (development only, research use only).
  App:    http://localhost:8081
  Login:  alice (curator), bob (verifier), carol (clinician), dana (admin)
          password: $pw
Stop it with: tools/dev-up.sh down
MSG
