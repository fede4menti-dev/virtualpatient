"""Doctor screen endpoint: drug values come only from the midazolam drug model.

The patient values here are arbitrary test inputs (a creatinine and an age), not clinical
recommendations. The check against Kvitne 2023 is the first validation point for the
midazolam model (docs/VALIDATION.md).

Covers: REQ-001, REQ-003, REQ-004, REQ-040, REQ-050, REQ-062, REQ-086
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.settings import Settings
from vp_drug.small_molecule import load_drug_model
from vp_evidence.drafts import load_bundle

DRAFTS = Path(__file__).resolve().parents[3] / "kb" / "drafts"
DRUG = load_drug_model(load_bundle(DRAFTS / "drug_midazolam.json"), "midazolam")
URL = "/api/v1/demo/clinician/simulate"


def client(*, drug: bool = True) -> TestClient:
    s = Settings(
        oidc_issuer="i",
        oidc_audience="a",
        oidc_jwks_url="http://x/jwks",
        demo_mode=True,
        draft_bundle=str(DRAFTS / "patient_equations.json"),
        physiology_bundle=str(DRAFTS / "physiology_adult_reference.json"),
        drug_bundle=str(DRAFTS / "drug_midazolam.json") if drug else None,
    )
    return TestClient(create_app(s, resolve_key=lambda _t: None))  # type: ignore[arg-type,return-value]


CLIENT = client()


def q(v: float, u: str) -> dict[str, object]:
    return {"value": v, "unit": u}


def request(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "sex": "female",
        "age": q(30, "year"),
        "creatinine": q(70, "umol/L"),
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
def single() -> dict[str, Any]:
    r = CLIENT.post(URL, json=request())
    assert r.status_code == 200, r.text
    return r.json()


def test_off_without_the_drug_bundle() -> None:
    assert client(drug=False).post(URL, json=request()).status_code == 404


def test_lists_midazolam_with_the_routes_it_has_values_for() -> None:
    """Oral joined in once f_abs, F_gut and ka were sourced; nothing else has.

    The other 21 routes of SPEC 7.3 stay absent rather than appearing greyed out, because a
    route the drug has no absorption values for is not a choice to be made.
    """
    drugs = CLIENT.get("/api/v1/demo/clinician/drugs").json()
    assert [d["id"] for d in drugs] == ["midazolam"]
    assert drugs[0]["routes"] == ["iv_bolus", "iv_infusion", "oral"]
    assert "rectal" not in drugs[0]["routes"]


def test_grade_d_with_every_reason(single: dict[str, Any]) -> None:
    assert single["grade"] == "D"
    codes = {g["code"] for g in single["grade_reasons"]}
    assert codes == {
        "DRUG_MODEL_UNVERIFIED",
        "REFERENCE_BODY_UNVERIFIED",
        "REFERENCE_INDIVIDUAL_NOT_SCALED",
        "MODEL_NOT_VALIDATED",
    }


def test_every_drug_value_is_a_sourced_record(single: dict[str, Any]) -> None:
    keys = {v["key"] for v in single["drug_values"]}
    assert keys == {v.key for v in DRUG.values}
    for v in single["drug_values"]:
        assert v["source"]
        assert v["source_locator"]
        assert v["verified"] is False


def test_headline_has_bands_never_a_bare_number(single: dict[str, Any]) -> None:
    assert len(single["headline"]) == 3
    for m in single["headline"]:
        assert m["p05"] <= m["p50"] <= m["p95"]
        assert m["unit"]
    assert single["samples"] >= 1000
    assert "No peak" in single["peak_note"]


def test_exposure_matches_dose_over_clearance(single: dict[str, Any]) -> None:
    """Linear model: AUC(0 to inf) = Dose / CL. By 24 h almost all of it has accrued."""
    auc = next(m for m in single["headline"] if m["name"].startswith("Total exposure"))
    cl = single["clearance_check"]["predicted_p50"]  # L/h
    dose_ug = 1000
    assert auc["p50"] == pytest.approx(dose_ug / cl, rel=0.03)


def test_repeated_dose_exposure_matches_total_dose_over_clearance() -> None:
    """Same identity over three doses: the jump at each repeat dose must not add area."""
    r = CLIENT.post(URL, json=request(dose=q(2, "mg"), number_of_doses=3, interval=q(2, "h")))
    d = r.json()
    auc = next(m for m in d["headline"] if m["name"].startswith("Total exposure"))
    total_ug = 3 * 2000
    assert auc["p50"] == pytest.approx(total_ug / d["clearance_check"]["predicted_p50"], rel=0.03)


def test_clearance_within_two_fold_of_kvitne_2023(single: dict[str, Any]) -> None:
    """First validation point: reference woman aged 30 vs 33 healthy volunteers (26 women,
    28 +/- 8 y). The predicted mean comes from Björkman 2005, not from this study."""
    c = single["clearance_check"]
    fold = c["predicted_p50"] / c["observed_mean"]
    assert 0.5 <= fold <= 2
    assert c["predicted_p05"] < c["observed_mean"] < c["predicted_p95"]


def test_kidney_function_from_creatinine(single: dict[str, Any]) -> None:
    k = single["kidney"]
    assert k["egfr_ml_min_173"] > 0
    expected = k["egfr_ml_min_173"] * k["body_surface_area_m2"] / 1.73
    assert k["gfr_ml_min"] == pytest.approx(expected)


def test_same_inputs_same_answer() -> None:
    a = CLIENT.post(URL, json=request()).json()
    b = CLIENT.post(URL, json=request()).json()
    assert a["plasma"] == b["plasma"]
    assert a["headline"] == b["headline"]


def test_repeated_doses_accumulate() -> None:
    one = CLIENT.post(URL, json=request()).json()
    three = CLIENT.post(URL, json=request(number_of_doses=3, interval=q(1, "h"))).json()
    level = "Plasma level 1 h after the last dose"
    a = next(m for m in one["headline"] if m["name"] == level)["p50"]
    b = next(m for m in three["headline"] if m["name"] == level)["p50"]
    assert b > a


@pytest.mark.parametrize("item", ["acutely_unwell", "liver_disease", "interacting_medicine"])
def test_checklist_items_block(item: str) -> None:
    r = CLIENT.post(URL, json=request(exclusions=[item], confirmed_none=False))
    assert r.status_code == 422
    assert "BLOCKED" in r.json()["detail"]


def test_checklist_must_be_answered() -> None:
    r = CLIENT.post(URL, json=request(confirmed_none=False))
    assert r.status_code == 422
    assert "confirm" in r.json()["detail"]


def test_oral_runs_and_says_it_is_not_accepted_yet() -> None:
    """The oral route works, and the result carries the fact that it fails acceptance.

    Opening a route and reporting its accuracy honestly are one change, not two: a result a
    prescriber could read without knowing the oral route misses the 2-fold rule would be
    worse than the blocked route it replaced. See docs/VALIDATION.md section 2.7.
    """
    r = CLIENT.post(URL, json=request(route="oral"))
    assert r.status_code == 200
    body = r.json()
    assert body["route"] == "oral"
    codes = {g["code"] for g in body["grade_reasons"]}
    assert "ROUTE_NOT_ACCEPTED" in codes, f"the oral caveat is missing; got {sorted(codes)}"
    reason = next(g for g in body["grade_reasons"] if g["code"] == "ROUTE_NOT_ACCEPTED")
    assert "does NOT meet the acceptance rule" in reason["message"]
    assert max(body["plasma"]["p50"]) > 0, "an oral dose should reach the plasma"


def test_a_route_with_no_absorption_values_is_still_refused() -> None:
    """Opening oral must not open everything: a route without sourced values stays out."""
    r = CLIENT.post(URL, json=request(route="rectal"))
    assert r.status_code == 422


def test_age_outside_the_reference_body_is_blocked() -> None:
    r = CLIENT.post(URL, json=request(age=q(25, "year")))
    assert r.status_code == 422
    assert "BLOCKED" in r.json()["detail"]


def test_interval_rules() -> None:
    assert CLIENT.post(URL, json=request(number_of_doses=2)).status_code == 422
    assert CLIENT.post(URL, json=request(interval=q(4, "h"))).status_code == 422


def test_unknown_drug() -> None:
    assert CLIENT.post(URL, json=request(drug="unknownium")).status_code == 422


def test_the_peak_note_and_assumptions_follow_the_route() -> None:
    """Each route explains itself in its own terms, and cites its own assumptions.

    This exists because of a real fault: after the oral route opened, an oral result still
    carried the intravenous bolus note about injection speed and cited A-0028, the
    instant-mixing assumption, neither of which is about swallowing a tablet. Text that
    describes the wrong route is worse than no text, because it reads as specific.
    """
    expected = {
        "iv_bolus": ("IV bolus", "A-0028"),
        "iv_infusion": ("infusion", "A-0035"),
        "oral": ("absorption rate", "A-0050"),
    }
    for route, (phrase, assumption) in expected.items():
        extra: dict[str, Any] = (
            {"infusion_duration": q(30, "minute")} if route == "iv_infusion" else {}
        )
        r = CLIENT.post(URL, json=request(route=route, **extra))
        assert r.status_code == 200, f"{route}: {r.text[:200]}"
        body = r.json()
        assert phrase in body["peak_note"], f"{route} note reads: {body['peak_note'][:90]}"
        assert assumption in body["assumptions"], f"{route} cites {body['assumptions']}"
    oral = CLIENT.post(URL, json=request(route="oral")).json()
    assert "A-0028" not in oral["assumptions"], "an oral dose is not mixed instantly into blood"
    assert "IV bolus" not in oral["peak_note"]
