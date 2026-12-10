"""Auth and RBAC tests (P0-14). Uses a locally generated key instead of a live Keycloak.

Covers: REQ-090
"""

import time
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from vp_api import DISCLAIMER, create_app
from vp_api.auth import ROLE_PERMISSIONS, Permission, Role
from vp_api.settings import Settings

ISS = "https://idp.test/realms/vp"
AUD = "vp-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
SETTINGS = Settings(oidc_issuer=ISS, oidc_audience=AUD, oidc_jwks_url="https://idp.test/jwks")


@pytest.fixture
def client() -> TestClient:
    return TestClient(create_app(SETTINGS, resolve_key=lambda _t: KEY.public_key()))


def token(roles: list[str], *, key: Any = KEY, alg: str = "RS256", **over: Any) -> str:
    now = int(time.time())
    claims: dict[str, Any] = {
        "iss": ISS,
        "aud": AUD,
        "sub": "user-1",
        "iat": now,
        "exp": now + 300,
        "preferred_username": "alice",
        "realm_access": {"roles": roles},
    }
    claims.update(over)
    claims = {k: v for k, v in claims.items() if v is not None}
    return jwt.encode(claims, key, algorithm=alg)


def get(client: TestClient, path: str, tok: str | None) -> Any:
    headers = {"Authorization": f"Bearer {tok}"} if tok else {}
    return client.get(path, headers=headers)


def test_health_is_public_and_carries_disclaimer(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["disclaimer"] == DISCLAIMER


def test_missing_token_401(client: TestClient) -> None:
    assert get(client, "/api/v1/me", None).status_code == 401


def test_valid_token(client: TestClient) -> None:
    r = get(client, "/api/v1/me", token(["clinician", "not-a-role"]))
    assert r.status_code == 200
    body = r.json()
    assert body["roles"] == ["clinician"]  # unknown roles ignored, not mapped
    assert "simulation.run" in body["permissions"]


@pytest.mark.parametrize(
    "bad",
    [
        {"key": OTHER_KEY},
        {"exp": int(time.time()) - 10},
        {"iss": "https://evil.test"},
        {"aud": "other-api"},
        {"sub": None},
        {"exp": None},
    ],
)
def test_bad_tokens_401(client: TestClient, bad: dict[str, Any]) -> None:
    assert get(client, "/api/v1/me", token(["clinician"], **bad)).status_code == 401


def test_hmac_and_none_algorithms_refused(client: TestClient) -> None:
    hs = jwt.encode(
        {"iss": ISS, "aud": AUD, "sub": "x", "iat": 0, "exp": 2**40}, "secret", algorithm="HS256"
    )
    none = jwt.encode(
        {"iss": ISS, "aud": AUD, "sub": "x", "iat": 0, "exp": 2**40}, None, algorithm="none"
    )
    assert get(client, "/api/v1/me", hs).status_code == 401
    assert get(client, "/api/v1/me", none).status_code == 401


def test_rbac_forbidden_and_allowed(client: TestClient) -> None:
    assert get(client, "/api/v1/audit/ping", token(["clinician"])).status_code == 403
    assert get(client, "/api/v1/audit/ping", token(["admin"])).status_code == 200


def test_every_permission_granted_by_some_role() -> None:
    granted = set().union(*ROLE_PERMISSIONS.values())
    assert granted == set(Permission)
    assert set(ROLE_PERMISSIONS) == set(Role)


def test_admin_has_no_clinical_or_evidence_edit_rights() -> None:
    admin = ROLE_PERMISSIONS[Role.ADMIN]
    assert Permission.SIMULATION_RUN not in admin
    assert Permission.EVIDENCE_WRITE not in admin
    assert Permission.EVIDENCE_VERIFY not in admin


def test_settings_require_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for k in ("VP_OIDC_ISSUER", "VP_OIDC_AUDIENCE", "VP_OIDC_JWKS_URL"):
        monkeypatch.delenv(k, raising=False)
    with pytest.raises(RuntimeError, match="missing required"):
        Settings.from_env()
