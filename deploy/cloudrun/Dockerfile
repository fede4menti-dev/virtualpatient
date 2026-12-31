# Hosted review demo for Google Cloud Run: web app plus API in one container on port 8080.
# Made-up and draft data only; never a clinical deployment (REQ-094).
#
# Cloud Run sets $PORT (8080 by default) and routes to it. VP_PORT is set to the same number
# rather than read from $PORT, because vp_api.hosted_demo refuses to start on an implicit
# setting and that refusal is worth keeping: if the two ever disagree, the container fails to
# start loudly instead of listening where nothing is looking.
#
# The simulation forks four worker processes (vp_api.demo.DEMO_WORKERS), measured here at four
# times the speed of one, so the service is deployed with --cpu 4 and the gen2 execution
# environment, which supports fork. See deploy/cloudrun/deploy.sh.

FROM node:22-alpine AS web
WORKDIR /web
COPY apps/web/package.json apps/web/pnpm-lock.yaml ./
RUN corepack enable && pnpm install --frozen-lockfile
COPY apps/web ./
ENV VITE_HOSTED_DEMO=1
RUN pnpm run build

FROM ghcr.io/astral-sh/uv:0.11 AS uv

FROM python:3.12-slim
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --create-home --uid 1000 user
WORKDIR /app
COPY pyproject.toml uv.lock .python-version ./
COPY packages packages
COPY apps/api apps/api
COPY apps/worker apps/worker
COPY tools tools
RUN uv sync --locked --no-dev --package vp-api
COPY kb kb
COPY --from=web /web/dist /app/web
RUN chown -R user /app
USER user
ARG VP_CODE_COMMIT=unknown
ENV PATH="/app/.venv/bin:$PATH" \
    VP_HOSTED_DEMO=1 VP_PORT=8080 VP_WEB_DIST=/app/web VP_KB_DRAFTS=/app/kb/drafts \
    VP_CODE_COMMIT=${VP_CODE_COMMIT}
EXPOSE 8080
CMD ["vp-hosted-demo"]
