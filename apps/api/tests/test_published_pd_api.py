"""The published PK/PD endpoint: a drug effect on numbers nobody here typed in.

Every other effect this app can draw is on parameters a reader chose, which is why they are
all grade D. This endpoint is the first that is not: the numbers come from one paper, each
with the table it is printed in, and a patient outside that paper's population is refused
rather than extrapolated.

The hand-checked arithmetic below is the point of the file. A loader that reads the wrong
row still loads, and a model wired to the wrong compartment still runs.

Covers: REQ-044, REQ-101, REQ-004, REQ-002
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.tests_support_published_pd import SETTINGS

#: 75 mg into a vein every 4 weeks for three doses, which is this study's IV arm.
RUN = {
    "model_id": "mepolizumab_eosinophils",
    "route": "iv_bolus",
    "dose": {"value": 75, "unit": "mg"},
    "interval": {"value": 28, "unit": "day"},
    "number_of_doses": 3,
    "horizon": {"value": 140, "unit": "day"},
    "age": {"value": 45, "unit": "year"},
    "weight": {"value": 75, "unit": "kg"},
    # An odd count makes the median one simulated patient rather than a mean of two.
    "samples": 101,
    "seed": 7,
}


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app(SETTINGS, resolve_key=lambda _t: None))


def post(client: TestClient, **changes) -> object:
    body = dict(RUN)
    body.update(changes)
    return client.post("/api/v1/demo/published-pd", json=body)


@pytest.fixture(scope="module")
def run(client: TestClient) -> dict:
    r = post(client)
    assert r.status_code == 200, r.text
    return r.json()


def test_the_catalogue_lists_the_model_and_says_what_it_is(client: TestClient) -> None:
    r = client.get("/api/v1/demo/published-pd/models")
    assert r.status_code == 200, r.text
    body = r.json()
    ids = [m["model_id"] for m in body["models"]]
    assert "mepolizumab_eosinophils" in ids
    model = next(m for m in body["models"] if m["model_id"] == "mepolizumab_eosinophils")
    assert model["response_label"] == "Blood eosinophil count"
    assert "asthma" in model["population_note"]
    assert model["routes"] == ["iv_bolus"]


def test_the_catalogue_says_why_each_missing_drug_is_missing(client: TestClient) -> None:
    body = client.get("/api/v1/demo/published-pd/models").json()
    assert body["blocked"], "a blocked list that is empty tells a reader nothing"
    for entry in body["blocked"]:
        assert entry["why"].endswith(".")
        assert len(entry["why"].split()) >= 20


def test_the_count_starts_at_the_published_baseline(run: dict) -> None:
    """Table 3: KRO 0.710 per nanolitre. Before any drug has acted the band sits there.

    The tolerance is loose on purpose: patients differ in baseline by 38.5% (Table 3's own
    between-subject variability), so the p50 at time zero is the sample median of 101 draws,
    not the population median. Its standard error is about 1.25 x sigma / sqrt(n), which is
    roughly 5%, so anything inside 10% is sampling noise rather than a wrong number. That
    the typical value itself is exactly 0.710 is checked where it is read, in
    packages/drug/tests/test_pd_specs.py.
    """
    assert run["response"]["unit"] == "1/nL"
    assert run["response"]["p50"][0] == pytest.approx(0.710, rel=0.10)


def test_the_count_falls_and_never_rises_above_the_baseline(run: dict) -> None:
    p50 = run["response"]["p50"]
    assert min(p50) < p50[0], "mepolizumab lowers the eosinophil count"
    assert max(p50) <= p50[0] * (1 + 1e-6), "inhibiting production cannot raise the count"


def test_the_fall_does_not_pass_what_the_maximum_effect_allows(run: dict) -> None:
    """Imax = 0.928, so production can fall to 7.2% of normal and no further.

    With the drug saturating, each patient's count goes to their own baseline x (1 - Imax).
    Patients differ in baseline, so the floor of the band is the floor of the patient at the
    bottom of it: p05 at time zero, before any drug has acted, is that patient's baseline, and
    the percentile is a monotone transform, so no later p05 may go below p05[0] x (1 - Imax).
    """
    p05 = run["response"]["p05"]
    floor = p05[0] * (1 - 0.928)
    assert min(p05) >= floor * (1 - 1e-6)


def test_a_bigger_dose_lowers_the_count_further_but_not_past_the_floor(client: TestClient) -> None:
    small = post(client, dose={"value": 12.5, "unit": "mg"}).json()
    large = post(client, dose={"value": 250, "unit": "mg"}).json()
    assert min(large["response"]["p50"]) < min(small["response"]["p50"])
    assert min(large["response"]["p50"]) >= large["response"]["p50"][0] * (1 - 0.928) * (1 - 1e-6)


def test_the_plasma_curve_starts_at_dose_over_the_central_volume(run: dict) -> None:
    # A bolus of 75 mg into Vc = 3.60 L is 20.833 mg/L at time zero, before distribution.
    assert run["concentration"]["p50"][0] == pytest.approx(75 / 3.60, rel=0.02)


def test_every_number_shown_carries_the_table_it_came_from(run: dict) -> None:
    assert run["parameters"], "a sourced model that shows no sources is not sourced"
    for p in run["parameters"]:
        assert p["source_locator"].strip()
        assert "Pouliquen" in p["source"] or "mepolizumab" in p["source"].lower()
        assert p["verified"] is False


def test_the_grade_is_better_than_typed_in_numbers_and_says_what_is_still_missing(
    run: dict,
) -> None:
    assert run["grade"] != "D", "numbers from a paper are not the same as numbers typed in"
    codes = [g["code"] for g in run["grade_reasons"]]
    assert "UNVERIFIED_PARAMETERS" in codes
    assert "SINGLE_SOURCE_POPULATION" in codes
    assert "EQUATION_NOT_READ" in codes


def test_the_assumption_about_the_unread_equation_is_named(run: dict) -> None:
    assert "A-0048" in run["assumptions"]


def test_a_child_is_refused_and_told_the_range(client: TestClient) -> None:
    r = post(client, age={"value": 9, "unit": "year"})
    assert r.status_code == 422
    body = r.text
    assert "18" in body
    assert "63" in body
    assert "Traceback" not in body
    assert "pint" not in body


def test_a_weight_outside_the_study_is_refused(client: TestClient) -> None:
    r = post(client, weight={"value": 180, "unit": "kg"})
    assert r.status_code == 422
    assert "160" in r.text


def test_the_subcutaneous_route_is_refused_in_the_papers_own_terms(client: TestClient) -> None:
    r = post(client, route="subcutaneous")
    assert r.status_code == 422
    assert "bioavailability" in r.text


def test_an_unknown_model_is_refused_without_naming_a_python_type(client: TestClient) -> None:
    r = post(client, model_id="warfarin_inr")
    assert r.status_code == 422
    assert "warfarin_inr" in r.text
    assert "KeyError" not in r.text
    assert "Traceback" not in r.text


def test_a_horizon_shorter_than_the_regimen_is_refused(client: TestClient) -> None:
    r = post(client, horizon={"value": 10, "unit": "day"})
    assert r.status_code == 422


def test_the_same_seed_gives_the_same_answer(client: TestClient) -> None:
    a = post(client).json()
    b = post(client).json()
    assert a["response"]["p50"] == b["response"]["p50"]


def test_a_different_seed_moves_the_band_but_not_the_shape(client: TestClient) -> None:
    a = post(client).json()
    b = post(client, seed=8).json()
    assert a["response"]["p05"] != b["response"]["p05"]
    assert (min(a["response"]["p50"]) < 0.710) == (min(b["response"]["p50"]) < 0.710)


def test_the_band_is_never_a_single_line(run: dict) -> None:
    lows, highs = run["response"]["p05"], run["response"]["p95"]
    assert any(h > low for low, h in zip(lows, highs, strict=True))


def test_the_model_explains_itself_in_words_with_its_numbers(run: dict) -> None:
    words = run["explanation"]
    assert "production" in words
    assert "0.928" in words
    assert "1,260" in words or "1261" in words
    assert "0.414" in words


def test_the_population_the_model_was_fitted_to_is_stated(run: dict) -> None:
    assert "70 adults" in run["population_note"]
    assert "42.0" in run["population_note"]
    assert "160.0" in run["population_note"]


def test_the_spread_is_the_patients_not_the_models_uncertainty(run: dict) -> None:
    assert "clearance" in run["spread_note"]
    assert run["samples"] == 101


def test_the_disclaimer_is_present(run: dict) -> None:
    assert "Decision support only" in run["disclaimer"]
