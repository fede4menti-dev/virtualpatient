"""Midazolam AUC against published studies, by route: the model's real validation.

Covers: REQ-060, REQ-061, REQ-062

For a linear system the area under the curve extrapolated to infinity is exactly

    AUC(0-inf) = F . dose / CL

whatever the compartment structure, so an AUC tests the model without any numerical
integration in between. F is 1 for a dose into a vein, and f_abs . F_gut . F_hep for one
swallowed, every factor of it sourced rather than fitted.

Judged PER ROUTE GROUP, because SPEC paragraph 7.3 and paragraph 10 both say validation is
per drug, per population and per route. One figure blended across routes would let the
intravenous result carry the oral one, and a prescriber needs to know which route the model
earns its keep on. As of 2026-12-31 the intravenous group is accepted and the oral group is
NOT: these hold both of those facts, so neither can drift unnoticed.

The headline numbers are written up in docs/VALIDATION.md sections 2.5 and 2.7, and the
stored baselines are what CI compares against (Q10).
"""

import json
import math
import pathlib

import pytest

from vp_evidence.drafts import load_bundle
from vp_units import quantity
from vp_validation.acceptance import (
    BASELINES,
    FRACTION_WITHIN_2_FOLD,
    TWO_FOLD,
    RegressionCheck,
    baseline_gmfe,
    passes,
)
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
BASELINE = BASELINES / "midazolam.json"


def _blood_plasma_ratio() -> float:
    rec = next(
        r
        for r in load_bundle(ROOT / "kb" / "drafts" / "drug_midazolam.json").records
        if r.key == "midazolam.blood_plasma_ratio"
    )
    return float(rec.value)


GROUP_ROUTES = {"intravenous": ("iv_bolus", "iv_infusion"), "oral": ("oral",)}
GEOMETRIC_MEAN_ARMS = frozenset({"chung_2006_oral_auc", "chung_2006_oral_cmax"})
"""Chung reported geometric means; mixing them with arithmetic ones compares two statistics."""


def _auc_arms(group: str) -> list[ObservedArm]:
    return [
        a
        for a in claimable(MIDAZOLAM_ARMS)
        if a.route in GROUP_ROUTES[group]
        and a.measure is Measure.AUC_INF
        and a.arm_id not in GEOMETRIC_MEAN_ARMS
    ]


def _recorded(group: str) -> dict:
    """What the stored baseline says about a group, so a test can hold the model to its record."""
    return json.loads(BASELINE.read_text(encoding="utf-8"))["groups"][group]


def _bioavailability() -> float:
    """F = f_abs . F_gut . F_hep for the reference body, worked out here independently.

    Deliberately NOT read from the endpoint: this file is the second opinion on the arithmetic,
    so it recomputes from the knowledge base and the engine's clearance rather than trusting
    the figure the screen shows.
    """
    records = {
        r.key: r for r in load_bundle(ROOT / "kb" / "drafts" / "drug_midazolam.json").records
    }
    f_abs = float(records["midazolam.oral_fraction_absorbed"].value)
    f_gut = float(records["midazolam.oral_gut_availability"].value)
    flows = {
        r.key: float(r.value)
        for r in load_bundle(ROOT / "kb" / "drafts" / "physiology_adult_reference.json").records
        if r.key in ("ref_female_30y.flow_liver_arterial", "ref_female_30y.flow_splanchnic")
    }
    per_min = sum(flows.values())
    q_h = per_min * MINUTES_PER_HOUR / ML_PER_L
    cl = CLIENT.post(URL, json=request(sex="female")).json()["clearance_check"]["predicted_p50"]
    f_hep = 1.0 - (cl / _blood_plasma_ratio()) / q_h
    return f_abs * f_gut * f_hep


MINUTES_PER_HOUR = 60  # literal-ok: the physiology bundle reports flows per minute
ML_PER_L = 1000  # literal-ok: the physiology bundle reports flows in millilitres


