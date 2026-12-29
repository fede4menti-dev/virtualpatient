"""The effect endpoint: a concentration curve turned into an effect, with its spread.

Every number on this screen is typed in by the reader; none comes from the evidence base,
because no drug in the knowledge base has a sourced PD model yet. So every answer is grade D
and says so, and the endpoint's job is to be exactly as honest about that as the other
expert screens are.

Covers: REQ-044, REQ-050, REQ-105
"""

from __future__ import annotations

import math
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.settings import Settings

SETTINGS = Settings(
    oidc_issuer="i", oidc_audience="a", oidc_jwks_url="http://x/jwks", demo_mode=True
)


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app(SETTINGS, resolve_key=lambda _t: None))  # type: ignore[arg-type,return-value]


def q(value: float, unit: str) -> dict[str, Any]:
    return {"value": value, "unit": unit}


def emax_request(**over: Any) -> dict[str, Any]:
    """A one-compartment IV regimen with a plain Emax effect. Arbitrary numbers, not a drug."""
    body: dict[str, Any] = {
        "route": "iv_bolus",
        "dose": q(100, "mg"),
        "interval": q(12, "h"),
        "number_of_doses": 4,
        "clearance": {"median": q(5, "L/h"), "cv": q(0.3, "dimensionless")},
        "volume": {"median": q(50, "L"), "cv": q(0.2, "dimensionless")},
        "horizon": q(48, "h"),
        # An odd count, so the median is one simulated patient and not the average of two:
        # the effect is not linear in the concentration, so averaging two patients' effects
        # is not the effect of their average, and the hand check below would miss by a
        # little for no interesting reason.
        "samples": 101,
        "seed": 1,
        "effect": {
            "kind": "sigmoid_emax",
            "effect_unit": "mmHg",
            "e0": 120.0,
            "emax": -40.0,
            "ec50": q(1.0, "mg/L"),
            "hill": q(1.0, "dimensionless"),
        },
    }
    body.update(over)
    return body


