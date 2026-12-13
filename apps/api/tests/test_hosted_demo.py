"""Hosted demo container entry point: opt-in only, serves the web app and the API together.

Covers: REQ-094, REQ-001
"""

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from vp_api.demo_server import REPO_ROOT
from vp_api.hosted_demo import HostedDemoConfigError, build_app

KB = str(REPO_ROOT / "kb" / "drafts")


@pytest.fixture
def dist(tmp_path: Path) -> Path:
    (tmp_path / "assets").mkdir()
    (tmp_path / "index.html").write_text("<html>app</html>")
    (tmp_path / "assets" / "a.js").write_text("js")
    (tmp_path.parent / "secret.txt").write_text("no")
    return tmp_path


def _env(mp: pytest.MonkeyPatch, dist: Path, opt_in: str = "1") -> None:
    mp.setenv("VP_HOSTED_DEMO", opt_in)
    mp.setenv("VP_KB_DRAFTS", KB)
    mp.setenv("VP_WEB_DIST", str(dist))


def test_refuses_without_explicit_opt_in(monkeypatch: pytest.MonkeyPatch, dist: Path) -> None:
    _env(monkeypatch, dist, opt_in="yes")
    with pytest.raises(HostedDemoConfigError, match="VP_HOSTED_DEMO=1"):
        build_app()
    monkeypatch.delenv("VP_HOSTED_DEMO")
    with pytest.raises(HostedDemoConfigError):
        build_app()


def test_refuses_missing_settings_and_missing_build(
    monkeypatch: pytest.MonkeyPatch, dist: Path, tmp_path: Path
) -> None:
    _env(monkeypatch, dist)
    monkeypatch.delenv("VP_WEB_DIST")
    with pytest.raises(HostedDemoConfigError, match="VP_WEB_DIST"):
        build_app()
    empty = tmp_path / "empty"
    empty.mkdir()
    monkeypatch.setenv("VP_WEB_DIST", str(empty))
    with pytest.raises(HostedDemoConfigError, match=r"index\.html"):
        build_app()


def test_serves_web_app_api_and_client_routes(monkeypatch: pytest.MonkeyPatch, dist: Path) -> None:
    _env(monkeypatch, dist)
    c = TestClient(build_app())
    assert c.get("/").text == "<html>app</html>"
    assert c.get("/simulate").text == "<html>app</html>"
    assert c.get("/assets/a.js").text == "js"
    assert c.get("/health").json()["status"] == "ok"
    assert c.get("/api/v1/demo/hla/drugs").status_code == 200
    assert c.get("/api/v1/no-such-endpoint").status_code == 404
    assert c.get("/api/v1/no-such-endpoint").headers["content-type"].startswith("application/json")


def test_does_not_serve_files_outside_the_build(
    monkeypatch: pytest.MonkeyPatch, dist: Path
) -> None:
    _env(monkeypatch, dist)
    c = TestClient(build_app())
    for path in ("/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"):
        assert c.get(path).text != "no"
