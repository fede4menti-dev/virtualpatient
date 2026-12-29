"""The first layer-2 check in this project: a prediction against a published observation.

Covers: REQ-060, REQ-044

Everything else here is layer 1, numerical verification: does the code solve the equations
it claims to. This file asks the different and harder question of SPEC §10 layer 2: does
the answer match what was measured in people.

The observation is the source paper's own. Pouliquen et al. 2015 report, in their Results
under "Blood eosinophil dose response analysis": "the proportions of baseline blood
eosinophils remaining at week 12 were comparable in the 75 mg IV, 125 mg SC, and 250 mg SC
groups (0.14, 0.14, and 0.12, respectively)".

Two cautions, which are why the criterion is 2-fold and not tighter:

* Those proportions come from a SEPARATE analysis in the same paper, a non-linear Imax
  dose-response model fitted to the log10 change from baseline at week 12 (their Figure 5).
  They are not predictions of the time-course model this app runs, so agreement between
  the two is a check that two models of the same data agree, not a model against a raw
  measurement.
* Only the 75 mg arm was given into a vein. The 125 mg and 250 mg proportions are for doses
  given under the skin, which this app refuses to run because the paper's subcutaneous
  parameters carry an unmeasured bioavailability. They are not checked here.

The criterion is the project's own, from Q10 and ``vp_validation.acceptance``: a prediction
within 2-fold of the observation. Loosening it would need a recorded reason; tightening it
is welcome once there is a real measured series to check against.

"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.tests_support_published_pd import SETTINGS

#: Pouliquen et al. 2015, Results: proportion of baseline remaining at week 12, 75 mg IV.
OBSERVED_75_MG_IV = 0.14
WEEK_12_HOURS = 12 * 7 * 24
TWO_FOLD = 2.0


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app(SETTINGS, resolve_key=lambda _t: None))


#: Each dose is simulated once: 1,001 patients is slow, and the answer is deterministic.
_CACHE: dict[float, float] = {}


def _remaining_at_week_12(client: TestClient, dose_mg: float) -> float:
    if dose_mg in _CACHE:
        return _CACHE[dose_mg]
    r = client.post(
        "/api/v1/demo/published-pd",
        json={
            "model_id": "mepolizumab_eosinophils",
            "route": "iv_bolus",
            "dose": {"value": dose_mg, "unit": "mg"},
            # The study's own schedule: every 4 weeks for three doses (Table 1).
            "interval": {"value": 28, "unit": "day"},
            "number_of_doses": 3,
            "horizon": {"value": 140, "unit": "day"},
            "age": {"value": 42, "unit": "year"},
            "weight": {"value": 75, "unit": "kg"},
            # Enough samples that the median is not itself the thing being measured.
            "samples": 1001,
            "seed": 11,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    times, p50 = body["times"], body["response"]["p50"]
    i = min(range(len(times)), key=lambda k: abs(times[k] - WEEK_12_HOURS))
    assert abs(times[i] - WEEK_12_HOURS) < 24, "no output point near week 12"
    _CACHE[dose_mg] = p50[i] / p50[0]
    return _CACHE[dose_mg]


def test_the_75_mg_intravenous_arm_lands_within_2_fold_of_the_published_proportion(
    client: TestClient,
) -> None:
    predicted = _remaining_at_week_12(client, 75)
    fold = max(predicted / OBSERVED_75_MG_IV, OBSERVED_75_MG_IV / predicted)
    assert fold <= TWO_FOLD, (
        f"the model leaves {predicted:.3f} of the baseline count at week 12 where the paper's "
        f"own week-12 analysis reports {OBSERVED_75_MG_IV}, a fold error of {fold:.2f}"
    )


def test_the_prediction_is_on_the_high_side_of_the_observation_as_recorded(
    client: TestClient,
) -> None:
    """Pins the direction, so a change that moves it the other way is noticed.

    The time-course model leaves more eosinophils at week 12 than the paper's separate
    week-12 dose-response analysis does. docs/VALIDATION.md records the figure; this test
    exists so that a future change cannot quietly turn an over-prediction into an
    under-prediction without someone reading the number again.
    """
    assert _remaining_at_week_12(client, 75) > OBSERVED_75_MG_IV


def test_more_drug_leaves_fewer_eosinophils_at_week_12(client: TestClient) -> None:
    """The ordering the study saw, which any usable model must reproduce.

    The paper's four arms separate in this order, with its own words for the smallest:
    "the 12.5 mg SC dose clearly differentiating from the higher doses". Run here on the
    intravenous route for all four, so the comparison is like for like.
    """
    small, medium, large = (_remaining_at_week_12(client, d) for d in (12.5, 75, 250))
    assert small > medium > large


def test_the_smallest_dose_is_clearly_apart_from_the_others(client: TestClient) -> None:
    """The study's own finding: 12.5 mg behaves unlike the three higher doses.

    Its week-12 proportion remaining was "0.38" of patients reaching 50% repletion against
    under 10% in the higher arms, and its proportion of baseline remaining was the outlier.
    A model that put 12.5 mg beside the others would have the wrong EC50.
    """
    small = _remaining_at_week_12(client, 12.5)
    medium = _remaining_at_week_12(client, 75)
    assert small > medium * 1.5
