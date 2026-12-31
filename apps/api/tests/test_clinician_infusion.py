"""Doctor screen: constant-rate IV infusion (SPEC §7.3, Phase 4).

Arbitrary doses and timings, not clinical advice. What is checked is what must hold for a
linear model whatever the numbers: the same dose gives the same total exposure as a bolus,
the level rises smoothly during the infusion with no bolus spike, and wrong inputs are refused.

Covers: REQ-047, REQ-003, REQ-004, REQ-041
"""

from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.settings import Settings

DRAFTS = Path(__file__).resolve().parents[3] / "kb" / "drafts"
SIM = "/api/v1/demo/clinician/simulate"
INTERACTION = "/api/v1/demo/clinician/interaction"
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
        "sex": "female",
        "age": q(45, "year"),
        "creatinine": q(70, "umol/L"),
        "exclusions": [],
        "confirmed_none": True,
        "drug": "midazolam",
        "route": "iv_infusion",
        "infusion_duration": q(2, "h"),
        "dose": q(2, "mg"),
        "number_of_doses": 1,
    }
    body.update(over)
    return body


def run(body: dict[str, Any]) -> dict[str, Any]:
    r = CLIENT.post(SIM, json=body)
    assert r.status_code == 200, r.text
    return dict(r.json())


@pytest.fixture(scope="module")
def infusion() -> dict[str, Any]:
    return run(request())


@pytest.fixture(scope="module")
def bolus() -> dict[str, Any]:
    return run(request(route="iv_bolus", infusion_duration=None))


def auc(result: dict[str, Any]) -> float:
    m = next(m for m in result["headline"] if m["name"].startswith("Total exposure"))
    return float(m["p50"])


def test_same_dose_same_total_exposure_as_a_bolus(
    infusion: dict[str, Any], bolus: dict[str, Any]
) -> None:
    # Linear model: AUC to infinity is Dose / CL whatever the input rate. Both windows hold
    # nearly all of it (24 h after the end of dosing), so the two must agree closely.
    assert auc(infusion) == pytest.approx(auc(bolus), rel=0.02)


def test_level_rises_during_the_infusion_without_a_spike(infusion: dict[str, Any]) -> None:
    times, p50 = infusion["times"], infusion["plasma"]["p50"]
    during = [c for t, c in zip(times, p50, strict=True) if 0 < t <= 2]
    assert all(b >= a for a, b in pairwise(during))
    assert max(p50) == pytest.approx(during[-1], rel=1e-6)


def test_bolus_level_is_far_higher_at_the_start(
    infusion: dict[str, Any], bolus: dict[str, Any]
) -> None:
    # The bolus mixes instantly into venous blood (A-0028); the infusion never does.
    assert max(bolus["plasma"]["p50"]) > 5 * max(infusion["plasma"]["p50"])


def test_headline_is_timed_from_the_end_of_the_infusion(infusion: dict[str, Any]) -> None:
    names = [m["name"] for m in infusion["headline"]]
    assert names[0] == "Plasma level 1 h after the end of the last infusion"
    assert names[1] == "Plasma level 24 h after the end of the last infusion"
    assert infusion["times"][-1] == pytest.approx(26)
    assert infusion["route"] == "iv_infusion"


def test_infusion_gets_its_own_note_and_assumption(
    infusion: dict[str, Any], bolus: dict[str, Any]
) -> None:
    # Found on a real report: the infusion showed the bolus spike note (M-25).
    assert "IV bolus" not in infusion["peak_note"]
    assert "end of each infusion" in infusion["peak_note"]
    assert "A-0035" in infusion["assumptions"]
    assert "A-0028" not in infusion["assumptions"]
    assert "A-0028" in bolus["assumptions"]


def test_drug_list_offers_the_infusion() -> None:
    drugs = CLIENT.get("/api/v1/demo/clinician/drugs").json()
    mid = next(d for d in drugs if d["id"] == "midazolam")
    assert "iv_infusion" in mid["routes"]
    # Nothing is blocked for midazolam now that the oral route has its absorption values.
    # A route the drug has no values for simply does not appear in routes.
    assert mid["blocked_routes"] == {}
    assert "rectal" not in mid["routes"]


def test_repeated_infusions_add_up() -> None:
    one = run(request())
    three = run(request(number_of_doses=3, interval=q(6, "h")))
    # Superposition: three equal infusions give three times the exposure (window to 24 h
    # after the last ends holds nearly all of each).
    assert auc(three) == pytest.approx(3 * auc(one), rel=0.02)


def test_measured_level_during_an_infusion_is_flagged() -> None:
    body = request(
        tdm={
            "levels": [
                {"time_after_first_dose": q(1, "h"), "level": q(10, "ug/L")},
                {"time_after_first_dose": q(5, "h"), "level": q(5, "ug/L")},
            ],
            "assay_error": {"cv": q(10, "percent"), "sd": q(0.2, "ug/L")},
        }
    )
    tdm = run(body)["tdm"]
    assert any("while an infusion was running" in w for w in tdm["warnings"])
    assert not any("mixes an IV bolus" in w for w in tdm["warnings"])


def test_interaction_shifts_infusions_with_the_victim_start() -> None:
    body = {
        "victim": request(),
        "victim_start": q(24, "h"),
        "medicines": [
            {
                "name": "Negligible",
                "start": q(0, "h"),
                "dose": q(1, "mg"),
                "number_of_doses": 1,
                "clearance_over_f": q(10, "L/h"),
                "volume_over_f": q(100, "L"),
                "absorption_rate": q(1, "1/h"),
                "fu": q(0.1, "dimensionless"),
                "effects": [{"enzyme": "CYP3A", "ki": q(1e9, "mg/L")}],
            }
        ],
        "enzymes": [{"name": "CYP3A", "kdeg": q(0.03, "1/h"), "fm": q(0.9, "dimensionless")}],
    }
    r = CLIENT.post(INTERACTION, json=body)
    assert r.status_code == 200, r.text
    j = r.json()
    before = [c for t, c in zip(j["times"], j["without"]["p50"], strict=True) if t < 24]
    assert max(before) == 0
    for k in ("p05", "p50", "p95"):
        assert j["auc_ratio"][k] == pytest.approx(1, abs=1e-6)


@pytest.mark.parametrize(
    ("over", "fragment"),
    [
        ({"infusion_duration": None}, "infusion duration"),
        ({"route": "iv_bolus"}, "infusion duration"),
        ({"infusion_duration": q(0, "h")}, "greater than zero"),
        ({"number_of_doses": 2, "interval": q(1, "h")}, "end before the next"),
        ({"infusion_duration": q(2, "mg")}, ""),
        # Oral runs, but never with an infusion duration: that pair is incoherent.
        ({"route": "oral"}, "infusion duration"),
        ({"route": "rectal", "infusion_duration": None}, ""),
    ],
)
def test_wrong_infusion_inputs_are_refused(over: dict[str, Any], fragment: str) -> None:
    r = CLIENT.post(SIM, json=request(**over))
    assert r.status_code == 422
    assert fragment in r.text


def test_routes_endpoint_lists_every_route_and_what_is_modelled() -> None:
    routes = CLIENT.get("/api/v1/demo/clinician/routes").json()
    assert len(routes) == 24
    modelled = {r["id"] for r in routes if r["status"] == "modelled"}
    assert modelled == {"iv_bolus", "iv_infusion", "oral"}


def test_a_route_the_engine_does_not_model_is_blocked() -> None:
    r = CLIENT.post(SIM, json=request(route="inhaled", infusion_duration=None))
    # The request schema only admits the routes the screen offers; anything else is refused.
    assert r.status_code == 422
