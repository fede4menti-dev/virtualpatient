"""Derived-physiology preview: values explained, blocked or missing, never imputed.

Covers: REQ-031, REQ-004, REQ-025
"""

from pathlib import Path

from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.settings import Settings

BUNDLE = Path(__file__).resolve().parents[3] / "kb" / "drafts" / "patient_equations.json"


def client(*, demo: bool = True, bundle: bool = True) -> TestClient:
    s = Settings(
        oidc_issuer="i",
        oidc_audience="a",
        oidc_jwks_url="http://x/jwks",
        demo_mode=demo,
        draft_bundle=str(BUNDLE) if bundle else None,
    )
    return TestClient(create_app(s, resolve_key=lambda _t: None))  # type: ignore[arg-type]


def q(v: float, u: str) -> dict[str, object]:
    return {"value": v, "unit": u}


ADULT = {
    "sex": "male",
    "age": q(50, "year"),
    "height": q(170, "cm"),
    "weight": q(70, "kg"),
    "creatinine": q(88.4, "umol/L"),
    "acute_care": False,
    "qt": q(400, "ms"),
    "rr": q(0.8, "s"),
}


def items(body: dict[str, object]) -> dict[str, dict[str, object]]:
    r = client().post("/api/v1/demo/derive", json=body)
    assert r.status_code == 200, r.text
    return {i["key"]: i for i in r.json()["items"]}


def test_off_without_demo_mode() -> None:
    assert client(demo=False).post("/api/v1/demo/derive", json=ADULT).status_code == 404


def test_all_values_for_an_adult_with_units_and_grade_c() -> None:
    it = items(ADULT)
    assert it["bsa"]["value"] == "1.82 m²"
    assert it["bmi"]["value"] == "24.2 kg/m²"
    assert it["ffm"]["value"] == "54.5 kg"
    assert it["egfr"]["value"] == "92 mL/min"
    assert it["egfr"]["per"] == "per 1.73 m²"
    assert it["qtc"]["value"] == "431 ms"
    for k in ("bsa", "ffm", "egfr", "qtc"):
        assert it[k]["grade"] == "C"
        assert it[k]["records"], k
        assert it[k]["formula"]
        assert it[k]["citation"]


def test_missing_inputs_are_named_never_imputed() -> None:
    it = items({"sex": "female", "height": q(160, "cm")})
    assert it["bsa"]["status"] == "missing"
    assert it["bsa"]["missing"] == ["weight"]
    assert it["egfr"]["status"] == "missing"
    assert set(it["egfr"]["missing"]) == {"creatinine", "age", "acute care"}
    assert it["egfr"]["value"] is None


def test_child_egfr_is_blocked_with_reason() -> None:
    it = items({**ADULT, "age": q(12, "year")})
    assert it["egfr"]["status"] == "blocked"
    assert it["egfr"]["value"] is None
    assert "AGE_BELOW_VALIDATED_RANGE" in it["egfr"]["domain_reasons"][0]
    assert it["bsa"]["status"] == "ok"


def test_wrong_unit_is_rejected() -> None:
    r = client().post("/api/v1/demo/derive", json={**ADULT, "height": q(70, "kg")})
    assert r.status_code == 422