def run(client: TestClient, body: dict[str, Any]) -> dict[str, Any]:
    r = client.post("/api/v1/demo/pd", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def test_a_plain_emax_effect_matches_the_formula_by_hand(client: TestClient) -> None:
    """At the median concentration the median effect is E0 + Emax·C/(EC50 + C).

    Not a tautology: the endpoint runs the PK engine, samples 100 patients, takes the
    median of the effect curve and the median of the concentration curve separately. The
    two medians agree only because the effect is monotone in the concentration, which is
    the property the screen's reading of the band rests on.
    """
    out = run(client, emax_request())
    i = out["times"].index(max(t for t in out["times"] if t <= 1.0))
    c = out["concentration"]["p50"][i]
    e = out["effect"]["p50"][i]
    assert e == pytest.approx(120.0 - 40.0 * c / (1.0 + c), rel=1e-6)


def test_the_effect_carries_its_own_unit_and_never_borrows_the_drug_s(
    client: TestClient,
) -> None:
    out = run(client, emax_request())
    assert out["effect"]["unit"] == "mmHg"
    assert out["concentration"]["unit"] == "mg/L"


def test_an_effect_that_falls_with_concentration_never_rises_above_the_baseline(
    client: TestClient,
) -> None:
    """A negative Emax lowers the effect and nothing else.

    Not the baseline at time zero: an IV bolus is already at its peak then, so the effect
    starts at its lowest. What must hold is that the effect never goes above E0, that it
    does go below it, and that it climbs back towards E0 as the drug washes out.
    """
    out = run(client, emax_request())
    e = out["effect"]["p50"]
    assert max(e) <= 120.0 + 1e-9
    assert min(e) < 120.0
    assert e[-1] > e[0]


def test_every_answer_is_grade_d_and_says_the_numbers_were_typed_in(
    client: TestClient,
) -> None:
    out = run(client, emax_request())
    assert out["grade"] == "D"
    codes = {r["code"] for r in out["grade_reasons"]}
    assert "USER_SUPPLIED_PARAMETERS" in codes
    assert "NO_VALIDATED_MODEL" in codes
    assert any("typed" in r["message"] for r in out["grade_reasons"])


def test_the_spread_comes_from_the_pk_parameters_and_is_never_a_single_line(
    client: TestClient,
) -> None:
    out = run(client, emax_request())
    lo, mid, hi = (out["effect"][k] for k in ("p05", "p50", "p95"))
    assert all(a <= b <= c for a, b, c in zip(lo, mid, hi, strict=True))
    # Somewhere in the curve the band must be wider than nothing, or the screen is lying
    # about uncertainty.
    assert max(c - a for a, c in zip(lo, hi, strict=True)) > 0


def test_an_effect_compartment_lags_behind_the_plasma(client: TestClient) -> None:
    """Covers: REQ-044"""
    body = emax_request()
    body["effect"]["ke0"] = q(0.2, "1/h")
    out = run(client, body)
    c = out["concentration"]["p50"]
    e = out["effect_site"]["p50"]
    assert e is not None
    # The plasma peaks at the first dose; the effect site, filling at ke0, peaks later.
    assert c.index(max(c)) < e.index(max(e))
    # And it never overshoots the plasma peak.
    assert max(e) < max(c)


def test_the_effect_site_is_absent_when_no_ke0_is_given(client: TestClient) -> None:
    out = run(client, emax_request())
    assert out["effect_site"] is None


@pytest.mark.parametrize("kind", ["I", "II", "III", "IV"])
def test_each_indirect_response_model_moves_the_right_way(client: TestClient, kind: str) -> None:
    """Covers: REQ-044

    I and IV push the response below its baseline, II and III above it: that is what the
    four models of Dayneka, Garg & Jusko mean, and a screen that mixed them up would show
    a drug raising what it lowers.
    """
    body = emax_request()
    body["effect"] = {
        "kind": "indirect_response",
        "indirect_kind": kind,
        "effect_unit": "ng/mL",
        "kin": 10.0,
        "kout": q(0.5, "1/h"),
        "max_effect": q(0.8, "dimensionless"),
        "c50": q(1.0, "mg/L"),
    }
    out = run(client, body)
    baseline = out["effect"]["p50"][0]
    assert baseline == pytest.approx(10.0 / 0.5)
    moved = out["effect"]["p50"][1:]
    if kind in ("I", "IV"):
        assert min(moved) < baseline
        assert max(moved) <= baseline * (1 + 1e-9)
    else:
        assert max(moved) > baseline
        assert min(moved) >= baseline * (1 - 1e-9)


def test_the_baseline_of_an_indirect_response_is_named_as_kin_over_kout(
    client: TestClient,
) -> None:
    body = emax_request()
    body["effect"] = {
        "kind": "indirect_response",
        "indirect_kind": "I",
        "effect_unit": "ng/mL",
        "kin": 10.0,
        "kout": q(0.5, "1/h"),
        "max_effect": q(0.8, "dimensionless"),
        "c50": q(1.0, "mg/L"),
    }
    out = run(client, body)
    assert "kin / kout" in out["effect_explanation"]
    assert "20 ng/mL" in out["effect_explanation"]


def test_the_same_seed_gives_the_same_numbers(client: TestClient) -> None:
    a = run(client, emax_request())
    b = run(client, emax_request())
    assert a["effect"]["p50"] == b["effect"]["p50"]


def test_a_different_seed_gives_different_numbers(client: TestClient) -> None:
    a = run(client, emax_request())
    b = run(client, emax_request(seed=2))
    assert a["effect"]["p50"] != b["effect"]["p50"]


REFUSALS: list[tuple[str, dict[str, Any], str]] = [
    (
        "an EC50 of zero",
        {"effect": {"ec50": q(0, "mg/L")}},
        "EC50",
    ),
    (
        "a Hill coefficient of zero",
        {"effect": {"hill": q(0, "dimensionless")}},
        "Hill",
    ),
    (
        "a negative ke0",
        {"effect": {"ke0": q(-1, "1/h")}},
        "ke0",
    ),
    (
        "an Imax above one",
        {
            "effect": {
                "kind": "indirect_response",
                "indirect_kind": "I",
                "kin": 10.0,
                "kout": q(0.5, "1/h"),
                "max_effect": q(1.5, "dimensionless"),
                "c50": q(1.0, "mg/L"),
            }
        },
        "Imax",
    ),
    (
        "a horizon shorter than the regimen",
        {"horizon": q(6, "h")},
        "horizon",
    ),
]


@pytest.mark.parametrize(("what", "change", "word"), REFUSALS, ids=[r[0] for r in REFUSALS])
def test_a_bad_number_is_refused_in_words_a_reader_can_act_on(
    client: TestClient, what: str, change: dict[str, Any], word: str
) -> None:
    """Covers: REQ-105"""
    body = emax_request()
    for key, value in change.items():
        if key == "effect" and isinstance(value, dict):
            # A change that names another kind of effect model replaces the block; one that
            # does not is a single bad number inside the Emax block.
            if "kind" in value:
                value.setdefault("effect_unit", "ng/mL")
                body["effect"] = value
            else:
                body["effect"].update(value)
        else:
            body[key] = value
    r = client.post("/api/v1/demo/pd", json=body)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    text = detail if isinstance(detail, str) else str(detail)
    assert word.lower() in text.lower(), text
    for leak in ("Traceback", "pydantic", "ValueError", "{"):
        assert leak not in text, text


def test_the_formula_is_shown_with_the_numbers_that_were_used(client: TestClient) -> None:
    out = run(client, emax_request())
    assert "E0 + Emax" in out["effect_explanation"]
    assert "120 mmHg" in out["effect_explanation"]
    assert "1 mg/L" in out["effect_explanation"]


def test_the_assumptions_behind_the_library_and_the_screen_are_named(
    client: TestClient,
) -> None:
    out = run(client, emax_request())
    # A-0034 is the library's own forms; A-0047 is what this screen does with them (the
    # effect's unit is a label, the effect site starts empty, the band is PK spread only).
    assert out["assumptions"] == ["A-0034", "A-0047"]


def test_the_times_cover_the_whole_regimen(client: TestClient) -> None:
    out = run(client, emax_request())
    assert out["times"][0] == 0
    assert math.isclose(out["times"][-1], 48.0)
    assert out["times_unit"] == "h"
    assert len(out["times"]) == len(out["effect"]["p50"])
