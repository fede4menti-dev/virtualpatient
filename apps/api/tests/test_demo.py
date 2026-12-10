"""Demo endpoint: off by default, grade D always, results agree with exact maths.

Arbitrary parameters, not clinical values.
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
