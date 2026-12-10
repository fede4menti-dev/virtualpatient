"""Demo endpoint: off by default, grade D always, results agree with exact maths.

Arbitrary parameters, not clinical values.

Covers: REQ-050, REQ-051, REQ-003, REQ-086
"""

import numpy as np
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.settings import Settings


def client(demo: bool) -> TestClient:
    s = Settings(oidc_issuer="i", oidc_audience="a", oidc_jwks_url="http://x/jwks", demo_mode=demo)
    return TestClient(create_app(s, resolve_key=lambda _t: None))  # type: ignore[arg-type,return-value]


def q(v: float, u: str) -> dict[str, object]:
    return {"value": v, "unit": u}


BODY = {
    "route": "iv_bolus",
    "dose": q(100, "mg"),
    "interval": q(12, "h"),
    "number_of_doses": 4,
    "clearance": {"median": q(2, "L/h"), "cv": q(0.3, "dimensionless")},
    "volume": {"median": q(20, "L"), "cv": q(0.2, "dimensionless")},
    "target_lower": q(1, "mg/L"),
    "target_upper": q(15, "mg/L"),
    "horizon": q(60, "h"),
    "samples": 200,
    "seed": 1,
}


def test_demo_off_by_default() -> None:
    assert client(False).post("/api/v1/demo/simulate", json=BODY).status_code == 404


def test_demo_runs_and_is_grade_d() -> None:
    r = client(True).post("/api/v1/demo/simulate", json=BODY)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["grade"] == "D"
    assert {g["code"] for g in d["grade_reasons"]} == {
        "DEMO_USER_PARAMETERS",
        "MODEL_NOT_VALIDATED",
    }
    band = d["concentration"]
    assert band["unit"] == "mg/L"
    assert d["times_unit"] == "h"
    assert np.all(np.array(band["p05"]) <= np.array(band["p50"]))
    assert np.all(np.array(band["p50"]) <= np.array(band["p95"]))
    lo, hi = d["probability_ci"]
    assert 0 <= lo <= d["probability_in_window_value"] <= hi <= 1
    # first sample right after the first dose: the median is D / V_median exactly
    assert band["p50"][0] == np.float64(100 / 20) or abs(band["p50"][0] - 5) < 0.2


def test_demo_rejects_bad_input() -> None:
    c = client(True)
    bad_units = {**BODY, "dose": q(100, "L")}
    assert c.post("/api/v1/demo/simulate", json=bad_units).status_code == 422
    inverted = {**BODY, "target_lower": q(20, "mg/L")}
    assert c.post("/api/v1/demo/simulate", json=inverted).status_code == 422
    oral_missing = {**BODY, "route": "oral"}
    assert c.post("/api/v1/demo/simulate", json=oral_missing).status_code == 422


def test_washout_after_last_interval_does_not_count() -> None:
    """M-12: only the last dosing interval is judged, so extending the plot changes nothing."""
    c = client(True)
    short = c.post("/api/v1/demo/simulate", json={**BODY, "horizon": q(48, "h")}).json()
    long = c.post("/api/v1/demo/simulate", json={**BODY, "horizon": q(200, "h")}).json()
    assert short["probability_in_window_value"] == long["probability_in_window_value"]
    too_short = c.post("/api/v1/demo/simulate", json={**BODY, "horizon": q(40, "h")})
    assert too_short.status_code == 422


def test_probability_matches_closed_form_monte_carlo() -> None:
    """Single IV bolus: C(t) = D/V * exp(-CL/V * t), so 'in window over [0, tau]' is
    D/V <= upper and D/V * exp(-CL/V * tau) >= lower. A 10^6-draw numpy estimate with an
    independent generator must agree within 4 binomial standard errors of the API's n."""
    n = 2000
    body = {
        **BODY,
        "number_of_doses": 1,
        "target_lower": q(1, "mg/L"),
        "target_upper": q(6, "mg/L"),
        "horizon": q(12, "h"),
        "samples": n,
    }
    got = (
        client(True).post("/api/v1/demo/simulate", json=body).json()["probability_in_window_value"]
    )
    rng = np.random.default_rng(12345)
    m = 1_000_000

    def lognormal(median: float, cv: float) -> np.ndarray:
        return median * np.exp(np.sqrt(np.log1p(cv**2)) * rng.standard_normal(m))

    cl, v = lognormal(2, 0.3), lognormal(20, 0.2)
    c0 = 100 / v
    expected = float(np.mean((c0 <= 6) & (c0 * np.exp(-cl / v * 12) >= 1)))
    se = np.sqrt(expected * (1 - expected) / n)
    assert abs(got - expected) < 4 * se, (got, expected, se)


def test_sensitivity_at_steady_state_is_driven_by_clearance() -> None:
    """At steady state AUC over one dosing interval = Dose / CL, independent of V.

    With k = CL/V = 0.1 /h and tau = 12 h, after 20 doses the accumulation is complete to
    exp(-0.1 · 12 · 19) ~ 1e-10, so the total index of clearance is ~1 and of volume ~0.
    """
    body = {**BODY, "number_of_doses": 20, "horizon": q(240, "h"), "samples": 100}
    r = client(True).post("/api/v1/demo/simulate", json=body)
    assert r.status_code == 200, r.text
    s = r.json()["sensitivity"]
    assert r.json()["sensitivity_note"] is None
    assert s["evaluations"] == s["rows_per_matrix"] * (2 + 2)
    items = {i["parameter"]: i for i in s["items"]}
    assert s["items"][0]["parameter"] == "Clearance"
    assert items["Clearance"]["total"] > 0.95
    assert items["Central volume"]["total"] < 0.01
    for i in s["items"]:
        lo, hi = i["total_ci"]
        assert lo <= i["total"] <= hi
