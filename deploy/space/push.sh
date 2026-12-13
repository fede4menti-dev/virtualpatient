#!/usr/bin/env bash
# Publish the COMMITTED code to a private Hugging Face Space (hosted review demo, REQ-094).
#
#   deploy/space/push.sh <hf-user>/<space-name>
#
# Pushes a one-commit snapshot (no history) holding only what the container needs: the
# Python workspace, the web app, the KB drafts and the licence. Docs, studies and SPEC stay out.
# Auth: HF_TOKEN in the environment (a Hugging Face token with write access), or your saved
# git credentials for huggingface.co. The Space must already exist and be PRIVATE.
set -euo pipefail
SPACE="${1:?usage: deploy/space/push.sh <hf-user>/<space-name>}"
ROOT="$(git -C "$(dirname "$0")" rev-parse --show-toplevel)"
cd "$ROOT"

if [ -n "$(git status --porcelain)" ]; then
  echo "Uncommitted changes: commit them first (only committed code is published)." >&2
  exit 1
fi
COMMIT="$(git rev-parse HEAD)"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

git archive "$COMMIT" pyproject.toml uv.lock .python-version LICENSE packages apps tools kb \
  | tar -x -C "$WORK"
cp deploy/space/README.md "$WORK/README.md"
sed "s/VP_CODE_COMMIT=unknown/VP_CODE_COMMIT=$COMMIT/" deploy/space/Dockerfile > "$WORK/Dockerfile"

AUTH=()
if [ -n "${HF_TOKEN:-}" ]; then
  # Hugging Face git accepts the token as the password of HTTP basic auth (any user name).
  BASIC="$(printf 'hf:%s' "$HF_TOKEN" | base64 | tr -d '\n')"
  AUTH=(-c "http.extraHeader=Authorization: Basic $BASIC")
fi
cd "$WORK"
git init -q -b main
git add -A
git -c user.name=virtualpatient-deploy -c user.email=deploy@invalid \
  commit -q -m "Snapshot of $COMMIT"
git ${AUTH[@]+"${AUTH[@]}"} push -q --force "https://huggingface.co/spaces/$SPACE" main
echo "Pushed $COMMIT to https://huggingface.co/spaces/$SPACE (it rebuilds in a few minutes)."
