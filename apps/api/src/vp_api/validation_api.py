"""Predicted against observed exposure, served to the Validation screen (SPEC §10).

The screen used to say no study data had been digitised, which stopped being true. It now
reads this endpoint, and the endpoint and the test that gates CI go through the same
`vp_validation.runner.compare`, so the figure on the screen cannot drift from the figure the
build is held to.

The prediction is AUC(0-inf) = dose / CL, exact for a linear system, on the reference body the
doctor screen uses. That is deliberately not patient-specific: these are published studies of
other people, and scaling the body to each study's subjects is A-0023, still open.
"""

import pathlib
from typing import TYPE_CHECKING

from fastapi import APIRouter
from pydantic import BaseModel, Field

from vp_units import Dimension, quantity
from vp_validation.acceptance import (
    FRACTION_WITHIN_2_FOLD,
    GMFE_REGRESSION_TOLERANCE,
    TWO_FOLD,
    baseline_gmfe,
)
from vp_validation.observed import (
    MIDAZOLAM_ARMS,
    Matrix,
    Measure,
    claimable,
    load_doses,
    load_subject_counts,
    load_values,
)
from vp_validation.runner import Comparison, compare

if TYPE_CHECKING:
    from vp_api.clinician import ClinicianEngine

P_MID = 50  # literal-ok: the median percentile
# The body the comparison is made on. Stated here rather than taken from a patient, because
# these are published studies of other people and the screen says so in as many words.
REFERENCE_AGE_YEARS = 30  # literal-ok: Hanke 2018 reference individual, stated on screen
REFERENCE_CREATININE_UMOL_L = 70  # literal-ok: mid reference interval, stated on screen
PROBE_DOSE_MG = 1  # literal-ok: any dose gives the same clearance in a linear model


class ArmResult(BaseModel):
    arm_id: str
    study: str = Field(description="How the study is cited on screen.")
    route: str
    dose_mg: float  # units-ok: milligrams, named in the field
    n_subjects: int
    matrix: str = Field(description="plasma or whole_blood: what the study actually measured.")
    observed: float  # units-ok: wire value; the unit field beside it carries the unit
    predicted: float  # units-ok: wire value; the unit field beside it carries the unit
    unit: str
    ratio: float = Field(  # units-ok: predicted over observed is a pure ratio
        description="Predicted over observed. Below 1 means under-predicted."
    )
    fold: float = Field(  # units-ok: a fold error is a pure ratio
        description="How far out either way: 1.5 is out by half."
    )
    within_two_fold: bool
    converted: bool = Field(
        description="True when the prediction was converted from plasma to the study's matrix."
    )
    note: str


class ValidationResponse(BaseModel):
    drug: str
    measure: str
    reference_body: str
    arms: list[ArmResult]
    gmfe: float  # units-ok: a geometric mean fold error is a pure ratio
    baseline_gmfe: float  # units-ok: a stored fold error is a pure ratio
    fraction_within_two_fold: float  # units-ok: a share of predictions
    accepted: bool
    bias: str = Field(description="low, high or mixed: the direction GMFE throws away.")
    bands: dict[str, float] = Field(  # units-ok: shares keyed by fold, both pure
        description="Share of predictions inside each reported fold."
    )
    between_study_spread: float = Field(  # units-ok: a ratio of two clearances
        description="Largest over smallest clearance implied by the observations themselves."
    )
    acceptance: dict[str, float]  # units-ok: dimensionless policy thresholds
    caveats: list[str]
    excluded: list[str] = Field(description="Arms left out, each with the reason.")


def _comparison(  # units-ok: a concentration ratio in, L/h and L/h out, both named here
    engine: "ClinicianEngine", observed_bundle: pathlib.Path, blood_plasma_ratio: float
) -> tuple[Comparison, dict[str, float], float]:
    arms = [
        a
        for a in claimable(MIDAZOLAM_ARMS)
        if a.route.startswith("iv") and a.measure is Measure.AUC_INF
    ]
    observed = load_values(arms, observed_bundle)
    doses = load_doses(arms, observed_bundle)
    # Read the clearance off the doctor screen's own engine, through the same call the screen
    # makes, so the figure here cannot be a second implementation that drifts from it.
    cl = quantity(_reference_clearance(engine), "L/h", Dimension.VOLUMETRIC_FLOW)
    predicted = {a.arm_id: (doses[a.arm_id] / cl).to("microgram*hour/liter") for a in arms}
    comparison = compare(
        predicted,
        observed,
        arms,
        quantity(blood_plasma_ratio, "dimensionless", Dimension.DIMENSIONLESS),
    )
    implied = {}
    for a in arms:
        value = (doses[a.arm_id] / observed[a.arm_id]).to("L/h").magnitude
        implied[a.arm_id] = value * blood_plasma_ratio if a.matrix is Matrix.WHOLE_BLOOD else value
    return comparison, implied, float(cl.to("L/h").magnitude)


