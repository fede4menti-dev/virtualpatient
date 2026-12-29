#!/usr/bin/env bash
# Start a throwaway PostgreSQL 16 for the database-backed tests, and print the URL to use.
#
# Without a database, 88 tests skip, and a draft the database will refuse passes every
# check (docs/FAULT_LIST.md F-200 reached CI twice that way). This makes running them a
# single command instead of a reason to put it off.
#
#   source tools/pg_local.sh       # starts it and exports VP_TEST_ADMIN_URL
#   uv run pytest -q               # now runs the 88 as well
#   tools/pg_local.sh stop         # when you are finished
#
# The cluster holds nothing worth keeping: it is made fresh, used by tests that create
# their own databases, and thrown away. Nothing real, and no patient data, goes in it. Its
# password is in this file on purpose: it guards a throwaway server on this machine only,
# and it is here so a wrong password fails here the way it would in CI.
set -euo pipefail

PORT="${VP_PG_PORT:-5433}"
DATA="${VP_PG_DATA:-/var/lib/postgresql/vptest}"
BIN=""
for d in /usr/lib/postgresql/16/bin /usr/local/opt/postgresql@16/bin /opt/homebrew/opt/postgresql@16/bin; do
  [ -x "$d/pg_ctl" ] && BIN="$d" && break
done
if [ -z "$BIN" ]; then
  command -v pg_ctl >/dev/null 2>&1 && BIN="$(dirname "$(command -v pg_ctl)")"
fi
if [ -z "$BIN" ]; then
  echo "no PostgreSQL 16 found." >&2
  echo "  macOS:  brew install postgresql@16" >&2
  echo "  Ubuntu: sudo apt-get install -y postgresql-16" >&2
  echo "Without one the 88 database tests skip, which is what CI does not do." >&2
  return 1 2>/dev/null || exit 1
fi

# Run as the postgres user where there is one and we are root: the server refuses to run
# as root, and on a developer's own machine there usually is no postgres user.
AS=""
if [ "$(id -u)" = "0" ] && id postgres >/dev/null 2>&1; then
  AS="postgres"
fi
run() { if [ -n "$AS" ]; then su "$AS" -c "$1"; else bash -c "$1"; fi; }

case "${1:-start}" in
  stop)
    run "$BIN/pg_ctl -D $DATA stop" >/dev/null 2>&1 || true
    echo "stopped."
    exit 0
    ;;
  start) ;;
  *) echo "usage: tools/pg_local.sh [start|stop]" >&2; exit 2 ;;
esac

if ! run "$BIN/pg_ctl -D $DATA status" >/dev/null 2>&1; then
  if [ ! -s "$DATA/PG_VERSION" ]; then
    rm -rf "${DATA:?}"
    mkdir -p "$DATA"
    [ -n "$AS" ] && chown "$AS:$AS" "$DATA"
    # A password, and scram over TCP, because CI's server has one. With trust auth a URL
    # whose password is wrong connects anyway, so a test that mangles the password passes
    # here and fails there, which is how M-58 happened.
    printf 'vppassword' > "$DATA.pw"
    [ -n "$AS" ] && chown "$AS:$AS" "$DATA.pw"
    run "$BIN/initdb -D $DATA -U vptest --auth-local=trust --auth-host=scram-sha-256 --pwfile=$DATA.pw" >/dev/null
    rm -f "$DATA.pw"
  fi
  run "$BIN/pg_ctl -D $DATA -o '-p $PORT -k /tmp' -l $DATA/log start" >/dev/null
  sleep 2
fi

# Over TCP, so the password is really checked, as it is in CI.
URL="postgresql+psycopg://vptest:vppassword@127.0.0.1:$PORT/postgres"
export VP_TEST_ADMIN_URL="$URL"
export VP_REQUIRE_DB=1
echo "VP_TEST_ADMIN_URL=$URL"
echo "(VP_REQUIRE_DB=1 as well, so a missing database fails instead of skipping.)"
