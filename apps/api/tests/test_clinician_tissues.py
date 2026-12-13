"""Doctor screen: every organ's level, in the screen's unit, with the first hour after each
dose marked (body map, SPEC §11.3 item 5).

Covers: REQ-086, REQ-080, REQ-010
"""

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vp_api import create_app
from vp_api.settings import Settings
from vp_units import quantity

DRAFTS = Path(__file__).resolve().parents[3] / "kb" / "drafts"
SIM = "/api/v1/demo/clinician/simulate"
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


def run(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "sex": "female",
        "age": q(45, "year"),
        "creatinine": q(70, "umol/L"),
        "exclusions": [],
        "confirmed_none": True,
        "drug": "midazolam",
        "route": "iv_bolus",
        "dose": q(1, "mg"),
        "number_of_doses": 1,
    }
    body.update(over)
    r = CLIENT.post(SIM, json=body)
    assert r.status_code == 200, r.text
    return dict(r.json())


@pytest.fixture(scope="module")
def two_boluses() -> dict[str, Any]:
    return run(number_of_doses=2, interval=q(4, "h"))


@pytest.fixture(scope="module")
def infusion() -> dict[str, Any]:
    return run(route="iv_infusion", infusion_duration=q(2, "h"))


def test_every_organ_in_the_screen_unit(two_boluses: dict[str, Any]) -> None:
    d = two_boluses
    t = d["tissues"]
    assert [x["tissue"] for x in t["levels"]] == [x["name"] for x in d["detail"]["tissues"]]
    assert len(t["levels"]) == 11
    assert len(t["early"]) == len(d["times"])
    factor = quantity(1, "mg/L").to("ug/L").magnitude
    for level, raw in zip(t["levels"], d["detail"]["tissues"], strict=True):
        band = level["band"]
        assert band["unit"] == d["plasma"]["unit"] == "ug/L"
        assert level["kp"] == raw["kp"]
        for key in ("p05", "p50", "p95"):
            assert len(band[key]) == len(d["times"])
            assert band[key] == pytest.approx([v * factor for v in raw["curve"][key]], rel=1e-12)
        assert all(
            lo <= mid <= hi
            for lo, mid, hi in zip(band["p05"], band["p50"], band["p95"], strict=True)
        )


def test_first_hour_after_each_bolus_is_marked(two_boluses: dict[str, Any]) -> None:
    times, early = two_boluses["times"], two_boluses["tissues"]["early"]
    for t, e in zip(times, early, strict=True):
        assert e == (0 <= t < 1 or 4 <= t < 5), t
    assert any(early)
    assert not all(early)


def test_infusion_marked_until_an_hour_after_it_ends(infusion: dict[str, Any]) -> None:
    for t, e in zip(infusion["times"], infusion["tissues"]["early"], strict=True):
        assert e == (t < 3), t


def test_note_says_what_an_organ_level_is(two_boluses: dict[str, Any]) -> None:
    note = two_boluses["tissues"]["note"]
    assert "not the level at the drug's site of action" in note
    assert "A-0016" in note
    assert "measured levels" not in note


def test_a_fatty_organ_holds_more_than_plasma_late(two_boluses: dict[str, Any]) -> None:
    """Sanity, not validation: at the last time, an organ with Kp > 1 sits above plasma."""
    d = two_boluses
    plasma_last = d["plasma"]["p50"][-1]
    for level in d["tissues"]["levels"]:
        if level["kp"] > 2:
            assert level["band"]["p50"][-1] > plasma_last, level["tissue"]