def router(  # units-ok: blood_plasma_ratio is a concentration ratio, dimensionless
    engine: "ClinicianEngine",
    observed_bundle: pathlib.Path,
    blood_plasma_ratio: float,
) -> APIRouter:
    r = APIRouter(prefix="/api/v1/demo", tags=["demo"])

    @r.get("/validation", response_model=ValidationResponse)
    def validation() -> ValidationResponse:
        comparison, implied, cl = _comparison(engine, observed_bundle, blood_plasma_ratio)
        compared = [p.arm for p in comparison.pairs]
        counts = load_subject_counts(compared, observed_bundle)
        doses = load_doses(compared, observed_bundle)
        arms = [
            ArmResult(
                arm_id=p.arm.arm_id,
                study=_cite(p.arm.record_key),
                route=p.arm.route,
                dose_mg=float(doses[p.arm.arm_id].to("mg").magnitude),
                n_subjects=counts[p.arm.arm_id],
                matrix=p.arm.matrix.value,
                observed=float(p.observed.to("microgram*hour/liter").magnitude),
                predicted=float(p.predicted.to("microgram*hour/liter").magnitude),
                unit="ug*h/L",
                ratio=p.ratio,
                fold=p.fold,
                within_two_fold=p.fold <= TWO_FOLD,
                converted=p.arm.matrix is Matrix.WHOLE_BLOOD,
                note=p.arm.note,
            )
            for p in comparison.pairs
        ]
        spread = max(implied.values()) / min(implied.values())
        return ValidationResponse(
            drug="midazolam",
            measure="AUC extrapolated to infinity",
            reference_body=(
                f"Female, 30 years, creatinine 70 umol/L. Predicted plasma clearance "
                f"{cl:.1f} L/h (median of the Monte Carlo runs)."
            ),
            arms=arms,
            gmfe=float(comparison.gmfe.to("dimensionless").magnitude),
            baseline_gmfe=baseline_gmfe("midazolam"),
            fraction_within_two_fold=float(
                comparison.fraction_within_two_fold.to("dimensionless").magnitude
            ),
            accepted=comparison.accepted,
            bias=comparison.bias,
            bands={f"{band:g}": share for band, share in comparison.bands},
            between_study_spread=spread,
            acceptance={
                "two_fold": TWO_FOLD,
                "fraction_within_two_fold": FRACTION_WITHIN_2_FOLD,
                "gmfe_regression_tolerance": GMFE_REGRESSION_TOLERANCE,
            },
            caveats=_CAVEATS,
            excluded=_EXCLUDED,
        )

    return r


def _reference_clearance(engine: "ClinicianEngine") -> float:
    """Median predicted plasma clearance, L/h, for the reference body, from the live engine."""
    from vp_api.clinician import ClinicianRequest  # noqa: PLC0415

    req = ClinicianRequest.model_validate(
        {
            "sex": "female",
            "age": {"value": REFERENCE_AGE_YEARS, "unit": "year"},
            "creatinine": {"value": REFERENCE_CREATININE_UMOL_L, "unit": "umol/L"},
            "exclusions": [],
            "confirmed_none": True,
            "drug": "midazolam",
            "route": "iv_bolus",
            "dose": {"value": PROBE_DOSE_MG, "unit": "mg"},
            "number_of_doses": 1,
        }
    )
    return engine.run(req).clearance_check.predicted_p50


def _cite(record_key: str) -> str:
    """'midazolam_observed.heizmann_1983_iv_bolus_auc' to 'Heizmann 1983'."""
    parts = record_key.rsplit(".", maxsplit=1)[-1].split("_")
    return f"{parts[0].capitalize()} {parts[1]}"


_CAVEATS = [
    "Three arms, one drug, one route. Q10's 90% within 2-fold is met, but 3 of 3 and 10 of 10 "
    "are not the same weight of evidence.",
    "Every prediction is low, which a GMFE on its own hides because it takes absolute values. "
    "The model's clearance sits at the top of the range these studies imply, so it predicts "
    "less exposure than they measured. For a sedative that is the less safe direction to err.",
    "The studies disagree with each other by more than the model misses by, so part of what is "
    "measured here is forty years of assay and design differences rather than the model.",
    "The reference body is a 30-year-old woman; the subjects were not. Scaling the body to each "
    "study's own weights is A-0023 and still open.",
    "Some of the agreement may be circular: Bjorkman's intrinsic clearance was most likely "
    "back-calculated from adult in vivo clearance. See docs/VALIDATION.md section 2.1.",
]

_EXCLUDED = [
    "Every oral arm: predicting one needs a bioavailability this engine does not yet produce "
    "for midazolam, and inventing one to fill the table would be worse than an empty row.",
    "Chung 2006, both arms: oral, and reported as geometric means where the others are arithmetic.",
    "Every Cmax arm: Cmax depends on the compartment structure, so dose over clearance does not "
    "give it, and a whole-curve comparison is what that needs.",
]


__all__ = ["ArmResult", "ValidationResponse", "router"]
