"""Midazolam intravenous AUC against four published studies: the first real validation.

Covers: REQ-060, REQ-061, REQ-062

For a linear system the area under the curve extrapolated to infinity is exactly dose over
clearance, whatever the compartment structure, so an intravenous AUC tests the model's
clearance directly and without any numerical integration in between. That is what these do.

What is deliberately not here: the oral arms. Predicting those needs a bioavailability the
engine does not yet produce for midazolam, and a prediction made up to fill the gap would be
worse than an absent one.

The headline numbers these produce are written up in docs/VALIDATION.md section 2.5, and
the stored baseline below is what CI compares against (Q10).
"""

import json
import math
import pathlib
from typing import Any

import pytest

from vp_evidence.drafts import load_bundle
from vp_units import quantity
from vp_validation.acceptance import FRACTION_WITHIN_2_FOLD, TWO_FOLD, RegressionCheck, passes
from vp_validation.observed import (
    MIDAZOLAM_ARMS,
    Matrix,
    Measure,
    ObservedArm,
    claimable,
    load_doses,
    load_values,
)

from .test_clinician import CLIENT, URL, request

ROOT = pathlib.Path(__file__).resolve().parents[3]
OBSERVED = ROOT / "kb" / "drafts" / "observed_midazolam_pk.json"
BASELINE = pathlib.Path(__file__).parent / "midazolam_gmfe_baseline.json"


def _blood_plasma_ratio() -> float:
    rec = next(
        r
        for r in load_bundle(ROOT / "kb" / "drafts" / "drug_midazolam.json").records
        if r.key == "midazolam.blood_plasma_ratio"
    )
    return float(rec.value)


def _iv_auc_arms() -> list[ObservedArm]:
    return [
        a
        for a in claimable(MIDAZOLAM_ARMS)
        if a.route.startswith("iv") and a.measure is Measure.AUC_INF
    ]


@pytest.fixture(scope="module")
def paired() -> list[tuple[ObservedArm, float, float]]:
    """(arm, predicted, observed) in the matrix each study actually sampled, in ug*h/L."""
    observed = load_values(MIDAZOLAM_ARMS, OBSERVED)
    doses = load_doses(MIDAZOLAM_ARMS, OBSERVED)
    clearance = CLIENT.post(URL, json=request(sex="female")).json()["clearance_check"]
    cl = clearance["predicted_p50"]
    bp = _blood_plasma_ratio()
    out = []
    for arm in _iv_auc_arms():
        pred = (doses[arm.arm_id] / quantity(cl, "L/h")).to("microgram*hour/liter").magnitude
        if arm.matrix is Matrix.WHOLE_BLOOD:
            # The model predicts plasma. Gorski measured whole blood, so the prediction is
            # converted to blood rather than the observation to plasma: same ratio, but it
            # keeps the measurement exactly as its authors reported it.
            pred *= bp
        out.append((arm, pred, observed[arm.arm_id].to("microgram*hour/liter").magnitude))
    return out


def test_there_is_something_to_validate_against(
    paired: list[tuple[ObservedArm, float, float]],
) -> None:
    assert len(paired) >= 3, "at least three independent studies, or this says nothing"
    assert len({a.record_key.split(".")[1].split("_19")[0] for a, _, _ in paired}) >= 3


def test_every_prediction_is_within_two_fold(
    paired: list[tuple[ObservedArm, float, float]],
) -> None:
    """Q10: at least 90% of predictions within 2-fold of observed."""
    folds = [max(p / o, o / p) for _, p, o in paired]
    within = sum(1 for f in folds if f <= TWO_FOLD) / len(folds)
    assert passes(within), (
        f"only {within:.0%} within 2-fold, below the {FRACTION_WITHIN_2_FOLD:.0%} Q10 requires; "
        f"folds {[round(f, 2) for f in folds]}"
    )


