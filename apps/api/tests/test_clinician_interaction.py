"""Interactions (expert) screen: dynamic enzyme interaction on the doctor-screen victim.

SPEC §8.3, Phase 2. The other medicine's numbers are arbitrary test inputs, not clinical. What is
checked is what the mathematics guarantees whatever the inputs:

* with an inhibitor only, every patient's AUC ratio is above 1 and the median is at most the
  static ratio at the inhibitor's peak (the concentration never exceeds its peak, and the
  enzyme never falls below its steady state at that peak);
* an inducer gives a ratio below 1;
* a perpetrator with a negligible effect gives a ratio of 1 for EVERY simulated patient, which
  only holds if the two runs are paired (same patient with and without);
* every result is grade D and every unsupported case is refused.

Covers: REQ-042, REQ-003, REQ-004
"""

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.interaction import exposure_with_tail
from vp_api.settings import Settings

DRAFTS = Path(__file__).resolve().parents[3] / "kb" / "drafts"
URL = "/api/v1/demo/clinician/interaction"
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


def victim(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "sex": "female",
        "age": q(45, "year"),
        "creatinine": q(70, "umol/L"),
        "exclusions": [],
        "confirmed_none": True,
        "drug": "midazolam",
        "route": "iv_bolus",
        "dose": q(2, "mg"),
        "number_of_doses": 1,
    }
    body.update(over)
    return body


def perpetrator(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "name": "Example medicine",
        "dose": q(200, "mg"),
        "number_of_doses": 10,
        "interval": q(12, "h"),
        "clearance_over_f": q(10, "L/h"),
        "volume_over_f": q(100, "L"),
        "absorption_rate": q(1, "1/h"),
        "fu": q(0.1, "dimensionless"),
    }
    body.update(over)
    return body


def request(perp: dict[str, Any], **over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "victim": victim(),
        "victim_start": q(96, "h"),
        "perpetrator": perp,
        "enzyme": {"name": "CYP3A", "kdeg": q(0.03, "1/h"), "fm": q(0.9, "dimensionless")},
    }
    body.update(over)
    return body


INHIBITOR = perpetrator(ki=q(0.01, "mg/L"), kinact=q(1, "1/h"), ki_inact=q(0.05, "mg/L"))


@pytest.fixture(scope="module")
def inhibited() -> dict[str, Any]:
    r = CLIENT.post(URL, json=request(INHIBITOR))
    assert r.status_code == 200, r.text
    return dict(r.json())


def test_inhibitor_raises_exposure_up_to_the_static_peak_value(inhibited: dict[str, Any]) -> None:
    ratio, static = inhibited["auc_ratio"], inhibited["static_check"]
    assert 1 < ratio["p05"] <= ratio["p50"] <= ratio["p95"]
    assert ratio["p50"] <= static["ratio_at_peak"]
    assert static["same_direction"] is True
    assert 0 < static["activity_at_peak"] < 1


def test_the_window_holds_the_exposure_of_a_slow_patient(inhibited: dict[str, Any]) -> None:
    # Found 2026-12-11: a fixed 24 h window cut the median ratio from about 6 to 4.4.
    assert not any("window holds only" in w for w in inhibited["warnings"])
    assert inhibited["times"][-1] > inhibited["victim_start"] + 24  # literal-ok: old window


def test_with_the_inhibitor_the_victim_level_is_never_lower(inhibited: dict[str, Any]) -> None:
    times, start = inhibited["times"], inhibited["victim_start"]
    without, with_ = inhibited["without"]["p50"], inhibited["with_interaction"]["p50"]
    after = [i for i, t in enumerate(times) if t > start]
    assert all(with_[i] >= without[i] * (1 - 1e-6) for i in after)


def test_curves_line_up_and_activity_stays_in_range(inhibited: dict[str, Any]) -> None:
    n = len(inhibited["times"])
    for key in ("without", "with_interaction"):
        assert len(inhibited[key]["p50"]) == n
    assert len(inhibited["perpetrator_unbound"]) == n
    curve = inhibited["enzyme_curve"]
    assert all(0 < a <= 1 + 1e-9 for a in curve["activity"])
    assert curve["activity"][0] == pytest.approx(1)


