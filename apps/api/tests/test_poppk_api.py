"""The population-PK endpoint: refuses what it cannot answer, and agrees with dose over clearance.

The arithmetic check is the one a pharmacist would do on paper: at steady state the area under
the curve over a day equals the dose given in that day divided by the clearance. If the
endpoint and that sum disagree, one of them is wrong.

Covers: REQ-101, REQ-105
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
BUNDLE = ROOT / "kb" / "drafts" / "poppk_vancomycin.json"
EQUATIONS = ROOT / "kb" / "drafts" / "patient_equations.json"
SAMPLES = 100  # literal-ok: test size; the shipped screen asks for 1,000 (SPEC §9)
OK = 200  # literal-ok: HTTP status
REFUSED = 422  # literal-ok: HTTP status
MISSING = 404  # literal-ok: HTTP status


def client(*, demo: bool = True, bundle: bool = True) -> TestClient:
    s = Settings(
        oidc_issuer="i",
        oidc_audience="a",
        oidc_jwks_url="http://x/jwks",
        demo_mode=demo,
        draft_bundle=str(EQUATIONS),
        poppk_bundle=str(BUNDLE) if bundle else None,
    )
    return TestClient(create_app(s, resolve_key=lambda _t: None))  # type: ignore[arg-type,return-value]


def q(v: float, u: str) -> dict[str, object]:
    return {"value": v, "unit": u}


def request(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "drug_id": "vancomycin",
        "sex": "male",
        "age": q(52, "year"),
        "weight": q(70, "kg"),
        "creatinine": q(65, "umol/L"),
        "mannitol_co_administered": False,
        "dose": q(1000, "mg"),
        "number_of_doses": 8,
        "interval": q(12, "h"),
        "infusion_duration": q(1, "h"),
        "samples": SAMPLES,
        "seed": 1,
    }
    body.update(over)
    return body


@pytest.fixture(scope="module")
def answered() -> dict[str, Any]:
    r = client().post("/api/v1/demo/poppk", json=request())
    assert r.status_code == OK, r.text
    return r.json()


def test_the_endpoint_is_off_without_demo_mode_or_a_bundle() -> None:
    """Covers: REQ-101"""
    assert client(demo=False).post("/api/v1/demo/poppk", json=request()).status_code == MISSING
    assert client(bundle=False).post("/api/v1/demo/poppk", json=request()).status_code == MISSING


def test_exposure_matches_the_dose_divided_by_the_clearance(answered: dict[str, Any]) -> None:
    """AUC over a day = the dose given in that day / clearance, at steady state.

    Covers: REQ-101
    """
    clearance = next(p for p in answered["parameters"] if p["metric_id"] == "clearance")
    auc = next(m for m in answered["metrics"] if m["metric_id"] == "auc_24")
    doses_per_day = 2  # literal-ok: the regimen in this test is 1 g every 12 hours
    by_hand = doses_per_day * 1000.0 / clearance["p50"]
    assert auc["unit"] == "mg*h/L"
    assert auc["p50"] == pytest.approx(by_hand, rel=0.01)


def test_no_number_is_reported_without_a_range_around_it(answered: dict[str, Any]) -> None:
    """Covers: REQ-101"""
    for m in (*answered["parameters"], *answered["metrics"]):
        assert m["p05"] <= m["p50"] <= m["p95"]
        assert m["explanation"].strip()


def test_the_published_target_is_shown_with_whose_target_it_is(answered: dict[str, Any]) -> None:
    """Covers: REQ-101"""
    (target,) = answered["targets"]
    assert (target["low"], target["high"]) == (400.0, 600.0)
    assert "Rybak" in target["population"] or "guideline" in target["population"]
    share = target["inside_probability"]
    assert 0.0 <= share <= 1.0
    assert target["inside_probability_low"] <= share <= target["inside_probability_high"]


def test_this_population_is_underdosed_by_a_standard_regimen(answered: dict[str, Any]) -> None:
    """The paper's own finding: 1 g every 12 hours leaves most of this population under 400.

    Not a dosing recommendation, and not asserted as a clinical truth: it checks that the
    model reproduces the result the source reports for the population it was fitted to.

    Covers: REQ-101
    """
    auc = next(m for m in answered["metrics"] if m["metric_id"] == "auc_24")
    assert auc["p50"] < 400.0


def test_every_parameter_says_where_it_came_from(answered: dict[str, Any]) -> None:
    """Covers: REQ-101"""
    assert answered["values"]
    for v in answered["values"]:
        assert v["source_locator"].strip()
        assert v["verified"] is False
    assert answered["grade"] == "D"
    codes = {r["code"] for r in answered["grade_reasons"]}
    assert "UNVERIFIED_PARAMETERS" in codes
    assert "VOLUME_FIXED_FROM_ANOTHER_STUDY" in codes
    assert set(answered["assumptions"]) == {"A-0045", "A-0046"}


def test_the_derived_egfr_is_the_one_the_model_was_fitted_to(answered: dict[str, Any]) -> None:
    """Covers: REQ-101"""
    (derived,) = answered["derived"]
    assert derived["equation_id"] == "egfr_as_printed_wei_2022"
    assert derived["unit"] == "mL/min"
    assert derived["records"]
    assert "2021" in derived["note"]


@pytest.mark.parametrize(
    ("over", "words"),
    [
        ({"age": q(95, "year")}, "outside"),
        ({"age": q(17, "year")}, "BLOCKED"),
        ({"weight": q(150, "kg")}, "outside"),
        ({"creatinine": q(0, "umol/L")}, "typing mistake"),
        ({"dose": q(0, "mg")}, "typing mistake"),
        ({"mannitol_co_administered": None}, "mannitol"),
        ({"interval": None}, "time between doses"),
        ({"interval": q(0, "h")}, "longer than zero"),
        ({"infusion_duration": q(24, "h"), "interval": q(12, "h")}, "overlapping"),
        ({"drug_id": "gentamicin"}, "no population model"),
    ],
)
def test_what_it_will_not_answer_is_refused_in_plain_words(
    over: dict[str, Any], words: str
) -> None:
    """Covers: REQ-105"""
    r = client().post("/api/v1/demo/poppk", json=request(**over))
    assert r.status_code == REFUSED, r.text
    detail = r.json()["detail"]
    assert words in detail
    for leak in ("Traceback", "pydantic", "ValueError", "None", "{"):
        assert leak not in detail


def test_a_refusal_never_prints_a_library_unit() -> None:
    """A clinician reads 'years', not pint's 'yr' (F-191 and the units in REQ-105).

    Covers: REQ-105
    """
    r = client().post("/api/v1/demo/poppk", json=request(age=q(95, "year")))
    detail = r.json()["detail"]
    assert "years" in detail
    assert " yr" not in detail


def test_a_single_dose_is_measured_over_the_day_it_covers() -> None:
    """Covers: REQ-101"""
    r = client().post("/api/v1/demo/poppk", json=request(number_of_doses=1, interval=None))
    assert r.status_code == OK, r.text
    body = r.json()
    ids = {m["metric_id"] for m in body["metrics"]}
    assert "auc_24" in ids
    # One dose is not steady state, so the 24-hour target cannot be compared with it... but
    # one dose of 1 g does cover a whole day, so the window is a real 24 hours.
    auc = next(m for m in body["metrics"] if m["metric_id"] == "auc_24")
    assert auc["p50"] > 0


def test_doses_more_than_a_day_apart_are_not_called_a_daily_exposure() -> None:
    """Covers: REQ-101"""
    r = client().post("/api/v1/demo/poppk", json=request(number_of_doses=3, interval=q(48, "h")))
    assert r.status_code == OK, r.text
    body = r.json()
    ids = {m["metric_id"] for m in body["metrics"]}
    assert "auc_interval" in ids
    assert "auc_24" not in ids
    # The target is stated over 24 hours, so nothing is compared with it.
    (target,) = body["targets"]
    assert target["inside_probability"] is None


def test_mannitol_raises_clearance_and_lowers_exposure() -> None:
    """Covers: REQ-101"""
    without = client().post("/api/v1/demo/poppk", json=request()).json()
    with_it = (
        client().post("/api/v1/demo/poppk", json=request(mannitol_co_administered=True)).json()
    )
    cl_without = next(p for p in without["parameters"] if p["metric_id"] == "clearance")["p50"]
    cl_with = next(p for p in with_it["parameters"] if p["metric_id"] == "clearance")["p50"]
    assert cl_with > cl_without
    auc_without = next(m for m in without["metrics"] if m["metric_id"] == "auc_24")["p50"]
    auc_with = next(m for m in with_it["metrics"] if m["metric_id"] == "auc_24")["p50"]
    assert auc_with < auc_without


def test_the_same_seed_gives_the_same_numbers() -> None:
    """Covers: REQ-101"""
    a = client().post("/api/v1/demo/poppk", json=request()).json()
    b = client().post("/api/v1/demo/poppk", json=request()).json()
    assert a["metrics"] == b["metrics"]
    assert a["band"] == b["band"]


def test_the_list_of_models_says_what_is_not_shipped_and_why() -> None:
    """Covers: REQ-101"""
    body = client().get("/api/v1/demo/poppk/drugs").json()
    (drug,) = body["drugs"]
    assert drug["drug_id"] == "vancomycin"
    assert drug["routes"] == ["iv_infusion"]
    assert drug["needs_mannitol_answer"] is True
    assert {r["covariate"] for r in drug["covariate_ranges"]} == {
        "age",
        "weight",
        "estimated_gfr",
    }
    assert body["not_shipped"]
    for why in body["not_shipped"].values():
        assert len(why) > 40


def test_the_response_carries_the_decision_support_notice(answered: dict[str, Any]) -> None:
    """Covers: REQ-105"""
    assert "Decision support only" in answered["disclaimer"]
    assert "Not a prescription" in answered["disclaimer"]
