"""Saved patients and runs through the API (database deployments, login required).

Patient inputs here are made-up test values, not a real person.

Covers: REQ-096, REQ-014, REQ-090
"""

import json
import time
from pathlib import Path
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from vp_api import create_app
from vp_api.demo_server import demo_settings
from vp_api.settings import Settings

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
        "exp": now + 3600,
        "preferred_username": username,
        "realm_access": {"roles": roles},
    }
    return {"Authorization": f"Bearer {jwt.encode(claims, KEY, algorithm='RS256')}"}


DRAFTS = Path(__file__).resolve().parents[3] / "kb" / "drafts"
URL = "/api/v1/patients"
DOC = token("dr_a", ["clinician"])
PHARM = token("ph_b", ["pharmacist"])
CURATOR = token("cu_c", ["curator"])


def q(v: float, u: str) -> dict[str, object]:
    return {"value": v, "unit": u}


def inputs(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "sex": "female",
        "age": q(30, "year"),
        "creatinine": q(70, "umol/L"),
        "exclusions": [],
        "confirmed_none": True,
    }
    body.update(over)
    return body


REGIMEN = {"drug": "midazolam", "route": "iv_bolus", "dose": q(1, "mg"), "number_of_doses": 1}


def client(db_url: str, *, engine_bundles: bool = True) -> TestClient:
    bundles: dict[str, Any] = (
        {
            "draft_bundle": str(DRAFTS / "patient_equations.json"),
            "physiology_bundle": str(DRAFTS / "physiology_adult_reference.json"),
            "drug_bundle": str(DRAFTS / "drug_midazolam.json"),
        }
        if engine_bundles
        else {}
    )
    s = settings(database_url=db_url, **bundles)
    return TestClient(create_app(s, resolve_key=lambda _t: KEY.public_key()))


@pytest.fixture
def migrated(engine: Engine, db_url: str) -> str:
    """A fresh database at the latest migration; its URL."""
    del engine
    return db_url


def create(c: TestClient, label: str = "Bed 4 test", **over: Any) -> dict[str, Any]:
    r = c.post(URL, json={"label": label, "inputs": inputs(**over)}, headers=DOC)
    assert r.status_code == 201, r.text
    body: dict[str, Any] = r.json()
    return body


def audit_rows(engine: Engine, prefix: str) -> list[dict[str, Any]]:
    with engine.begin() as c:
        rows = c.execute(
            text(
                "SELECT actor, actor_role, action, object_type, object_id, payload"
                " FROM audit.log WHERE action LIKE :p ORDER BY seq"
            ),
            {"p": prefix + "%"},
        ).mappings()
        return [dict(r) for r in rows]


# ---------------------------------------------------------------- access


def test_login_and_permission_required(migrated: str) -> None:
    c = client(migrated, engine_bundles=False)
    body = {"label": "Bed 4 test", "inputs": inputs()}
    assert c.get(URL).status_code == 401
    assert c.post(URL, json=body).status_code == 401
    # A curator edits evidence; it has no patient permissions.
    assert c.get(URL, headers=CURATOR).status_code == 403
    assert c.post(URL, json=body, headers=CURATOR).status_code == 403
    assert c.get(URL, headers=PHARM).status_code == 200


def test_not_served_without_a_database() -> None:
    # The hosted demo runs these settings: it must not be able to store patients (H-022).
    c = TestClient(create_app(demo_settings(DRAFTS), resolve_key=lambda _t: KEY.public_key()))
    assert c.get(URL, headers=DOC).status_code == 404
    assert c.post(URL, json={"label": "x", "inputs": inputs()}, headers=DOC).status_code == 404


# ---------------------------------------------------------------- patients and versions


