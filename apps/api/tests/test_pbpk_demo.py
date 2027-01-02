"""Whole-body PBPK demo endpoint: off unless configured, grade D, agrees with the engine.

Drug values and GFR here are arbitrary test inputs, not clinical values. The body is the
sourced reference adult (draft records).

Covers: REQ-040, REQ-050, REQ-003, REQ-086
"""

from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.ranges import ACCEPTED
from vp_api.settings import Settings
from vp_audit import SolverMethod, SolverSettings
from vp_evidence.drafts import load_bundle
from vp_patient.coefficients import DraftBundleSource
from vp_patient.reference_body import reference_body
from vp_pk import Regimen, simulate
from vp_pk.pbpk import (
    VENOUS,
    DrugDisposition,
    RenalHandling,
    build_model,
    iv_bolus,
    physiology_from_reference,
)
from vp_units import Dimension, quantity, quantity_array

BUNDLE = Path(__file__).resolve().parents[3] / "kb" / "drafts" / "physiology_adult_reference.json"
TISSUES = ["lung", "liver", "gut", "kidney", "brain", "heart", "muscle", "adipose", "skin", "bone"]
TISSUES.append("gonads")


def client(*, demo: bool = True, bundle: bool = True) -> TestClient:
    s = Settings(
        oidc_issuer="i",
        oidc_audience="a",
        oidc_jwks_url="http://x/jwks",
        demo_mode=demo,
        physiology_bundle=str(BUNDLE) if bundle else None,
    )
    return TestClient(create_app(s, resolve_key=lambda _t: None))  # type: ignore[arg-type,return-value]


def q(v: float, u: str) -> dict[str, object]:
    return {"value": v, "unit": u}


def request(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "sex": "male",
        "age": q(45, "year"),
        "gfr": q(100, "mL/min"),
        "drug": {
            "fu": q(0.3, "dimensionless"),
            "blood_plasma_ratio": q(0.8, "dimensionless"),
            "kp": {t: q(1.0 + 0.25 * i, "dimensionless") for i, t in enumerate(TISSUES)},
            "hepatic_intrinsic_clearance": {
                "median": q(40, "L/h"),
                "cv": q(0.3, "dimensionless"),
            },
            "renal_secretion": q(0, "L/h"),
            "fraction_reabsorbed": q(0, "dimensionless"),
        },
        "route": "iv_bolus",
        "dose": q(100, "mg"),
        "interval": q(12, "h"),
        "number_of_doses": 3,
        "horizon": q(48, "h"),
        "samples": 60,
        "seed": 7,
    }
    body.update(over)
    return body


def post(body: dict[str, Any]) -> Any:
    return client().post("/api/v1/demo/pbpk", json=body)


def test_off_unless_demo_mode_and_bundle() -> None:
    assert client(demo=False).post("/api/v1/demo/pbpk", json=request()).status_code == 404
    assert client(bundle=False).post("/api/v1/demo/pbpk", json=request()).status_code == 404


def test_runs_grade_d_with_all_reasons_and_ordered_bands() -> None:
    r = post(request(target_lower=q(0.5, "mg/L"), target_upper=q(20, "mg/L")))
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["grade"] == "D"
    assert {g["code"] for g in d["grade_reasons"]} == {
        "DEMO_USER_PARAMETERS",
        "REFERENCE_BODY_UNVERIFIED",
        "REFERENCE_INDIVIDUAL_NOT_SCALED",
        "MODEL_NOT_VALIDATED",
    }
    p05, p50, p95 = (np.array(d["plasma"][k]) for k in ("p05", "p50", "p95"))
    assert np.all(p05 <= p50)
    assert np.all(p50 <= p95)
    assert sorted(t["name"] for t in d["tissues"]) == sorted(TISSUES)
    for t in d["tissues"]:
        c = t["curve"]
        assert np.all(np.array(c["p05"]) <= np.array(c["p50"]))
        assert np.all(np.array(c["p50"]) <= np.array(c["p95"]))
        assert max(c["p50"]) == t["median_cmax_mg_per_l"]
    assert d["body"]["interpolated_between"] == [40, 50]
    assert d["body"]["all_verified"] is False
    lo, hi = d["probability_ci"]
    assert 0 <= lo <= hi <= 1
    assert d["worst_numerical_error"] < 1e-4


