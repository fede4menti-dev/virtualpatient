"""Doctor screen: reproducibility snapshot and the downloadable HTML report (Phase 7).

Covers: REQ-014, REQ-071, REQ-003, REQ-005
"""

import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.settings import Settings

DRAFTS = Path(__file__).resolve().parents[3] / "kb" / "drafts"
BASE = "/api/v1/demo/clinician"
CLIENT = TestClient(
    create_app(
        Settings(
            oidc_issuer="i",
            oidc_audience="a",
            oidc_jwks_url="http://x/jwks",
            demo_mode=True,
            draft_bundle=str(DRAFTS / "patient_equations.json"),
            physiology_bundle=str(DRAFTS / "physiology_adult_reference.json"),
            drug_bundle=str(DRAFTS / "drug_midazolam.json"),
        ),
        resolve_key=lambda _t: None,  # type: ignore[arg-type,return-value]
    )
)


def q(v: float, u: str) -> dict[str, object]:
    return {"value": v, "unit": u}


def request(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "sex": "male",
        "age": q(60, "year"),
        "creatinine": q(90, "umol/L"),
        "exclusions": [],
        "confirmed_none": True,
        "drug": "midazolam",
        "route": "iv_bolus",
        "dose": q(1, "mg"),
        "number_of_doses": 1,
    }
    body.update(over)
    return body


@pytest.fixture(scope="module")
def first() -> dict[str, Any]:
    r = CLIENT.post(f"{BASE}/simulate", json=request())
    assert r.status_code == 200, r.text
    return dict(r.json())


def test_rerunning_the_same_request_gives_identical_output(first: dict[str, Any]) -> None:
    again = CLIENT.post(f"{BASE}/simulate", json=request()).json()
    assert again == first


def test_snapshot_names_every_input(first: dict[str, Any]) -> None:
    s = first["snapshot"]
    for k in ("request_hash", "drug_bundle", "physiology_bundle", "equations_bundle"):
        assert re.fullmatch(r"[0-9a-f]{64}", s[k]), k
    assert s["code_commit"]
    assert "rtol" in s["solver"]
    assert s["seed"] == first["seed"]
    assert s["samples"] == first["samples"]


def test_a_different_request_gets_a_different_snapshot(first: dict[str, Any]) -> None:
    other = CLIENT.post(f"{BASE}/simulate", json=request(dose=q(2, "mg"))).json()
    assert other["snapshot"]["request_hash"] != first["snapshot"]["request_hash"]
    assert other["snapshot"]["snapshot_id"] != first["snapshot"]["snapshot_id"]
    assert other["snapshot"]["drug_bundle"] == first["snapshot"]["drug_bundle"]


def test_citations_cover_drug_body_and_kidney_sources(first: dict[str, Any]) -> None:
    keys = {c["key"] for c in first["citations"]}
    assert {"bjorkman_2005", "kvitne_2023", "schlender_2016", "inker_2021"} <= keys
    assert "fridericia_1920" not in keys  # QTc is not used on this screen


@pytest.fixture(scope="module")
def html() -> str:
    r = CLIENT.post(f"{BASE}/report", json=request())
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/html")
    assert "attachment" in r.headers["content-disposition"]
    return r.text


def test_report_repeats_the_run(html: str, first: dict[str, Any]) -> None:
    assert first["snapshot"]["snapshot_id"] in html
    assert "Confidence grade D" in html
    for m in first["headline"]:
        assert m["name"] in html
    assert "10.1111/j.1365-2125.2004.02225.x" in html
    assert "Decision support only. Not a prescription." in html
    assert "Research use only" in html
    assert "Intravenous bolus" in html


def test_report_has_no_scripts_or_remote_resources(html: str) -> None:
    assert "<script" not in html.lower()
    assert not re.search(r"(src|href)\s*=\s*\"?https?://", html)


def test_report_refuses_what_the_screen_refuses() -> None:
    """A route the drug has no values for is refused by the report as well as the screen.

    The two must agree: a report that renders something the screen would not run is a way
    for an unchecked result to reach paper, where nobody can see which screen produced it.
    """
    r = CLIENT.post(f"{BASE}/report", json=request(route="rectal"))
    assert r.status_code == 422


def test_the_report_carries_the_oral_routes_caveat() -> None:
    """An oral report says on its face that the route misses the acceptance rule.

    Paper outlives the screen that made it, so the caveat has to be in the document rather
    than only beside the chart it came from.
    """
    r = CLIENT.post(f"{BASE}/report", json=request(route="oral"))
    assert r.status_code == 200, r.text[:200]
    assert "does NOT meet the acceptance rule" in r.text