def test_result_is_grade_d_with_every_reason(inhibited: dict[str, Any]) -> None:
    assert inhibited["grade"] == "D"
    codes = {r["code"] for r in inhibited["grade_reasons"]}
    assert {"PERPETRATOR_TYPED", "FM_TYPED", "DRUG_MODEL_UNVERIFIED"} <= codes
    assert "INTERACTION_NOT_VALIDATED" in codes
    assert {"A-0031", "A-0032", "A-0033"} <= set(inhibited["assumptions"])
    assert inhibited["samples"] >= 1000  # literal-ok: SPEC §9 minimum runs


def test_still_changing_enzyme_is_flagged(inhibited: dict[str, Any]) -> None:
    # kdeg 0.03 /h is a half-life of about 23 h, so 96 h is not long enough to settle.
    assert any("still changing" in w for w in inhibited["warnings"])


def test_negligible_effect_gives_one_for_every_paired_patient() -> None:
    weak = perpetrator(ki=q(1e9, "mg/L"))
    r = CLIENT.post(URL, json=request(weak))
    assert r.status_code == 200, r.text
    ratio = r.json()["auc_ratio"]
    for k in ("p05", "p50", "p95"):
        assert ratio[k] == pytest.approx(1, abs=1e-6)


def test_inducer_lowers_exposure() -> None:
    inducer = perpetrator(emax=q(5, "dimensionless"), ec50=q(0.05, "mg/L"))
    r = CLIENT.post(URL, json=request(inducer, victim_start=q(240, "h")))
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["auc_ratio"]["p95"] < 1
    assert j["static_check"]["ratio_at_peak"] < 1
    assert j["static_check"]["same_direction"] is True


@pytest.mark.parametrize(
    ("body", "fragment"),
    [
        (request(INHIBITOR, victim=victim(exclusions=["interacting_medicine"])), "BLOCKED"),
        (
            request(
                INHIBITOR,
                enzyme={"name": "CYP3A", "kdeg": q(0.03, "1/h"), "fm": q(0, "dimensionless")},
            ),
            "fm must be above 0",
        ),
        (
            request(
                INHIBITOR,
                enzyme={"name": "CYP3A", "kdeg": q(0.03, "1/h"), "fm": q(1.5, "dimensionless")},
            ),
            "fm must be above 0",
        ),
        (request(perpetrator()), "at least one mechanism"),
        (request(INHIBITOR, victim_start=q(-1, "h")), "before time 0"),
        (request(perpetrator(ki=q(1, "umol/L"))), ""),
        (request(perpetrator(fu=q(0, "dimensionless"), ki=q(1, "mg/L"))), "fu of the other"),
        (request(perpetrator(number_of_doses=2, interval=None, ki=q(1, "mg/L"))), "time between"),
        (
            request(
                INHIBITOR,
                victim=victim(
                    tdm={
                        "levels": [{"time_after_first_dose": q(2, "h"), "level": q(5, "ug/L")}],
                        "assay_error": {"cv": q(10, "percent"), "sd": q(0.1, "ug/L")},
                    }
                ),
            ),
            "measured levels",
        ),
    ],
)
def test_unsupported_cases_are_refused(body: dict[str, Any], fragment: str) -> None:
    r = CLIENT.post(URL, json=body)
    assert r.status_code == 422
    assert fragment in r.text


# --- Exposure after the window (deterministic; the live case depends on round-off sign) ---

T = np.array([0.0, 1.0, 2.0, 3.0])
NOISE = 1e-9


def test_tail_at_the_noise_floor_counts_as_zero_whatever_its_sign() -> None:
    # Found 2026-12-11: the end of a curve sat at +1e-12 mg/L, not falling, on one machine and
    # at -1e-12 on another; the positive case was read as "tail unknown" and warned 0% held.
    for last in (1e-12, -1e-12, 0.0, NOISE):
        cum, total = exposure_with_tail(T, np.array([4.0, 2.0, 1e-12, last]), NOISE)
        assert total == pytest.approx(cum[-1])


def test_falling_tail_is_log_linear() -> None:
    k = 0.5
    c = 8 * np.exp(-k * T)
    cum, total = exposure_with_tail(T, c, NOISE)
    assert total - cum[-1] == pytest.approx(c[-1] / k, rel=1e-12)


def test_flat_tail_above_noise_is_unknown() -> None:
    _, total = exposure_with_tail(T, np.array([4.0, 2.0, 1.0, 1.0]), NOISE)
    assert np.isinf(total)
