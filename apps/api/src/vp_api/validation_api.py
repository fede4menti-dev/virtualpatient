"""Predicted against observed exposure, served to the Validation screen (SPEC §10).

The screen used to say no study data had been digitised, which stopped being true. It now
reads this endpoint, and the endpoint and the test that gates CI go through the same
`vp_validation.runner.compare`, so the figure on the screen cannot drift from the figure the
build is held to.

The prediction is AUC(0-inf) = dose / CL, exact for a linear system, on the reference body the
doctor screen uses. That is deliberately not patient-specific: these are published studies of
other people, and scaling the body to each study's subjects is A-0023, still open.
"""

import math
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
PROBE_DRUG = "midazolam"
"""The one drug with an observed dataset; the endpoint is per drug and says so."""
INTRAVENOUS_ROUTES = ("iv_bolus", "iv_infusion")
ROUTE_GROUPS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("intravenous", INTRAVENOUS_ROUTES),
    ("oral", ("oral",)),
)
"""Route groups judged apart, because SPEC 7.3 and 10 make validation per route."""
GEOMETRIC_MEAN_ARMS = frozenset({"chung_2006_oral_auc", "chung_2006_oral_cmax"})
"""Chung reported geometric means where every other study reported arithmetic ones. Mixing the
two in one fold error compares different statistics, so these arms stay out (F-211)."""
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


class RouteGroupResult(BaseModel):
    """One route group, judged on its own.

    SPEC paragraph 7.3 and paragraph 10 both say validation is per drug, per population and
    per route. A single figure blended across routes hides which route a prescriber can lean
    on, so each group carries its own acceptance and the screen shows them apart.
    """

    route_group: str
    routes: list[str]
    arms: list[ArmResult]
    gmfe: float  # units-ok: a geometric mean fold error is a pure ratio
    baseline_gmfe: float  # units-ok: a stored fold error is a pure ratio
    fraction_within_two_fold: float  # units-ok: a share of predictions
    accepted: bool
    bias: str = Field(description="low, high or mixed: the direction GMFE throws away.")
    bands: dict[str, float] = Field(  # units-ok: shares keyed by fold, both pure
        description="Share of predictions inside each reported fold."
    )
    verdict: str = Field(description="What this group's result means, in plain words.")


class ValidationResponse(BaseModel):
    drug: str
    measure: str
    reference_body: str
    groups: list[RouteGroupResult]
    arms: list[ArmResult] = Field(
        description="Every compared arm across all groups, for a single table."
    )
    gmfe: float  # units-ok: a geometric mean fold error is a pure ratio
    baseline_gmfe: float  # units-ok: a stored fold error is a pure ratio
    fraction_within_two_fold: float  # units-ok: a share of predictions
    accepted: bool = Field(description="True only when EVERY route group is accepted.")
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


def _reference_bioavailability(engine: "ClinicianEngine", plasma_cl_l_per_h: float) -> float:
    """Oral bioavailability for the reference body: F = f_abs . F_gut . F_hep.

    The first two factors are sourced records on the drug (Gorski 1998, Paine 1996). The third
    is the well-stirred model the intravenous route already uses, so the oral route inherits
    the clearance rather than getting a second one, and nothing here is fitted to an oral
    measurement.

    The identity AUC_oral / AUC_iv = F is exact for a linear model, and the engine's own ODE
    agrees with this shortcut to three significant figures; a test holds that agreement, so
    this analytic form cannot drift away from what the simulation does.
    """
    drug = engine.drugs[PROBE_DRUG]
    if drug.oral is None:
        raise ValueError(f"{PROBE_DRUG} has no oral records, so it has no bioavailability")
    phys = engine.physiology("female", quantity(REFERENCE_AGE_YEARS, "year", Dimension.TIME))
    q_h = phys.hepatic_blood_flow().to("L/h")
    bp = float(drug.blood_plasma_ratio.to("dimensionless").magnitude)
    blood_cl = plasma_cl_l_per_h / bp
    if blood_cl >= q_h.magnitude:
        raise ValueError(
            f"blood clearance {blood_cl:.1f} L/h is at or above liver blood flow "
            f"{q_h.magnitude:.1f} L/h; the well-stirred model cannot represent that"
        )
    f_hep = 1.0 - blood_cl / float(q_h.magnitude)
    before_liver = float(drug.oral.availability_before_the_liver().to("dimensionless").magnitude)
    return before_liver * f_hep


