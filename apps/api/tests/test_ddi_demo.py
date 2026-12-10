"""DDI static demo endpoint against closed forms. Arbitrary numbers, not drug data.

Covers: REQ-042, REQ-003, REQ-052
"""

import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.settings import Settings

URL = "/api/v1/demo/ddi/static"


def client(demo: bool = True) -> TestClient:
    s = Settings(oidc_issuer="i", oidc_audience="a", oidc_jwks_url="http://x/jwks", demo_mode=demo)
    return TestClient(create_app(s, resolve_key=lambda _t: None))  # type: ignore[arg-type,return-value]


def q(v: float, u: str) -> dict[str, object]:
    return {"value": v, "unit": u}


BASE = {
    "fm": q(1, "dimensionless"),
    "fg": q(1, "dimensionless"),
    "inhibitor_liver": q(3, "umol/L"),
    "inhibitor_gut": q(0, "umol/L"),
}


def test_off_without_demo_mode() -> None:
    assert (
        client(False).post(URL, json={**BASE, "reversible": {"ki": q(1, "umol/L")}}).status_code
        == 404
    )


def test_reversible_classic_result() -> None:
    """fm = 1, Fg = 1: AUCR = 1 + [I]/Ki = 4."""
    d = client().post(URL, json={**BASE, "reversible": {"ki": q(1, "umol/L")}}).json()
    assert d["auc_ratio"] == pytest.approx(4)
    assert d["grade"] == "D"
    a_liver = next(f for f in d["factors"] if f["site"] == "liver" and f["symbol"] == "A")
    assert a_liver["value"] == pytest.approx(0.25)
    assert a_liver["given"] is True
    b_liver = next(f for f in d["factors"] if f["site"] == "liver" and f["symbol"] == "B")
    assert b_liver == {**b_liver, "value": 1.0, "given": False}


def test_units_are_converted_not_assumed() -> None:
    """Ki in nmol/L and [I] in umol/L give the same answer as both in umol/L."""
    body = {**BASE, "reversible": {"ki": q(1000, "nmol/L")}}
    assert client().post(URL, json=body).json()["auc_ratio"] == pytest.approx(4)


def test_mixed_mass_and_molar_refused() -> None:
    body = {**BASE, "reversible": {"ki": q(1, "mg/L")}}
    r = client().post(URL, json=body)
    assert r.status_code == 422
    assert "molecular weight" in r.text


def test_induction_lowers_auc() -> None:
    body = {
        **BASE,
        "fm": q(0.9, "dimensionless"),
        "fg": q(0.5, "dimensionless"),
        "inhibitor_gut": q(3, "umol/L"),
        "induction": {
            "emax": q(9, "dimensionless"),
            "ec50": q(1, "umol/L"),
            "d": q(1, "dimensionless"),
        },
    }
    d = client().post(URL, json=body).json()
    c = 1 + 9 * 3 / 4
    expected = 1 / (c * 0.5 + 0.5) / (c * 0.9 + 0.1)
    assert d["auc_ratio"] == pytest.approx(expected)
    assert "fall" in d["summary"]


def test_time_dependent_uses_site_specific_kdeg() -> None:
    body = {
        **BASE,
        "fg": q(0.5, "dimensionless"),
        "inhibitor_gut": q(3, "umol/L"),
        "time_dependent": {
            "kinact": q(0.06, "1/min"),
            "ki": q(1, "umol/L"),
            "kdeg_liver": q(0.0005, "1/min"),
            "kdeg_gut": q(0.0005, "1/min"),
        },
    }
    d = client().post(URL, json=body).json()
    lam = 0.06 * 3 / 4
    b = 0.0005 / (0.0005 + lam)
    expected = 1 / (b * 0.5 + 0.5) / b
    assert d["auc_ratio"] == pytest.approx(expected)


def test_no_mechanism_refused() -> None:
    r = client().post(URL, json=BASE)
    assert r.status_code == 422
    assert "at least one mechanism" in r.text