def test_create_list_and_read(migrated: str, engine: Engine) -> None:
    c = client(migrated, engine_bundles=False)
    made = create(c)
    assert made["label"] == "Bed 4 test"
    assert made["created_by"] == "dr_a"
    assert [v["version"] for v in made["versions"]] == [1]
    assert made["versions"][0]["inputs"]["creatinine"]["value"] == 70
    listed = c.get(URL, headers=PHARM).json()
    assert [p["patient_id"] for p in listed] == [made["patient_id"]]
    assert listed[0]["latest_version"] == 1
    assert listed[0]["runs"] == 0
    got = c.get(f"{URL}/{made['patient_id']}", headers=PHARM).json()
    assert got == made
    (row,) = audit_rows(engine, "patient.")
    assert row["action"] == "patient.create"
    assert row["actor"] == "dr_a"
    assert row["actor_role"] == "clinician"
    assert row["object_id"] == made["patient_id"]
    # Ids and hashes only: the clinical inputs never go into the audit log.
    assert set(row["payload"]) == {"version", "inputs_hash"}
    assert "creatinine" not in json.dumps(row["payload"])


@pytest.mark.parametrize(
    "label",
    [
        "943 476 5919",  # NHS-number shaped
        "MRN 1234567",
        "seen 03/04/2025",
        "a.person@example.org",
        "   ",
        "x" * 41,
    ],
)
def test_labels_that_look_like_identifiers_are_refused(migrated: str, label: str) -> None:
    c = client(migrated, engine_bundles=False)
    r = c.post(URL, json={"label": label, "inputs": inputs()}, headers=DOC)
    assert r.status_code == 422, label
    assert c.get(URL, headers=DOC).json() == []


def test_unknown_input_fields_are_refused(migrated: str) -> None:
    c = client(migrated, engine_bundles=False)
    r = c.post(URL, json={"label": "Bed 4", "inputs": inputs(name="A Person")}, headers=DOC)
    assert r.status_code == 422


def test_new_version_needs_a_note_and_a_change(migrated: str, engine: Engine) -> None:
    c = client(migrated, engine_bundles=False)
    pid = create(c)["patient_id"]
    url = f"{URL}/{pid}/versions"
    assert (
        c.post(url, json={"inputs": inputs(creatinine=q(90, "umol/L"))}, headers=DOC).status_code
        == 422
    )
    same = c.post(url, json={"inputs": inputs(), "change_note": "no change"}, headers=DOC)
    assert same.status_code == 409
    r = c.post(
        url,
        json={"inputs": inputs(creatinine=q(90, "umol/L")), "change_note": "repeat creatinine"},
        headers=PHARM,
    )
    assert r.status_code == 201, r.text
    versions = r.json()["versions"]
    assert [v["version"] for v in versions] == [1, 2]
    assert versions[1]["change_note"] == "repeat creatinine"
    assert versions[1]["created_by"] == "ph_b"
    assert versions[0]["inputs_hash"] != versions[1]["inputs_hash"]
    assert c.post(f"{URL}/{pid}/versions", headers=CURATOR, json={}).status_code == 403
    assert [r["action"] for r in audit_rows(engine, "patient.")] == [
        "patient.create",
        "patient.version",
    ]


def test_inputs_hash_matches_the_stored_version(migrated: str) -> None:
    c = client(migrated, engine_bundles=False)
    stored = create(c)["versions"][0]["inputs_hash"]
    url = f"{URL}/inputs-hash"
    # Same values in another unit spelling hash the same: the server normalises them.
    same = c.post(url, json=inputs(creatinine=q(70, "µmol/L")), headers=DOC).json()
    changed = c.post(url, json=inputs(creatinine=q(71, "umol/L")), headers=DOC).json()
    assert same["inputs_hash"] == stored
    assert changed["inputs_hash"] != stored
    assert c.post(url, json=inputs()).status_code == 401
    assert c.post(url, json=inputs(), headers=CURATOR).status_code == 403


def test_unknown_patient_is_404(migrated: str) -> None:
    c = client(migrated, engine_bundles=False)
    missing = "00000000-0000-4000-8000-000000000000"
    assert c.get(f"{URL}/{missing}", headers=DOC).status_code == 404
    r = c.post(
        f"{URL}/{missing}/versions", json={"inputs": inputs(), "change_note": "x"}, headers=DOC
    )
    assert r.status_code == 404


# ---------------------------------------------------------------- runs