def test_derived_numbers_follow_their_formulas() -> None:
    d = post(request()).json()
    der = {x["name"]: x["value"] for x in d["derived"]}
    tissues = {t["name"]: t for t in d["tissues"]}
    flows = [t["blood_flow_l_per_h"] for t in d["tissues"] if t["blood_flow_l_per_h"]]
    assert der["Cardiac output"] == pytest.approx(sum(flows), rel=1e-12)
    q_h = tissues["liver"]["blood_flow_l_per_h"] + tissues["gut"]["blood_flow_l_per_h"]
    assert der["Hepatic blood flow"] == pytest.approx(q_h, rel=1e-12)
    fu_b = 0.3 / 0.8
    assert der["Hepatic blood clearance (well-stirred)"] == pytest.approx(
        q_h * fu_b * 40 / (q_h + fu_b * 40), rel=1e-12
    )
    v_blood = d["body"]["arterial_volume_l"] + d["body"]["venous_volume_l"]
    vss = 0.8 * v_blood + sum(t["volume_l"] * t["kp"] for t in d["tissues"])
    assert der["Volume of distribution at steady state (plasma)"] == pytest.approx(vss)
    q_k = tissues["kidney"]["blood_flow_l_per_h"]
    x = 0.3 * 6.0 / 0.8  # 100 mL/min = 6 L/h
    assert der["Renal blood clearance"] == pytest.approx(q_k * x / (q_k + x), rel=1e-12)


def test_near_zero_spread_matches_the_engine_directly() -> None:
    body = request()
    body["drug"]["hepatic_intrinsic_clearance"]["cv"] = q(1e-6, "dimensionless")
    d = post(body).json()
    p05, p50, p95 = (np.array(d["plasma"][k]) for k in ("p05", "p50", "p95"))
    assert np.allclose(p05, p95, rtol=1e-5, atol=1e-9)
    bundle = load_bundle(BUNDLE)
    ref = reference_body(
        DraftBundleSource(bundle),
        [r.key for r in bundle.records],
        "male",
        quantity(45, "year", Dimension.TIME),
    )
    phys = physiology_from_reference(ref, quantity(6, "L/h"))
    drug = DrugDisposition(
        fu=quantity(0.3, "dimensionless"),
        blood_plasma_ratio=quantity(0.8, "dimensionless"),
        kp={t: quantity(1.0 + 0.25 * i, "dimensionless") for i, t in enumerate(TISSUES)},
        hepatic_intrinsic_clearance=quantity(40, "L/h"),
        renal=RenalHandling(
            secretion_clearance=quantity(0, "L/h"),
            fraction_reabsorbed=quantity(0, "dimensionless"),
        ),
    )
    reg = Regimen(
        doses=tuple(iv_bolus(quantity(12 * i, "h"), quantity(100, "mg")) for i in range(3))
    )
    t = quantity_array(np.array(d["times"]), "h")
    s = SolverSettings(method=SolverMethod.LSODA, rtol=1e-9, atol=1e-12, solver_units="mg_L_h")
    direct = simulate(build_model(phys, drug), reg, t, s).concentrations[VENOUS]
    plasma = direct.to("mg/L").magnitude / 0.8
    assert np.allclose(p50, plasma, rtol=1e-4, atol=1e-7)


def test_no_elimination_settles_at_dose_over_vss() -> None:
    body = request(gfr=q(0, "mL/min"), number_of_doses=1, interval=q(1, "h"), horizon=q(600, "h"))
    body["drug"]["hepatic_intrinsic_clearance"] = {
        "median": q(1e-9, "L/h"),
        "cv": q(1e-6, "dimensionless"),
    }
    d = post(body).json()
    vss = {x["name"]: x["value"] for x in d["derived"]}[
        "Volume of distribution at steady state (plasma)"
    ]
    assert d["plasma"]["p50"][-1] == pytest.approx(100 / vss, rel=1e-5)


def test_oral_reports_bioavailability() -> None:
    body = request(
        route="oral",
        oral={
            "absorption_rate": {"median": q(1.0, "1/h"), "cv": q(0.2, "dimensionless")},
            "fa": q(0.9, "dimensionless"),
            "fg": q(0.7, "dimensionless"),
        },
    )
    d = post(body).json()
    der = {x["name"]: x["value"] for x in d["derived"]}
    assert der["Oral bioavailability"] == pytest.approx(0.9 * 0.7 * der["Hepatic availability"])
    assert d["plasma"]["p50"][0] == 0.0


@pytest.mark.parametrize("years", [25, 101])
def test_age_outside_reference_range_is_blocked(years: float) -> None:
    r = post(request(age=q(years, "year")))
    assert r.status_code == 422
    assert "BLOCKED" in r.text


def test_every_tissue_needs_a_kp() -> None:
    body = request()
    del body["drug"]["kp"]["adipose"]
    body["drug"]["kp"]["spleen"] = q(1, "dimensionless")
    r = post(body)
    assert r.status_code == 422
    assert "adipose" in r.text
    assert "spleen" in r.text