def _comparison(  # units-ok: a concentration ratio in, L/h and L/h out, both named here
    engine: "ClinicianEngine", observed_bundle: pathlib.Path, blood_plasma_ratio: float
) -> tuple[dict[str, Comparison], dict[str, float], float]:
    arms = [
        a
        for a in claimable(MIDAZOLAM_ARMS)
        if a.measure is Measure.AUC_INF and a.arm_id not in GEOMETRIC_MEAN_ARMS
    ]
    observed = load_values(arms, observed_bundle)
    doses = load_doses(arms, observed_bundle)
    # Read the clearance off the doctor screen's own engine, through the same call the screen
    # makes, so the figure here cannot be a second implementation that drifts from it.
    cl = quantity(_reference_clearance(engine), "L/h", Dimension.VOLUMETRIC_FLOW)
    f_oral = _reference_bioavailability(engine, cl.to("L/h").magnitude)
    predicted = {}
    for a in arms:
        exposure = doses[a.arm_id] / cl
        if a.route == "oral":
            exposure = exposure * f_oral
        predicted[a.arm_id] = exposure.to("microgram*hour/liter")
    bp = quantity(blood_plasma_ratio, "dimensionless", Dimension.DIMENSIONLESS)
    groups = {}
    for name, routes in ROUTE_GROUPS:
        members = [a for a in arms if a.route in routes]
        if not members:
            continue
        groups[name] = compare(
            {a.arm_id: predicted[a.arm_id] for a in members},
            {a.arm_id: observed[a.arm_id] for a in members},
            members,
            bp,
        )
    implied = {}
    for a in arms:
        if a.route not in INTRAVENOUS_ROUTES:
            # An oral arm's observed exposure carries F as well as clearance, so dividing dose
            # by it does not give a clearance and must not be shown beside ones that are.
            continue
        value = (doses[a.arm_id] / observed[a.arm_id]).to("L/h").magnitude
        implied[a.arm_id] = value * blood_plasma_ratio if a.matrix is Matrix.WHOLE_BLOOD else value
    return groups, implied, float(cl.to("L/h").magnitude)


