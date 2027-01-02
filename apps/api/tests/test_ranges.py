"""The ranges a screen shows beside an input come from records, with their source.

Covers: REQ-102
"""

from pathlib import Path

from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.clinician import OBSERVATION_HOURS, SAMPLES
from vp_api.demo import MAX_DOSES, MAX_SAMPLES
from vp_api.demo_server import demo_settings
from vp_api.pbpk_demo import MAX_HORIZON_H, MIN_SAMPLES, max_simulated_hours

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
    kinds = {r["kind"] for r in _fields()["age"]}
    # The model's own range, and this app's input check, both; never a "usual range",
    # which would read as a statement about healthy people.
    assert kinds == {"validity", "plausible"}
    for age in _fields()["age"]:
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


def test_the_request_size_limits_reach_the_screens() -> None:
    """A box shows what the engine will take, instead of the reader finding out by refusal.

    Covers: REQ-102
    """
    by_field = {name: rs for name, rs in _fields().items()}
    for name in ("number_of_doses", "samples", "horizon"):
        assert name in by_field, f"{name} has no range for its box"
        (only,) = by_field[name]
        assert only["kind"] == "plausible"
        assert "not a clinical range" in only["source"]
    # The numbers are the ones the engine enforces, not a second copy.
    assert by_field["number_of_doses"][0]["high"] == float(MAX_DOSES)
    assert by_field["samples"][0]["low"] == float(MIN_SAMPLES)
    assert by_field["samples"][0]["high"] == float(MAX_SAMPLES)
    assert by_field["horizon"][0]["high"] == float(MAX_HORIZON_H)


def test_the_window_the_screen_works_the_span_out_from_is_the_one_the_server_uses() -> None:
    """The served observation window is the server's own, not a second copy of it.

    The doctor screen works out how many hours a course will ask for, so it can say a course
    is too long before the click instead of after it (docs/FAULT_LIST.md F-245). That sum needs
    the window the server watches for after the last dose. Written down on the screen it would
    be a second copy of a number only the server knows, so it is served; this fails if the two
    ever part company.
    """
    (served,) = _fields()["observation_window"]
    assert served["low"] == served["high"] == float(OBSERVATION_HOURS)
    assert served["unit"] == "h"


def test_the_longest_window_served_is_the_one_the_engine_enforces() -> None:
    """And the cap the screen compares that span against is the engine's own.

    Covers the other half of the same sum: a screen that refused what the server accepts would
    be worse than the fault it fixes.
    """
    (served,) = _fields()["simulated_window"]
    assert served["high"] == float(max_simulated_hours(SAMPLES))