def test_runs_need_the_engine(migrated: str) -> None:
    c = client(migrated, engine_bundles=False)
    pid = create(c)["patient_id"]
    r = c.post(f"{URL}/{pid}/runs", json={"version": 1, "regimen": REGIMEN}, headers=DOC)
    assert r.status_code == 503


def test_run_uses_the_stored_patient_and_the_client_cannot_add_one(migrated: str) -> None:
    c = client(migrated)
    pid = create(c)["patient_id"]
    url = f"{URL}/{pid}/runs"
    # Patient fields in the regimen are refused: the patient part comes from the saved version.
    sneaky = {**REGIMEN, "creatinine": q(400, "umol/L")}
    assert c.post(url, json={"version": 1, "regimen": sneaky}, headers=DOC).status_code == 422
    assert c.post(url, json={"version": 2, "regimen": REGIMEN}, headers=DOC).status_code == 404
    assert c.post(url, json={"version": 1, "regimen": REGIMEN}, headers=CURATOR).status_code == 403


def test_save_read_and_replay_a_run(migrated: str, engine: Engine) -> None:
    c = client(migrated)
    pid = create(c)["patient_id"]
    r = c.post(f"{URL}/{pid}/runs", json={"version": 1, "regimen": REGIMEN}, headers=DOC)
    assert r.status_code == 201, r.text
    saved = r.json()
    assert saved["patient_version"] == 1
    assert saved["request"]["creatinine"]["value"] == 70
    assert saved["request"]["drug"] == "midazolam"
    result = saved["result"]
    assert result["grade"] in {"A", "B", "C", "D"}
    snap = result["snapshot"]["snapshot_id"]

    got = c.get(f"{URL}/runs/{saved['run_id']}", headers=PHARM).json()
    assert got == saved
    detail = c.get(f"{URL}/{pid}", headers=DOC).json()
    assert [x["run_id"] for x in detail["runs"]] == [saved["run_id"]]
    assert detail["runs"][0]["snapshot_id"] == snap
    assert c.get(URL, headers=DOC).json()[0]["runs"] == 1

    rep = c.post(f"{URL}/runs/{saved['run_id']}/replay", headers=PHARM)
    assert rep.status_code == 200, rep.text
    out = rep.json()
    assert out["identical"] is True, out["differences"]
    assert out["differences"] == []
    assert out["stored_snapshot_id"] == snap
    assert out["replay_snapshot_id"] == snap

    rows = audit_rows(engine, "sim.run")
    assert [x["action"] for x in rows] == ["sim.run.save", "sim.run.replay"]
    assert rows[0]["object_id"] == saved["run_id"]
    assert set(rows[0]["payload"]) == {"patient_id", "patient_version", "snapshot_id"}
    assert rows[1]["payload"] == {"identical": True}
    assert rows[1]["actor"] == "ph_b"


def test_an_older_stored_result_stays_readable(migrated: str, engine: Engine) -> None:
    """Stored results are returned as stored, even when today's format has new fields."""
    c = client(migrated, engine_bundles=False)
    pid = create(c)["patient_id"]
    old = {"snapshot": {"snapshot_id": "b" * 64}, "a_field_removed_since": 1}
    rid = "33333333-3333-4333-8333-333333333333"
    with engine.begin() as conn:
        conn.execute(
            text(
                "INSERT INTO sim.run (run_id, patient_id, patient_version, kind, request,"
                " request_hash, snapshot_id, grade, result, created_by) VALUES (:r, :p, 1,"
                " 'clinician', '{}'::jsonb, :h, :h, 'D', CAST(:res AS jsonb), 'dr_a')"
            ),
            {"r": rid, "p": pid, "h": "b" * 64, "res": json.dumps(old)},
        )
    r = c.get(f"{URL}/runs/{rid}", headers=DOC)
    assert r.status_code == 200, r.text
    assert r.json()["result"] == old


def test_unknown_run_is_404(migrated: str) -> None:
    c = client(migrated)
    missing = "00000000-0000-4000-8000-000000000000"
    assert c.get(f"{URL}/runs/{missing}", headers=DOC).status_code == 404
    assert c.post(f"{URL}/runs/{missing}/replay", headers=DOC).status_code == 404
