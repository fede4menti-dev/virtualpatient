"""Evidence Library endpoints (P0-18).

Draft store: demo mode, no login. Database store: login and permissions, two-person rule from
the database surfaces as 409. Database tests use fixture records (arbitrary values).

Covers: REQ-084, REQ-021, REQ-090
"""

import json
import time
import uuid
from pathlib import Path
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from vp_api import create_app
from vp_api.settings import Settings
from vp_db.testing import add_record, seed_source

REPO = Path(__file__).resolve().parents[3]
BUNDLES = tuple(str(p) for p in sorted((REPO / "kb" / "drafts").glob("*.json")))
ISS = "https://idp.test/realms/vp"
AUD = "vp-api"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def settings(**over: Any) -> Settings:
    base: dict[str, Any] = {
        "oidc_issuer": ISS,
        "oidc_audience": AUD,
        "oidc_jwks_url": "https://idp.test/jwks",
    }
    base.update(over)
    return Settings(**base)


def token(username: str, roles: list[str]) -> dict[str, str]:
    now = int(time.time())
    claims = {
        "iss": ISS,
        "aud": AUD,
        "sub": f"sub-{username}",
        "iat": now,
        "exp": now + 300,
        "preferred_username": username,
        "realm_access": {"roles": roles},
    }
    return {"Authorization": f"Bearer {jwt.encode(claims, KEY, algorithm='RS256')}"}


# ---------------------------------------------------------------- draft store (demo)


@pytest.fixture
def demo() -> TestClient:
    s = settings(demo_mode=True, evidence_bundles=BUNDLES)
    return TestClient(create_app(s, resolve_key=lambda _t: KEY.public_key()))


def test_demo_lists_drafts_without_login(demo: TestClient) -> None:
    r = demo.get("/api/v1/evidence/records")
    assert r.status_code == 200
    body = r.json()
    assert body["store"] == "draft"
    assert body["can_verify"] is False
    assert "unverified" in body["notice"]
    # total counts every draft record; one page holds at most the default limit (100).
    expected = sum(len(json.loads(Path(b).read_text())["records"]) for b in BUNDLES)
    assert body["total"] == expected
    assert len(body["items"]) == min(expected, 100)
    assert {i["status"] for i in body["items"]} == {"unverified"}


def test_demo_paging_reaches_every_record_once(demo: TestClient) -> None:
    seen: list[str] = []
    total = demo.get("/api/v1/evidence/records").json()["total"]
    for offset in range(0, total, 37):
        r = demo.get("/api/v1/evidence/records", params={"limit": 37, "offset": offset})
        assert r.status_code == 200
        seen += [i["id"] for i in r.json()["items"]]
    assert len(seen) == total
    assert len(set(seen)) == total


def test_demo_filters_and_detail(demo: TestClient) -> None:
    r = demo.get("/api/v1/evidence/records", params={"q": "cyp2d6_phenotype"})
    names = sorted(i["name"] for i in r.json()["items"])
    assert names == ["nm_lower", "um_lower"]
    item = demo.get("/api/v1/evidence/records/draft:pgx_cyp2d6:cyp2d6_phenotype.um_lower")
    assert item.status_code == 200
    assert item.json()["source"]["identifier"] == "10.1111/cts.12692"
    assert demo.get("/api/v1/evidence/records/draft:x:y.z").status_code == 404


def test_demo_has_no_actions(demo: TestClient) -> None:
    r = demo.post(
        "/api/v1/evidence/records/draft:pgx_cyp2d6:cyp2d6_phenotype.um_lower/actions",
        json={"action": "verify"},
    )
    assert r.status_code in (404, 405)


def test_bad_query_values_rejected(demo: TestClient) -> None:
    assert demo.get("/api/v1/evidence/records", params={"status": "maybe"}).status_code == 422
    assert demo.get("/api/v1/evidence/records", params={"limit": 0}).status_code == 422


def test_no_evidence_routes_outside_demo_without_database() -> None:
    c = TestClient(create_app(settings(evidence_bundles=BUNDLES)))
    assert c.get("/api/v1/evidence/records").status_code == 404


# ---------------------------------------------------------------- database store


@pytest.fixture
def db(engine: Engine, db_url: str) -> tuple[TestClient, Engine]:
    app = create_app(
        settings(database_url=db_url),
        resolve_key=lambda _t: KEY.public_key(),
        evidence_include_fixtures=True,
    )
    return TestClient(app), engine


def _seed(engine: Engine, extracted_by: str = "alice") -> str:
    with engine.begin() as c:
        rid = add_record(c, seed_source(c), extracted_by=extracted_by, dosing_critical=True)
    return f"{rid}@1"


def test_db_read_needs_login_and_permission(db: tuple[TestClient, Engine]) -> None:
    client, engine = db
    _seed(engine)
    assert client.get("/api/v1/evidence/records").status_code == 401
    r = client.get("/api/v1/evidence/records", headers=token("carol", ["clinician"]))
    assert r.status_code == 200
    body = r.json()
    assert (body["store"], body["total"], body["can_verify"]) == ("database", 1, False)
    r2 = client.get("/api/v1/evidence/records", headers=token("vic", ["verifier"]))
    assert r2.json()["can_verify"] is True


def test_db_action_needs_verify_permission(db: tuple[TestClient, Engine]) -> None:
    client, engine = db
    rid = _seed(engine)
    r = client.post(
        f"/api/v1/evidence/records/{rid}/actions",
        json={"action": "verify"},
        headers=token("carol", ["clinician", "curator"]),
    )
    assert r.status_code == 403


def test_db_two_person_rule_is_409(db: tuple[TestClient, Engine]) -> None:
    client, engine = db
    rid = _seed(engine, extracted_by="alice")
    r = client.post(
        f"/api/v1/evidence/records/{rid}/actions",
        json={"action": "verify"},
        headers=token("alice", ["verifier"]),
    )
    assert r.status_code == 409
    assert "two-person rule" in r.json()["detail"]
    ok = client.post(
        f"/api/v1/evidence/records/{rid}/actions",
        json={"action": "verify"},
        headers=token("bob", ["verifier"]),
    )
    assert ok.status_code == 200
    assert ok.json()["status"] == "verified"


def test_db_actor_comes_from_token_not_body(db: tuple[TestClient, Engine]) -> None:
    client, engine = db
    rid = _seed(engine, extracted_by="alice")
    r = client.post(
        f"/api/v1/evidence/records/{rid}/actions",
        json={"action": "verify", "actor": "bob"},
        headers=token("alice", ["verifier"]),
    )
    assert r.status_code == 422  # unknown field refused; the actor is never taken from the body


def test_db_unknown_record_404(db: tuple[TestClient, Engine]) -> None:
    client, _ = db
    h = token("bob", ["verifier"])
    assert client.get(f"/api/v1/evidence/records/{uuid.uuid4()}@1", headers=h).status_code == 404
    r = client.post(
        f"/api/v1/evidence/records/{uuid.uuid4()}@1/actions", json={"action": "verify"}, headers=h
    )
    assert r.status_code == 404
