#!/usr/bin/env bash
# Run every CI gate locally. Exits non-zero on the first failure.
#
# The 88 database-backed tests SKIP unless VP_TEST_ADMIN_URL is set, and CI does not skip
# them: a draft the database refuses passes everything here and fails there (F-200, twice).
# `source tools/pg_local.sh` starts a throwaway PostgreSQL 16 and sets the variable.
set -euo pipefail
cd "$(dirname "$0")/.."
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run lint-imports
uv run vp-lint-literals
uv run vp-lint-units
uv run vp-placeholders --check
uv run vp-trace --check
uv run vp-lint-web-tokens
uv run vp-lint-e2e-routes
uv run vp-tokens --check
uv run vp-assumptions --check
uv run pytest -q

if [ -z "${VP_TEST_ADMIN_URL:-}" ]; then
  echo
  echo "Note: the database-backed tests were SKIPPED (no VP_TEST_ADMIN_URL)."
  echo "CI runs them. To run them here: source tools/pg_local.sh && uv run pytest -q"
fi
# Distinct wording on purpose: ruff prints "All checks passed!" of its own, so grepping
# for that in this script's output matches ruff and says nothing about the rest.
echo "GATE OK: every check in this script passed."
