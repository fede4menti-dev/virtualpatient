"""Demo import endpoints: stateless, re-import on build, refusals pass through (SPEC §5).

Covers: REQ-070, REQ-091
"""

import base64
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from vp_api import ingest_api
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


def test_pdf_import_returns_boxes_and_page_images_and_builds() -> None:
    pdf = (EXAMPLE / "made-up-lab-report.pdf").read_bytes()
    body = req(
        kind="pdf", filename="made-up-lab-report.pdf", content=base64.b64encode(pdf).decode()
    )
    r = CLIENT.post("/api/v1/demo/ingest/import", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert [p["number"] for p in out["pages"]] == [1]
    assert out["pages"][0]["image"].startswith("data:image/png;base64,")
    cr = [c for c in out["candidates"] if c["name"] == "creatinine"]
    assert all(c["box"] and c["box"]["page"] == 1 for c in cr)
    assert all(c["extraction"] == "text" and c["confidence"] < 1 for c in cr)
    decisions = [
        {"candidate_id": c["id"], "action": "reject"} for c in out["candidates"] if c["critical"]
    ]
    built = CLIENT.post("/api/v1/demo/ingest/build", json={**body, "decisions": decisions})
    assert built.status_code == 200, built.text


def test_pdf_refusals() -> None:
    url = "/api/v1/demo/ingest/import"
    bad64 = req(kind="pdf", filename="x.pdf", content="not base64!!")
    assert CLIENT.post(url, json=bad64).status_code == 422
    notpdf = req(kind="pdf", filename="x.pdf", content=base64.b64encode(b"hello").decode())
    r = CLIENT.post(url, json=notpdf)
    assert r.status_code == 422
    assert "not a PDF" in r.text


def test_a_file_with_more_values_than_anyone_can_review_is_refused() -> None:
    """20,000 observations built a page nobody could finish reviewing.

    It rendered a two-million-pixel page where one click took thirteen seconds
    (docs/FAULT_LIST.md F-070), so the file is refused instead, in words that say
    what to do.

    Covers: REQ-104
    """
    entries = [
        {
            "resource": {
                "resourceType": "Observation",
                "id": f"o{i}",
                "status": "final",
                "code": {"coding": [{"system": "http://loinc.org", "code": "2160-0"}]},
                "effectiveDateTime": "2026-11-01",
                "valueQuantity": {"value": 72, "unit": "umol/L"},
            }
        }
        for i in range(ingest_api.MAX_CANDIDATES + 1)
    ]
    body = {
        "filename": "many.fhir.json",
        "kind": "fhir",
        "content": json.dumps({"resourceType": "Bundle", "type": "collection", "entry": entries}),
        "reference_date": "2026-12-01",
        "stale_after_days": 365,
    }
    r = CLIENT.post("/api/v1/demo/ingest/import", json=body)
    assert r.status_code == 422
    said = r.json()["detail"]
    assert f"{ingest_api.MAX_CANDIDATES} at a time" in said
    assert "Split the file" in said
    # The same guard protects the build path, so a client cannot walk around it.
    r2 = CLIENT.post("/api/v1/demo/ingest/build", json={**body, "decisions": []})
    assert r2.status_code == 422