def test_oral_values_only_with_oral_route() -> None:
    assert post(request(route="oral")).status_code == 422


def test_an_absurd_horizon_is_refused_in_words() -> None:
    """114,000 years is a slipped keystroke, not a window to simulate.

    It used to run, return grade D and draw a blank chart presented as a result
    (docs/FAULT_LIST.md F-067).

    Covers: REQ-104
    """
    r = post(request(horizon=q(1_000_000_000, "h")))
    assert r.status_code == 422
    said = r.json()["detail"]
    assert "8760 hours" in said
    assert "one year" in said
    assert "1,000,000,000" in said


def test_no_between_patient_spread_is_refused_in_words_not_with_a_500() -> None:
    """A CV of zero is a question the app cannot answer, so it must say so (F-226).

    A reader who types 0 into a variability box is asking for the typical-patient curve. The
    engine has no answer: ``LogNormal`` refuses a CV of zero because that is not a narrow
    distribution but no distribution. Before this, the refusal came out of an unguarded
    constructor as an HTTP 500, which the screen turns into "try again later" — advice that
    could never work. It must be a 422 whose words say what to do, and must not contain
    pydantic's or the engine's own phrasing (F-078, F-175).
    """
    drug = dict(request()["drug"])
    drug["hepatic_intrinsic_clearance"] = {"median": q(40, "L/h"), "cv": q(0, "dimensionless")}
    r = post(request(drug=drug))
    assert r.status_code == 422, f"expected a worded refusal, got {r.status_code}"
    said = r.json()["detail"].lower()
    assert "zero" in said, said
    assert "variability" in said, said
    for leak in ("lognormal", "validation error", "pydantic", "traceback", "cv must be"):
        assert leak not in said, f"engine or library wording reached the reader: {said}"


def test_the_absorption_spread_is_refused_the_same_way() -> None:
    """The oral branch builds a second distribution, and it was outside the guard too."""
    body = request(route="oral")
    body["oral"] = {
        "absorption_rate": {"median": q(1.0, "1/h"), "cv": q(0, "dimensionless")},
        "fa": q(0.9, "dimensionless"),
        "fg": q(0.9, "dimensionless"),
    }
    r = post(body)
    assert r.status_code == 422, f"expected a worded refusal, got {r.status_code}"
    assert "zero" in r.json()["detail"].lower()


def test_the_variability_box_does_not_advertise_a_value_the_engine_refuses() -> None:
    """The advertised band promised 0 per cent while the engine rejected it (F-226)."""
    low, _high, _unit = ACCEPTED["cv_percent"]
    assert low > 0, "the accepted band still offers a CV of zero, which the engine refuses"


def test_a_value_the_model_will_not_take_is_not_reported_as_a_failure() -> None:
    """Nothing ran, so nothing failed: the reader is told which box, in their own words.

    A liver clearance of zero came back as "simulation failed: medianmedian must be a positive
    Quantity", which sent the reader looking for a broken app instead of at the box they had
    just typed in, and named neither the box nor anything they could act on
    (docs/FAULT_LIST.md F-248).
    """
    c = client()
    body = request()
    body["drug"]["hepatic_intrinsic_clearance"]["median"] = q(0, "L/h")
    r = c.post("/api/v1/demo/pbpk", json=body)
    assert r.status_code == 422
    said = r.json()["detail"]
    assert said.startswith("this cannot be simulated as entered:")
    assert "liver intrinsic clearance" in said
    assert "above zero" in said
    for leak in ("medianmedian", "Quantity", "validation error", "pydantic"):
        assert leak not in said


def test_the_other_distribution_names_itself_too() -> None:
    """Two distributions reach the same general class, so each says which it is (F-248)."""
    c = client()
    body = request(route="oral")
    body["oral"] = {
        "fa": q(1.0, "dimensionless"),
        "fg": q(1.0, "dimensionless"),
        "absorption_rate": {"median": q(0, "1/h"), "cv": q(0.3, "dimensionless")},
    }
    r = c.post("/api/v1/demo/pbpk", json=body)
    assert r.status_code == 422
    said = r.json()["detail"]
    assert "absorption rate" in said
    assert "liver intrinsic clearance" not in said


def test_a_name_with_a_colon_in_it_survives_the_refusal() -> None:
    """ "blood:plasma ratio" is one name; a space after every colon made it two (F-248)."""
    c = client()
    body = request()
    body["drug"]["blood_plasma_ratio"] = q(0, "dimensionless")
    r = c.post("/api/v1/demo/pbpk", json=body)
    assert r.status_code == 422
    said = r.json()["detail"]
    assert "blood:plasma ratio" in said
    assert "blood: plasma" not in said
    assert "dimensionless" not in said
