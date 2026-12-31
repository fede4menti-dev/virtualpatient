"""Doctor screen: Bayesian update with measured levels (SPEC §8.2, Phase 7).

The "measured" levels are made from the model's own median prediction, scaled, so the
right direction of the update is known in advance. Arbitrary test inputs, not clinical.

Covers: REQ-041, REQ-002, REQ-003, REQ-086
"""

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.settings import Settings

DRAFTS = Path(__file__).resolve().parents[3] / "kb" / "drafts"
URL = "/api/v1/demo/clinician/simulate"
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


SAMPLE_TIMES = (2.0, 6.0, 12.0)
ASSAY = {"cv": q(10, "percent"), "sd": q(0.1, "ug/L")}


def median_at(res: dict[str, Any], t: float) -> float:
    return float(np.interp(t, res["times"], res["plasma"]["p50"]))


@pytest.fixture(scope="module")
def prior() -> dict[str, Any]:
    r = CLIENT.post(URL, json=request())
    assert r.status_code == 200, r.text
    return r.json()


def with_levels(prior: dict[str, Any], scale: float, **over: Any) -> dict[str, Any]:
    levels = [
        {"time_after_first_dose": q(t, "h"), "level": q(scale * median_at(prior, t), "ug/L")}
        for t in SAMPLE_TIMES
    ]
    return request(tdm={"levels": levels, "assay_error": ASSAY}, **over)


@pytest.fixture(scope="module")
def as_predicted(prior: dict[str, Any]) -> dict[str, Any]:
    r = CLIENT.post(URL, json=with_levels(prior, 1.0))
    assert r.status_code == 200, r.text
    return r.json()


def test_levels_matching_the_prediction_keep_the_estimate_and_narrow_it(
    as_predicted: dict[str, Any],
) -> None:
    t = as_predicted["tdm"]
    before, after = t["clearance_before"], t["clearance_after"]
    assert after["most_likely"] == pytest.approx(before["p50"], rel=0.05)
    assert after["p95"] - after["p05"] < 0.5 * (before["p95"] - before["p05"])
    assert after["p05"] < after["most_likely"] < after["p95"]
    assert all(abs(w) < 1 for w in t["weighted_residuals"])
    assert t["n_levels"] == len(SAMPLE_TIMES)
    assert t["citation"].endswith("doi:10.1002/jps.2600711209")
    assert t["warnings"] == []


def test_update_has_ranges_and_a_curve_never_a_bare_number(as_predicted: dict[str, Any]) -> None:
    t = as_predicted["tdm"]
    band = t["plasma_after"]
    assert len(band["p50"]) == len(as_predicted["times"])
    assert all(
        lo <= mid <= hi for lo, mid, hi in zip(band["p05"], band["p50"], band["p95"], strict=True)
    )
    for m in t["headline_after"]:
        assert m["p05"] <= m["p50"] <= m["p95"]
    assert as_predicted["grade"] == "D"


def test_lower_levels_mean_faster_clearance(prior: dict[str, Any]) -> None:
    r = CLIENT.post(URL, json=with_levels(prior, 0.5))
    assert r.status_code == 200, r.text
    t = r.json()["tdm"]
    assert t["clearance_after"]["most_likely"] > 1.2 * t["clearance_before"]["p50"]


def test_higher_levels_mean_slower_clearance(prior: dict[str, Any]) -> None:
    r = CLIENT.post(URL, json=with_levels(prior, 2.0))
    assert r.status_code == 200, r.text
    t = r.json()["tdm"]
    assert t["clearance_after"]["most_likely"] < 0.8 * t["clearance_before"]["p50"]


def test_same_levels_same_answer(prior: dict[str, Any], as_predicted: dict[str, Any]) -> None:
    again = CLIENT.post(URL, json=with_levels(prior, 1.0)).json()
    assert again["tdm"] == as_predicted["tdm"]


def test_early_level_is_flagged(prior: dict[str, Any]) -> None:
    body = request(
        tdm={
            "levels": [
                {"time_after_first_dose": q(0.25, "h"), "level": q(median_at(prior, 0.25), "ug/L")},
                {"time_after_first_dose": q(6, "h"), "level": q(median_at(prior, 6), "ug/L")},
            ],
            "assay_error": ASSAY,
        }
    )
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 200, r.text
    assert any("15 min after a dose" in w for w in r.json()["tdm"]["warnings"])


@pytest.mark.parametrize(
    ("time_h", "level", "message"),
    [
        (0.0, 5.0, "after the first dose"),
        (30.0, 5.0, "after the simulated period"),
        (6.0, 0.0, "above zero"),
    ],
)
def test_bad_levels_are_refused(time_h: float, level: float, message: str) -> None:
    body = request(
        tdm={
            "levels": [{"time_after_first_dose": q(time_h, "h"), "level": q(level, "ug/L")}],
            "assay_error": ASSAY,
        }
    )
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 422
    assert message in r.text


