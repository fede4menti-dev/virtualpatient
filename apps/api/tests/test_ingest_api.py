"""Demo import endpoints: stateless, re-import on build, refusals pass through (SPEC §5).

Covers: REQ-070, REQ-091
"""

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.settings import Settings

EXAMPLE = Path(__file__).resolve().parents[2] / "web" / "public" / "examples"
CLIENT = TestClient(
    create_app(
        Settings(oidc_issuer="i", oidc_audience="a", oidc_jwks_url="http://x/jwks", demo_mode=True),
        resolve_key=lambda _t: None,  # type: ignore[arg-type,return-value]
    )
)


def req(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "filename": "made-up-patient.fhir.json",
        "kind": "fhir",
        "content": (EXAMPLE / "made-up-patient.fhir.json").read_text(),
        "reference_date": "2026-12-11",
        "stale_after_days": 365,
    }
    body.update(over)
    return body


def test_example_file_imports_with_a_weight_conflict_and_a_stale_weight() -> None:
    r = CLIENT.post("/api/v1/demo/ingest/import", json=req())
    assert r.status_code == 200, r.text
    j = r.json()
    names = [c["name"] for c in j["candidates"]]
    assert names.count("weight") == 2
    assert [c["name"] for c in j["conflicts"]] == ["weight"]
    stale = [c for c in j["candidates"] if any(i["code"] == "STALE" for i in c["issues"])]
    assert [c["locator"] for c in stale] == ["Observation/weight-2 .valueQuantity"]
    assert "Encounter/enc-1" in j["unread"]
    assert {c["name"] for c in j["candidates"] if c["critical"]} == {
        "sex",
        "birth_date",
        "creatinine",
    }


def test_build_reimports_and_applies_decisions() -> None:
    j = CLIENT.post("/api/v1/demo/ingest/import", json=req()).json()
    old = next(c["id"] for c in j["candidates"] if c["locator"].startswith("Observation/weight-2"))
    ds = [
        {"candidate_id": c["id"], "action": "reject" if c["id"] == old else "accept"}
        for c in j["candidates"]
    ]
    r = CLIENT.post("/api/v1/demo/ingest/build", json=req(decisions=ds))
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["sex"], p["age_years"], p["creatinine_umol_l"], p["weight_kg"]) == (
        "female",
        45,
        72,
        64,
    )
    assert p["allergies"] == ["Penicillin"]
    assert p["medications"] == ["Omeprazole 20 mg capsule"]
    assert "not written to the audit log" in p["audit_note"]
    assert len(p["log"]) == len(ds)


def test_build_refuses_until_the_conflict_is_resolved() -> None:
    j = CLIENT.post("/api/v1/demo/ingest/import", json=req()).json()
    ds = [{"candidate_id": c["id"], "action": "accept"} for c in j["candidates"]]
    r = CLIENT.post("/api/v1/demo/ingest/build", json=req(decisions=ds))
    assert r.status_code == 422
    assert "different values accepted" in r.text


def test_bad_files_and_missing_staleness_are_refused() -> None:
    assert CLIENT.post("/api/v1/demo/ingest/import", json=req(content="{}")).status_code == 422
    body = req()
    del body["stale_after_days"]
    assert CLIENT.post("/api/v1/demo/ingest/import", json=body).status_code == 422
    csv = req(kind="csv", filename="x.csv", content="a,b\n1,2\n")
    r = CLIENT.post("/api/v1/demo/ingest/import", json=csv)
    assert r.status_code == 422
    assert "missing column" in r.text


def test_off_outside_demo_mode() -> None:
    app = create_app(
        Settings(oidc_issuer="i", oidc_audience="a", oidc_jwks_url="http://x/jwks"),
        resolve_key=lambda _t: None,  # type: ignore[arg-type,return-value]
    )
    assert TestClient(app).post("/api/v1/demo/ingest/import", json=req()).status_code in (401, 404)
