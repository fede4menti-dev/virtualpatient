"""The development stack keeps patient data inside: no internet route from the database or API.

Covers: REQ-091
"""

from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]


def compose() -> dict[str, Any]:
    data = yaml.safe_load((ROOT / "docker-compose.dev.yml").read_text(encoding="utf-8"))
    assert isinstance(data, dict)
    return data


def test_backend_network_is_internal() -> None:
    assert compose()["networks"]["backend"]["internal"] is True


def test_database_and_api_only_on_internal_network() -> None:
    services = compose()["services"]
    for name in ("postgres", "api", "migrate"):
        assert services[name]["networks"] == ["backend"], name
        assert "ports" not in services[name], f"{name} must not publish ports"


def test_published_ports_are_local_only() -> None:
    for name, svc in compose()["services"].items():
        for port in svc.get("ports", []):
            where = f"{name} publishes {port} beyond this computer"
            assert str(port).startswith("127.0.0.1:"), where


def test_no_password_in_the_file() -> None:
    text = (ROOT / "docker-compose.dev.yml").read_text(encoding="utf-8")
    for line in text.splitlines():
        if "PASSWORD" in line and ":" in line:
            value = line.split(":", 1)[1]
            assert "${" in value, f"literal secret in compose: {line.strip()}"