def test_level_at_a_dose_time_is_refused() -> None:
    body = request(
        number_of_doses=2,
        interval=q(6, "h"),
        tdm={
            "levels": [{"time_after_first_dose": q(6, "h"), "level": q(5, "ug/L")}],
            "assay_error": ASSAY,
        },
    )
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 422
    assert "exactly at a dose" in r.text


def test_assay_error_is_required() -> None:
    body = request(tdm={"levels": [{"time_after_first_dose": q(6, "h"), "level": q(5, "ug/L")}]})
    assert CLIENT.post(URL, json=body).status_code == 422


def test_no_levels_no_update(prior: dict[str, Any]) -> None:
    assert prior["tdm"] is None


def test_repeated_doses_keep_an_honest_posterior_width() -> None:
    """Regression (M-21): 3 doses q2h with two levels collapsed the posterior (ESS 12 of
    1000, an after-range about 10 times too narrow) because ODE-solver noise swamped a
    tiny finite-difference step. Most proposals must now carry weight, and the update
    must not raise the low-ESS warning."""
    body = request(
        age=q(45, "year"),
        dose=q(2, "mg"),
        number_of_doses=3,
        interval=q(2, "h"),
        tdm={
            "levels": [
                {"time_after_first_dose": q(3, "h"), "level": q(9, "ug/L")},
                {"time_after_first_dose": q(7, "h"), "level": q(3, "ug/L")},
            ],
            "assay_error": {"cv": q(10, "percent"), "sd": q(0.2, "ug/L")},
        },
    )
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 200, r.text
    t = r.json()["tdm"]
    assert t["effective_sample_size"] > 0.5 * t["proposals"]
    assert not any("few effective samples" in w for w in t["warnings"])


def _oral_tdm(hours: float, level: float = 20.0) -> dict[str, Any]:
    body = request(sex="female")
    body["route"] = "oral"
    body["dose"] = {"value": 10.0, "unit": "mg"}
    body["tdm"] = {
        "levels": [
            {
                "time_after_first_dose": {"value": hours, "unit": "h"},
                "level": {"value": level, "unit": "ug/L"},
            }
        ],
        "assay_error": {
            "cv": {"value": 0.1, "unit": "dimensionless"},
            "sd": {"value": 1.0, "unit": "ug/L"},
        },
    }
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 200, r.text[:300]
    result: dict[str, Any] = r.json()
    return result


def test_a_measured_level_can_be_fitted_after_an_oral_dose() -> None:
    """It used to raise, because the fit's parameters held no absorption rate.

    The Monte Carlo run samples ka and passes it in; the Bayesian fit varies clearance alone
    and passes a map without it, so the builder crashed with a KeyError the moment anyone
    typed a measured level under the oral route. It now falls back to the population median.
    """
    tdm = _oral_tdm(6.0)["tdm"]
    assert tdm["clearance_after"]["p50"] > 0
    assert tdm["clearance_after"]["p05"] < tdm["clearance_after"]["p95"]


def test_a_level_drawn_before_absorption_finished_says_so() -> None:
    """The warning is quantitative, and it appears only where it is true.

    With ka = 3.18/h, a fifth of a dose is still in the gut half an hour later and
    essentially none of it six hours later. A clearance fitted to the early level is partly
    an absorption measurement, which is the thing a prescriber has to be told.
    """
    early = [w for w in _oral_tdm(0.5)["tdm"]["warnings"] if "absorbed" in w]
    assert early, "a level at 0.5 h after an oral dose carries no absorption caveat"
    assert "20%" in early[0], early[0]
    assert "trough" in early[0]
    late = [w for w in _oral_tdm(6.0)["tdm"]["warnings"] if "absorbed" in w]
    assert not late, f"a 6 h level should need no absorption caveat: {late}"


def test_the_absorption_caveat_is_only_for_the_oral_route() -> None:
    """An intravenous dose has no absorption to be incomplete."""
    body = request(sex="female")
    body["dose"] = {"value": 10.0, "unit": "mg"}
    body["tdm"] = {
        "levels": [
            {
                "time_after_first_dose": {"value": 0.5, "unit": "h"},
                "level": {"value": 20.0, "unit": "ug/L"},
            }
        ],
        "assay_error": {
            "cv": {"value": 0.1, "unit": "dimensionless"},
            "sd": {"value": 1.0, "unit": "ug/L"},
        },
    }
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 200
    assert not [w for w in r.json()["tdm"]["warnings"] if "absorbed" in w]
