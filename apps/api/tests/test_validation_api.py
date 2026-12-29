"""The validation endpoint the Validation screen reads.

Covers: REQ-060, REQ-061, REQ-023

The point of these is that the screen and the build are held to the same figure. The
endpoint and apps/api/tests/test_midazolam_validation.py both go through
vp_validation.runner.compare and both read the baseline through
vp_validation.acceptance.baseline_gmfe, so a drift between the page and CI is not a thing
that can quietly happen.
"""

import pathlib

import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.demo_server import demo_settings
from vp_validation.acceptance import FRACTION_WITHIN_2_FOLD, TWO_FOLD, baseline_gmfe

KB = pathlib.Path(__file__).resolve().parents[3] / "kb" / "drafts"
URL = "/api/v1/demo/validation"


@pytest.fixture(scope="module")
def body() -> dict:
    client = TestClient(create_app(demo_settings(KB)))
    response = client.get(URL)
    assert response.status_code == 200, response.text
    return response.json()


def test_it_reports_on_real_studies_not_an_empty_shell(body: dict) -> None:
    assert len(body["arms"]) >= 3
    studies = {a["study"] for a in body["arms"]}
    assert len(studies) == len(body["arms"]), "one row per study, not one study repeated"
    for arm in body["arms"]:
        assert arm["observed"] > 0
        assert arm["predicted"] > 0
        assert arm["n_subjects"] >= 1
        assert arm["unit"] == "ug*h/L"


def test_the_screen_and_the_build_read_the_same_baseline(body: dict) -> None:
    assert body["baseline_gmfe"] == pytest.approx(baseline_gmfe("midazolam"))
    assert body["gmfe"] == pytest.approx(body["baseline_gmfe"], rel=0.05)


def test_the_acceptance_rules_it_reports_are_the_ones_in_force(body: dict) -> None:
    assert body["acceptance"]["two_fold"] == TWO_FOLD
    assert body["acceptance"]["fraction_within_two_fold"] == FRACTION_WITHIN_2_FOLD
    assert body["accepted"] is (body["fraction_within_two_fold"] >= FRACTION_WITHIN_2_FOLD)


def test_every_fold_matches_its_own_ratio(body: dict) -> None:
    """The screen shows both; they must describe the same arm."""
    for arm in body["arms"]:
        expected = max(arm["ratio"], 1.0 / arm["ratio"])
        assert arm["fold"] == pytest.approx(expected)
        assert arm["within_two_fold"] is (arm["fold"] <= TWO_FOLD)


def test_the_whole_blood_arm_says_so_and_says_it_was_converted(body: dict) -> None:
    """A reader has to be able to see which row was not measured in plasma."""
    blood = [a for a in body["arms"] if a["matrix"] == "whole_blood"]
    assert len(blood) == 1, "exactly one of these studies sampled whole blood"
    assert blood[0]["converted"] is True
    assert all(a["converted"] is False for a in body["arms"] if a["matrix"] == "plasma")


def test_the_direction_of_the_error_is_reported_not_just_its_size(body: dict) -> None:
    assert body["bias"] in {"low", "high", "mixed"}
    ratios = [a["ratio"] for a in body["arms"]]
    if all(r < 1 for r in ratios):
        assert body["bias"] == "low"
    elif all(r > 1 for r in ratios):
        assert body["bias"] == "high"
    else:
        assert body["bias"] == "mixed"


def test_what_was_left_out_is_listed_with_a_reason(body: dict) -> None:
    """An arm missing without explanation is how a validation set flatters itself."""
    assert len(body["excluded"]) >= 1
    for reason in body["excluded"]:
        assert len(reason) > 40, "a reason, not a label"
    assert any("oral" in r for r in body["excluded"])


def test_the_caveats_say_what_this_is_not(body: dict) -> None:
    assert len(body["caveats"]) >= 4
    joined = " ".join(body["caveats"]).lower()
    for expected in ("2-fold", "low", "reference body"):
        assert expected in joined


def test_the_reference_body_is_stated_because_it_is_not_the_subjects(body: dict) -> None:
    text = body["reference_body"]
    assert "30 years" in text
    assert "L/h" in text, "the clearance behind every prediction is on the page"


def test_the_bands_spec_asks_for_are_reported(body: dict) -> None:
    assert set(body["bands"]) == {"1.25", "1.5", "2"}
    shares = [body["bands"][k] for k in ("1.25", "1.5", "2")]
    assert shares == sorted(shares), "a wider band cannot hold a smaller share"


def test_the_between_study_spread_is_reported(body: dict) -> None:
    """How well any model could do here is bounded by how much the studies disagree."""
    assert body["between_study_spread"] > 1.0


def test_without_the_observed_bundle_the_screen_is_not_offered_at_all(tmp_path) -> None:
    """Better no page than a validation page with nothing behind it."""
    settings = demo_settings(KB)
    stripped = type(settings)(**{**settings.__dict__, "observed_bundle": None})
    client = TestClient(create_app(stripped))
    assert client.get(URL).status_code == 404