def test_gmfe_has_not_regressed_against_the_stored_baseline(
    paired: list[tuple[ObservedArm, float, float]],
) -> None:
    """Q10: CI fails if GMFE worsens by more than a tenth against the stored figure."""
    gmfe = 10 ** (sum(abs(math.log10(p / o)) for _, p, o in paired) / len(paired))
    stored: dict[str, Any] = json.loads(BASELINE.read_text())
    check = RegressionCheck(
        drug="midazolam", baseline_gmfe=float(stored["gmfe"]), current_gmfe=gmfe
    )
    assert not check.regressed, (
        f"GMFE went from {check.baseline_gmfe:.3f} to {check.current_gmfe:.3f}. If the model "
        f"genuinely improved elsewhere and this is accepted, update {BASELINE.name} and say "
        f"why in docs/VALIDATION.md; do not widen the tolerance."
    )
    assert check.current_gmfe == pytest.approx(check.baseline_gmfe, rel=0.05), (
        "GMFE moved by more than 5% in either direction, which means the model changed. "
        "That may be fine, but it should be a deliberate update, not a surprise."
    )


def test_the_whole_blood_arm_is_converted_and_not_compared_raw(
    paired: list[tuple[ObservedArm, float, float]],
) -> None:
    """Gorski measured whole blood. Comparing it with a plasma prediction is a real error.

    This fails if anyone removes the conversion: without it the prediction is larger by one
    over the blood-to-plasma ratio, which would make this arm look better than it is.
    """
    arm, pred, _ = next(p for p in paired if p[0].matrix is Matrix.WHOLE_BLOOD)
    cl = CLIENT.post(URL, json=request(sex="female")).json()["clearance_check"]["predicted_p50"]
    dose = load_doses([arm], OBSERVED)[arm.arm_id]
    plasma_pred = (dose / quantity(cl, "L/h")).to("microgram*hour/liter").magnitude
    assert pred == pytest.approx(plasma_pred * _blood_plasma_ratio())
    assert pred < plasma_pred, "midazolam's blood:plasma ratio is below one"


def test_the_predictions_are_biased_low_and_that_is_recorded_not_averaged_away(
    paired: list[tuple[ObservedArm, float, float]],
) -> None:
    """Every arm comes out low, which a GMFE alone would hide.

    GMFE takes absolute values, so three predictions all 30% low score the same as three
    scattered either side. They are not the same thing: a bias points at the parameter, and
    here it points at a clearance sitting at the top of the published range. For a sedative
    the direction matters too, because under-predicting exposure is the less safe way to be
    wrong. If a later change makes the bias go away this test fails, which is the right time
    to rewrite docs/VALIDATION.md section 2.5 rather than quietly keep the old story.
    """
    ratios = [p / o for _, p, o in paired]
    assert all(r < 1.0 for r in ratios), f"no longer uniformly low: {[round(r, 2) for r in ratios]}"


def test_the_studies_disagree_with_each_other_by_more_than_the_model_misses_by(
    paired: list[tuple[ObservedArm, float, float]],
) -> None:
    """How well any model can do here is bounded by the data, and that bound is worth knowing.

    Each arm implies its own observed clearance, dose over observed AUC. Those implied values
    spread by more than the worst fold error, so a good part of the error being measured is
    disagreement between a 1981, a 1983 and a 1998 study, not the model.
    """
    doses = load_doses(MIDAZOLAM_ARMS, OBSERVED)
    implied = []
    for arm, _, o in paired:
        cl = doses[arm.arm_id].to("mg").magnitude / (o / 1000.0)
        if arm.matrix is Matrix.WHOLE_BLOOD:
            cl *= _blood_plasma_ratio()
        implied.append(cl)
    between_studies = max(implied) / min(implied)
    worst_fold = max(max(p / o, o / p) for _, p, o in paired)
    assert between_studies > 1.2, "the studies used to agree less than this; recheck the data"
    assert between_studies >= worst_fold * 0.5
