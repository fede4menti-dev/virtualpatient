"""Hosted demo (one container: API plus the built web app), for a private Hugging Face Space.

Runs the same demo-mode app as ``vp-api-demo`` (made-up and draft data, no login, grade D),
but listens on all interfaces and also serves the built web app from one origin. It refuses
to start unless every setting is given explicitly, so it cannot be started by accident:

    VP_HOSTED_DEMO=1        opt-in; any other value refuses
    VP_PORT=7860            port to listen on
    VP_WEB_DIST=/app/web    folder holding the built web app (index.html)
    VP_KB_DRAFTS=/app/kb/drafts

Access control comes from the host (a private Space); the app itself has no login in demo
mode. Never point this at real patient data, and never use it as a clinical deployment.
"""

import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse

from vp_api.app import create_app
from vp_api.demo_server import demo_settings

ALL_INTERFACES = "0.0.0.0"  # noqa: S104 - the container's only job is to serve this port
NOT_SPA = ("api/", "health", "docs", "openapi.json", "redoc")


class HostedDemoConfigError(RuntimeError):
    pass


def _env(name: str) -> str:
    value = os.environ.get(name, "")
    if value == "":
        raise HostedDemoConfigError(f"{name} must be set (see vp_api.hosted_demo)")
    return value


def add_web_app(app: FastAPI, dist: Path) -> None:
    """Serve files from ``dist``; any other non-API path gets index.html (client routing)."""
    root = dist.resolve()
    index = root / "index.html"
    if not index.is_file():
        raise HostedDemoConfigError(f"no index.html in {root}: build the web app first")

    @app.get("/{path:path}", include_in_schema=False)
    def web(path: str) -> FileResponse:
        if path.startswith(NOT_SPA):
            raise HTTPException(404, "Not Found")
        target = (root / path).resolve()
        if path and target.is_relative_to(root) and target.is_file():
            return FileResponse(target)
        return FileResponse(index)


def build_app() -> FastAPI:
    if os.environ.get("VP_HOSTED_DEMO") != "1":
        raise HostedDemoConfigError("VP_HOSTED_DEMO=1 is required to start the hosted demo")
    app = create_app(demo_settings(Path(_env("VP_KB_DRAFTS"))))
    add_web_app(app, Path(_env("VP_WEB_DIST")))
    return app


def main() -> None:
    app = build_app()
    uvicorn.run(app, host=ALL_INTERFACES, port=int(_env("VP_PORT")))