def router(  # units-ok: blood_plasma_ratio is a concentration ratio, dimensionless
    engine: "ClinicianEngine",
    observed_bundle: pathlib.Path,
    blood_plasma_ratio: float,
) -> APIRouter:
    r = APIRouter(prefix="/api/v1/demo", tags=["demo"])

    @r.get("/validation", response_model=ValidationResponse)
    def validation() -> ValidationResponse:
        groups, implied, cl = _comparison(engine, observed_bundle, blood_plasma_ratio)
        every_pair = [p for c in groups.values() for p in c.pairs]
        compared = [p.arm for p in every_pair]
        counts = load_subject_counts(compared, observed_bundle)
        doses = load_doses(compared, observed_bundle)

        def row(pair: object) -> ArmResult:
            p = pair  # typed loosely so this helper can sit inside the closure
            return ArmResult(
                arm_id=p.arm.arm_id,  # type: ignore[attr-defined]
                study=_cite(p.arm.record_key),  # type: ignore[attr-defined]
                route=p.arm.route,  # type: ignore[attr-defined]
                dose_mg=float(doses[p.arm.arm_id].to("mg").magnitude),  # type: ignore[attr-defined]
                n_subjects=counts[p.arm.arm_id],  # type: ignore[attr-defined]
                matrix=p.arm.matrix.value,  # type: ignore[attr-defined]
                observed=float(p.observed.to("microgram*hour/liter").magnitude),  # type: ignore[attr-defined]
                predicted=float(p.predicted.to("microgram*hour/liter").magnitude),  # type: ignore[attr-defined]
                unit="ug*h/L",
                ratio=p.ratio,  # type: ignore[attr-defined]
                fold=p.fold,  # type: ignore[attr-defined]
                within_two_fold=p.fold <= TWO_FOLD,  # type: ignore[attr-defined]
                converted=p.arm.matrix is Matrix.WHOLE_BLOOD,  # type: ignore[attr-defined]
                note=p.arm.note,  # type: ignore[attr-defined]
            )

        results = []
        for name, routes in ROUTE_GROUPS:
            c = groups.get(name)
            if c is None:
                continue
            within = float(c.fraction_within_two_fold.to("dimensionless").magnitude)
            results.append(
                RouteGroupResult(
                    route_group=name,
                    routes=list(routes),
                    arms=[row(p) for p in c.pairs],
                    gmfe=float(c.gmfe.to("dimensionless").magnitude),
                    baseline_gmfe=baseline_gmfe(PROBE_DRUG, name),
                    fraction_within_two_fold=within,
                    accepted=c.accepted,
                    bias=c.bias,
                    bands={f"{band:g}": share for band, share in c.bands},
                    verdict=_verdict(name, c.accepted, within, c.worst.fold, c.bias),
                )
            )
        all_arms = [row(p) for p in every_pair]
        folds = [p.fold for p in every_pair]
        overall_within = sum(1 for f in folds if f <= TWO_FOLD) / len(folds)
        spread = max(implied.values()) / min(implied.values())
        return ValidationResponse(
            drug=PROBE_DRUG,
            measure="AUC extrapolated to infinity",
            reference_body=(
                f"Female, 30 years, creatinine 70 umol/L. Predicted plasma clearance "
                f"{cl:.1f} L/h (median of the Monte Carlo runs)."
            ),
            groups=results,
            arms=all_arms,
            gmfe=_geometric_mean(folds),
            baseline_gmfe=_geometric_mean(
                [g.baseline_gmfe for g in results for _ in range(len(g.arms))]
            ),
            fraction_within_two_fold=overall_within,
            accepted=all(g.accepted for g in results),
            bias=_overall_bias([p.ratio for p in every_pair]),
            bands={
                f"{band:g}": sum(1 for f in folds if f <= band) / len(folds)
                for band in (1.25, 1.5, TWO_FOLD)
            },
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


def _geometric_mean(values: list[float]) -> float:  # units-ok: fold errors, pure ratios
    """Geometric mean, which is the right average for a ratio.

    An arithmetic mean of fold errors is wrong in a way that always flatters: being out by
    2-fold high and 2-fold low averages to 1.5 arithmetically and to 1 geometrically, and 1
    is the honest answer for errors that cancel.
    """
    if not values:
        raise ValueError("a geometric mean of nothing is not a number")
    return float(math.exp(sum(math.log(v) for v in values) / len(values)))


def _overall_bias(ratios: list[float]) -> str:
    """low, high or mixed, across every group, since GMFE throws the direction away."""
    if all(r < 1 for r in ratios):
        return "low"
    if all(r > 1 for r in ratios):
        return "high"
    return "mixed"


def _verdict(group: str, accepted: bool, within: float, worst: float, bias: str) -> str:
    """What one group's result means, in the words the screen shows."""
    where = "every prediction" if bias in ("low", "high") else "the predictions"
    direction = f"{where} came out {bias}" if bias != "mixed" else "the errors fall both ways"
    if accepted:
        return (
            f"The {group} route meets the acceptance rule: {within:.0%} of predictions are "
            f"within 2-fold, worst {worst:.2f}-fold, and {direction}. It is still one drug on "
            "a reference body, which is not the same as a validated model."
        )
    return (
        f"The {group} route does NOT meet the acceptance rule: only {within:.0%} of "
        f"predictions are within 2-fold against the {FRACTION_WITHIN_2_FOLD:.0%} required, "
        f"worst {worst:.2f}-fold, and {direction}. Treat {group} exposure from this model as "
        "indicative only, and read the caveats below before leaning on it."
    )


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
    "Six arms, one drug, two routes. The intravenous group meets Q10's 90% within 2-fold and "
    "the oral group does not, and either way 3 of 3 and 10 of 10 are not the same weight of "
    "evidence.",
    "The oral route fails on a mechanism this model cannot represent: it is linear, so it "
    "predicts one bioavailability at every dose, while Heizmann measured bioavailability "
    "rising from 31% to 72% across 10, 20 and 40 mg. Nothing was fitted to close that gap, "
    "because doing so would have spoiled the low-dose predictions and buried the clearance "
    "bias below. See docs/VALIDATION.md section 2.7.",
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
    "Chung 2006, both arms: reported as GEOMETRIC means where every other arm is arithmetic. "
    "For a log-normal exposure the geometric mean is the smaller of the two, so mixing them "
    "would bias the measured side downward and flatter a model that already predicts low. "
    "The arms stay in the knowledge base; it is comparing them that is wrong (F-211).",
    "Every Cmax arm, by either route: Cmax depends on the compartment structure, so dose over "
    "clearance does not give it, and a whole-curve comparison is what that needs. After an "
    "oral dose there is a second reason: the peak depends on the absorption rate, which was "
    "fitted in a different absorption model from the one here, and a test measures exactly "
    "how much the peak moves when that rate changes.",
]


__all__ = ["ArmResult", "ValidationResponse", "router"]