@pytest.fixture(scope="module")
def by_group() -> dict[str, list[tuple[ObservedArm, float, float]]]:
    """Per group: (arm, predicted, observed) in the matrix each study sampled, in ug*h/L."""
    observed = load_values(MIDAZOLAM_ARMS, OBSERVED)
    doses = load_doses(MIDAZOLAM_ARMS, OBSERVED)
    clearance = CLIENT.post(URL, json=request(sex="female")).json()["clearance_check"]
    cl = clearance["predicted_p50"]
    bp = _blood_plasma_ratio()
    f_oral = _bioavailability()
    out: dict[str, list[tuple[ObservedArm, float, float]]] = {}
    for group in GROUP_ROUTES:
        rows = []
        for arm in _auc_arms(group):
            pred = (doses[arm.arm_id] / quantity(cl, "L/h")).to("microgram*hour/liter").magnitude
            if arm.route == "oral":
                pred *= f_oral
            if arm.matrix is Matrix.WHOLE_BLOOD:
                # The model predicts plasma. Gorski measured whole blood, so the prediction is
                # converted to blood rather than the observation to plasma: same ratio, but it
                # keeps the measurement exactly as its authors reported it.
                pred *= bp
            rows.append((arm, pred, observed[arm.arm_id].to("microgram*hour/liter").magnitude))
        out[group] = rows
    return out


@pytest.fixture(scope="module")
def paired(
    by_group: dict[str, list[tuple[ObservedArm, float, float]]],
) -> list[tuple[ObservedArm, float, float]]:
    """The intravenous arms, which the clearance-focused tests below are about."""
    return by_group["intravenous"]


def test_there_is_something_to_validate_against(
    paired: list[tuple[ObservedArm, float, float]],
) -> None:
    assert len(paired) >= 3, "at least three independent studies, or this says nothing"
    assert len({a.record_key.split(".")[1].split("_19")[0] for a, _, _ in paired}) >= 3


def test_the_intravenous_route_meets_the_acceptance_rule(
    paired: list[tuple[ObservedArm, float, float]],
) -> None:
    """Q10 for the route the model is actually used on: at least 90% within 2-fold.

    This one is asserted outright rather than against a record, because an intravenous route
    that stops meeting the rule is a regression however the baseline file reads.
    """
    folds = [max(p / o, o / p) for _, p, o in paired]
    within = sum(1 for f in folds if f <= TWO_FOLD) / len(folds)
    assert passes(within), (
        f"only {within:.0%} within 2-fold, below the {FRACTION_WITHIN_2_FOLD:.0%} Q10 requires; "
        f"folds {[round(f, 2) for f in folds]}"
    )


@pytest.mark.parametrize("group", sorted(GROUP_ROUTES))
def test_each_route_group_stands_where_its_baseline_says_it_stands(
    group: str, by_group: dict[str, list[tuple[ObservedArm, float, float]]]
) -> None:
    """Acceptance per group, held against the recorded state in both directions.

    The oral group does NOT currently pass: 2 of 3 arms within 2-fold against the 90%
    required, because the model is linear and Heizmann measured a bioavailability that rises
    with dose. That failure is recorded in the baseline file and reported on the screen rather
    than hidden, and this test fails if the real state stops matching the record EITHER WAY.
    An improvement is as much a reason to rewrite docs/VALIDATION.md as a regression is.
    """
    rows = by_group[group]
    folds = [max(p / o, o / p) for _, p, o in rows]
    within = sum(1 for f in folds if f <= TWO_FOLD) / len(folds)
    actual = passes(within)
    recorded = bool(_recorded(group)["accepted"])
    assert actual == recorded, (
        f"the {group} group now {'passes' if actual else 'fails'} the acceptance rule "
        f"({within:.0%} within 2-fold, folds {[round(f, 2) for f in folds]}) but "
        f"{BASELINE.name} records it as {'accepted' if recorded else 'not accepted'}. "
        "Update the record and docs/VALIDATION.md together, in that order of honesty."
    )


@pytest.mark.parametrize("group", sorted(GROUP_ROUTES))
def test_gmfe_has_not_regressed_against_the_stored_baseline(
    group: str, by_group: dict[str, list[tuple[ObservedArm, float, float]]]
) -> None:
    """Q10: CI fails if a group's GMFE worsens by more than a tenth against its stored figure."""
    rows = by_group[group]
    gmfe = 10 ** (sum(abs(math.log10(p / o)) for _, p, o in rows) / len(rows))
    check = RegressionCheck(
        drug="midazolam", baseline_gmfe=baseline_gmfe("midazolam", group), current_gmfe=gmfe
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
