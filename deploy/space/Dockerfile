# Hosted review demo for a PRIVATE Hugging Face Space (Docker SDK): web app + API in one
# container on port 7860. Made-up and draft data only; never a clinical deployment (REQ-094).
# deploy/space/push.sh copies this file to the Space's root as "Dockerfile".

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
# Hugging Face runs the container as uid 1000.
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
ENV PATH="/app/.venv/bin:$PATH" \
    VP_HOSTED_DEMO=1 VP_PORT=7860 VP_WEB_DIST=/app/web VP_KB_DRAFTS=/app/kb/drafts \
    VP_CODE_COMMIT=unknown
EXPOSE 7860
CMD ["vp-hosted-demo"]
