#!/usr/bin/env bash
# Runs once when the codespace is created: installs the Python and web dependencies.
set -euo pipefail
cd "$(dirname "$0")/.."
python -m pip install --user --quiet "uv==0.11.32"
export PATH="$HOME/.local/bin:$PATH"
uv sync --frozen
(cd apps/web && npx -y pnpm@10.28.0 install --frozen-lockfile)
