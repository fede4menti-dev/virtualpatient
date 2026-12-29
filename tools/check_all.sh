#!/usr/bin/env bash
# Run every CI gate locally. Exits non-zero on the first failure.
# DB tests need VP_TEST_ADMIN_URL (see conftest.py).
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
