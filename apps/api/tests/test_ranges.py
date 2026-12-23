"""The ranges a screen shows beside an input come from records, with their source.

Covers: REQ-102
"""

from pathlib import Path

from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.demo_server import demo_settings

ROOT = Path(__file__).resolve().parents[3]
CLIENT = TestClient(create_app(demo_settings(ROOT / "kb" / "drafts")))


def _fields() -> dict[str, list[dict]]:
    r = CLIENT.get("/api/v1/demo/ranges")
    assert r.status_code == 200
    return {f["field"]: f["ranges"] for f in r.json()["fields"]}


def test_serum_creatinine_carries_both_sexes_with_their_source() -> None:
    ranges = [r for r in _fields()["serum_creatinine"] if r["kind"] == "reference"]
    assert {r["qualifier"] for r in ranges} == {"men", "women"}
    for r in ranges:
        assert r["unit"] == "umol/L"
        assert r["low"] < r["high"]
        assert r["source"]
        assert r["source_locator"]


def test_the_age_range_is_the_models_validity_not_a_usual_range() -> None:
    (age,) = _fields()["age"]
    assert age["kind"] == "validity"
    assert age["unit"] == "years"
    assert age["low"] <= age["high"]


def test_weight_and_height_are_served_for_both_sexes() -> None:
    fields = _fields()
    for name in ("weight", "height"):
        usual = [r for r in fields[name] if r["kind"] == "reference"]
        assert {r["qualifier"] for r in usual} == {"men", "women"}


def test_the_note_says_what_a_usual_range_is_and_is_not() -> None:
    note = CLIENT.get("/api/v1/demo/ranges").json()["note"]
    assert "does not stop a simulation" in note


def test_nothing_is_served_for_a_field_with_no_sourced_range() -> None:
    assert "fraction_unbound" not in _fields()


def test_a_mistyped_value_is_caught_by_a_limit_marked_as_the_apps_own() -> None:
    (accepted,) = [r for r in _fields()["serum_creatinine"] if r["kind"] == "plausible"]
    assert accepted["high"] < 999999  # the typo a tester actually made
    assert "not a clinical range" in accepted["source"]
