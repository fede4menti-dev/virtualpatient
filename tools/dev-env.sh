#!/usr/bin/env bash
# Create .env for the development stack with fresh random passwords (only if it is missing).
# .env is git-ignored: these passwords stay on this computer.
set -euo pipefail
cd "$(dirname "$0")/.."
if [ -f .env ]; then
  echo ".env already exists; leaving it as it is."
  exit 0
fi
rand() { LC_ALL=C tr -dc 'A-Za-z0-9' </dev/urandom | head -c 24; }
umask 077
cat > .env <<ENV
# Development only. Generated $(date -u +%Y-%m-%dT%H:%M:%SZ). Never commit this file.
VP_DEV_DB_PASSWORD=$(rand)
VP_DEV_KC_ADMIN_PASSWORD=$(rand)
VP_DEV_USER_PASSWORD=$(rand)
ENV
echo "Wrote .env. Test users alice, bob, carol and dana share the password in VP_DEV_USER_PASSWORD."
