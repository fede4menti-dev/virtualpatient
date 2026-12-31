"""Doctor screen: pick a drug from the knowledge base, enter the patient and the regimen.

The clinician types only what a clinician knows (sex, age, serum creatinine, the regimen and a
short exclusion checklist). Every drug value comes from a sourced drug model (vp_drug), the
body from the sourced reference adult, GFR from CKD-EPI 2021. Nothing is typed in by hand.

Safety rules (as for the other demo endpoints):
* Off unless VP_DEMO_MODE=1. Never enable it in a clinical deployment.
* Nothing is stored; there are no identifiers.
* All records are unverified drafts, the body is the reference individual (not scaled to the
  patient) and the drug model has one check against one study: every result is grade D.
* Anything on the exclusion checklist, an age outside the reference body, or a route the drug
  model does not cover is BLOCKED (Q5: if in doubt, block).
"""

import os
import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import pint
from fastapi import APIRouter, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field

from vp_api import ranges
from vp_api.demo import MAX_DOSES
from vp_api.interaction import (
    MAX_ENZYMES,
    MAX_OTHER,
    EnzymeCurve,
    EnzymeInput,
    InteractionRun,
    InteractionSetup,
    OtherMedicine,
    Ratio,
    StaticCheck,
    run_interaction,
)
from vp_api.pbpk_demo import (
    NOT_SCALED_REASON,
    Drug,
    Oral,
    PbpkRequest,
    PbpkResponse,
    PbpkRun,
    _body_json,
    _physiology,
    body_reason,
    interval_h,
    pbpk_response,
    run_pbpk,
)
from vp_api.ranges import RangesResponse
from vp_api.report import to_report
from vp_api.tdm import TdmInput, TdmUpdate, bayes_update, plasma_clearance
from vp_core import DomainStatus, Grade, GradeReason
from vp_core.canonical import canonical_hash
from vp_drug.small_molecule import DRUG_SPECS, DrugModel, load_drug_model
from vp_evidence.drafts import DraftBundle, load_bundle
from vp_patient.coefficients import DraftBundleSource
from vp_patient.equations import OutsideValidityError, bsa_mosteller, egfr_ckd_epi_2021_cr
from vp_patient.reference_body import ReferenceBody, reference_body
from vp_pk.clearance import (
    intrinsic_clearance_cv,
    unbound_fraction_in_blood,
)
from vp_pk.nca import AucMethod, auc
from vp_pk.pbpk import VENOUS, Physiology, physiology_from_reference
from vp_reporting import display, render_report
from vp_routes import ROUTES, availability
from vp_routes import route as route_info
from vp_units import Dimension, check_quantity, quantity, quantity_array
from vp_units.pydantic_types import Mass, MolarConcentration, Time
from vp_validation.acceptance import route_group_status

SAMPLES = 1000  # literal-ok: SPEC §9 default of at least 1,000 Monte Carlo runs
SEED = 1  # literal-ok: fixed seed so the same inputs always give the same answer
OBSERVATION_HOURS = 24  # literal-ok: display window after the last dose, not a clinical value
LEVEL_AFTER_H = 1  # literal-ok: display time point after the last dose, not a clinical value
NO_PEAK_NOTE = (
    "No peak level is shown: in the first minutes after an IV bolus the level depends on how "
    "fast it is injected and mixed, which the model does not represent: it mixes the dose "
    "instantly into venous blood, so the chart shows a brief spike at each dose that is not a "
    "real peak (A-0028)."
)
TISSUE_NOTE = (
    "Each organ's level is the average over the whole organ, with the drug mixing instantly "
    "within it (A-0016), from the organ-to-plasma ratios under Show working (A-0024). It is not "
    "the level at the drug's site of action, and no organ level has been checked against "
    "measurements. 'Gut' is the gut wall, pancreas and spleen together (A-0020)."
)
TISSUE_TDM_NOTE = (
    " Organ levels come from the population model, before the update from the measured levels."
)
ORAL_PEAK_NOTE = (
    "No peak level is shown, and the time of the peak is not claimed either: the absorption "
    "rate behind them was fitted in a different absorption model from the one here, so it "
    "sets the SHAPE of the early curve more loosely than the total exposure. Total exposure "
    "does not depend on it at all, which is why that is what the model is checked on "
    "(A-0050, docs/VALIDATION.md section 2.7)."
)
INFUSION_PEAK_NOTE = (
    "No peak level is shown: the level is highest at the end of each infusion, but the model "
    "has only one study of healthy volunteers behind it and its distribution phase is not "
    "validated, so the screen reports levels from 1 h after the end of the last infusion "
    "(A-0035)."
)
PEAK_NOTES = {
    "iv_bolus": NO_PEAK_NOTE,
    "iv_infusion": INFUSION_PEAK_NOTE,
    "oral": ORAL_PEAK_NOTE,
}
"""Why no peak is reported, said in terms of the route the reader actually chose."""
ROUTE_ASSUMPTIONS = {
    "iv_bolus": ("A-0028",),
    "iv_infusion": ("A-0035",),
    "oral": ("A-0050", "A-0051"),
}
"""Which modelling assumptions a route brings in; see docs/MODEL_ASSUMPTIONS.md."""
P_LOW, P_MID, P_HIGH = 5, 50, 95  # literal-ok: percentile levels shown (SPEC §9)
DISPLAY_UNIT = "ug/L"

Exclusion = Literal["acutely_unwell", "liver_disease", "interacting_medicine", "pregnant"]
EXCLUSION_TEXT: dict[str, str] = {
    "acutely_unwell": "acutely unwell (for example intensive care, sepsis or acute kidney "
    "injury): the drug model and the eGFR equation come from healthy or ambulatory adults",
    "liver_disease": "known liver disease: liver impairment is not modelled yet (Phase 3)",
    "interacting_medicine": "a medicine or supplement that interacts with this drug: "
    "interactions are not linked to this drug model yet (Phase 2 work)",
    "pregnant": "pregnant: the reference body is not pregnant (pregnancy is Phase 3)",
}


MAX_NAME_CHARS = 120  # literal-ok: input-size limit, not a clinical value
"""Longest drug name this endpoint takes.

No medicine's name approaches it. Without it a 50 MB string was accepted and echoed back
whole in "no drug model for ...", which the screen hands straight to an alert
(docs/FAULT_LIST.md F-118).
"""


class ClinicianRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sex: Literal["female", "male"]
    age: Time
    creatinine: MolarConcentration
    exclusions: list[Exclusion]
    confirmed_none: bool
    """The clinician confirmed that nothing on the checklist applies."""
    drug: str = Field(min_length=1, max_length=MAX_NAME_CHARS)
    route: Literal["iv_bolus", "iv_infusion", "oral"]
    infusion_duration: Time | None = None
    """Length of each constant-rate infusion (iv_infusion only)."""
    dose: Mass
    number_of_doses: Annotated[int, Field(ge=1, le=MAX_DOSES)]
    interval: Time | None = None
    tdm: TdmInput | None = None
    """Optional measured levels: the result is then updated for this patient (SPEC §8.2)."""


class DisplayBand(BaseModel):
    unit: Literal["ug/L"]
    # units-ok: JSON wire boundary, unit given in ``unit``
    p05: list[float]
    # units-ok: JSON wire boundary, unit given in ``unit``
    p50: list[float]
    # units-ok: JSON wire boundary, unit given in ``unit``
    p95: list[float]


class TissueLevel(BaseModel):
    tissue: str
    """Model tissue name. 'gut' is the gut wall, pancreas and spleen together (A-0020)."""
    band: DisplayBand
    # units-ok: JSON wire boundary, dimensionless tissue:plasma ratio used in the run
    kp: float


class TissueLevels(BaseModel):
    """Every organ's level over time, in the same unit and at the same times as the plasma."""

    levels: list[TissueLevel]
    early: list[bool]
    """One flag per time point: True from each dose until LEVEL_AFTER_H after it (after the end
    of an infusion). The model mixes each dose instantly, so levels in that hour are not
    representative (A-0028, A-0035); the screen marks them."""
    note: str


class Metric(BaseModel):
    name: str
    unit: str
    # units-ok: JSON wire boundary, unit given in ``unit``
    p05: float
    # units-ok: JSON wire boundary, unit given in ``unit``
    p50: float
    # units-ok: JSON wire boundary, unit given in ``unit``
    p95: float
    explanation: str


class ClearanceCheck(BaseModel):
    """The model's predicted clearance next to what was measured in real people."""

    unit: Literal["L/h"]
    # units-ok: JSON wire boundary, L/h
    predicted_p05: float
    # units-ok: JSON wire boundary, L/h
    predicted_p50: float
    # units-ok: JSON wire boundary, L/h
    predicted_p95: float
    # units-ok: JSON wire boundary, L/h
    observed_mean: float
    # units-ok: JSON wire boundary, L/h
    observed_sd: float
    observed_population: dict[str, str]
    observed_source: str
    note: str


class Kidney(BaseModel):
    # units-ok: JSON wire boundary, mL/min/1.73 m²
    egfr_ml_min_173: float
    # units-ok: JSON wire boundary, m², reference body
    body_surface_area_m2: float
    # units-ok: JSON wire boundary, mL/min, de-indexed to the reference body's BSA
    gfr_ml_min: float
    formula: str
    citation: str
    flags: list[str]
    note: str


class DrugValue(BaseModel):
    key: str
    # units-ok: JSON wire boundary, unit given in ``unit``
    value: float
    unit: str
    source: str
    source_locator: str
    population: dict[str, str]
    note: str | None
    verified: bool


class KpRow(BaseModel):
    tissue: str
    # units-ok: JSON wire boundary, dimensionless
    kp: float
    from_source_tissues: list[str]


class ClearanceRange(BaseModel):
    unit: Literal["L/h"]
    # units-ok: JSON wire boundary, L/h
    p05: float
    # units-ok: JSON wire boundary, L/h
    p50: float
    # units-ok: JSON wire boundary, L/h
    p95: float
    # units-ok: JSON wire boundary, L/h; the single most likely value (MAP), after update only
    most_likely: float | None


class TdmResult(BaseModel):
    """Before/after a Bayesian update with the patient's measured levels."""

    n_levels: int
    # units-ok: JSON wire boundary, hours after the first dose
    measured_times: list[float]
    # units-ok: JSON wire boundary, ug/L
    measured_levels: list[float]
    # units-ok: JSON wire boundary, dimensionless (level - prediction) / assay SD
    weighted_residuals: list[float]
    clearance_before: ClearanceRange
    clearance_after: ClearanceRange
    plasma_after: DisplayBand
    headline_after: list[Metric]
    # units-ok: JSON wire boundary, a count (importance-sampling ESS)
    effective_sample_size: float
    proposals: int
    method: str
    citation: str
    warnings: list[str]
    assumptions: list[str]


class Citation(BaseModel):
    key: str
    identifier: str
    title: str
    year: int


class Snapshot(BaseModel):
    """Everything needed to re-run this result and get the same numbers (SPEC §3)."""

    snapshot_id: str
    """Hash of every field below."""
    request_hash: str
    drug_bundle: str
    physiology_bundle: str
    equations_bundle: str
    code_commit: str
    solver: str
    seed: int
    samples: int


class ClinicianResponse(BaseModel):
    drug: str
    route: str
    times_unit: Literal["h"]
    # units-ok: JSON wire boundary, unit given in times_unit
    times: list[float]
    plasma: DisplayBand
    headline: list[Metric]
    clearance_check: ClearanceCheck
    kidney: Kidney
    drug_values: list[DrugValue]
    kp_used: list[KpRow]
    variability: str
    renal_note: str
    peak_note: str
    assumptions: list[str]
    body_note: str
    grade: Grade
    grade_reasons: list[GradeReason]
    samples: int
    seed: int
    tissues: TissueLevels
    detail: PbpkResponse
    """The full whole-body result (tissues, derived values) for the 'show working' view."""
    citations: list[Citation]
    snapshot: Snapshot
    tdm: TdmResult | None = None


class InteractionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    victim: ClinicianRequest
    victim_start: Time
    """Time of the victim drug's first dose after the other medicine's first dose."""
    medicines: Annotated[list[OtherMedicine], Field(min_length=1, max_length=MAX_OTHER)]
    enzymes: Annotated[list[EnzymeInput], Field(min_length=1, max_length=MAX_ENZYMES)]


class MedicineResult(BaseModel):
    """One other medicine: its level, and the victim's AUC ratio with it alone."""

    name: str
    start: float  # units-ok: JSON wire, hours on the shared clock
    unbound: list[float]  # units-ok: JSON wire, ug/L
    peak_unbound_ug_l: float  # units-ok: JSON wire, unit in the name
    alone: Ratio
    static_alone: float  # units-ok: dimensionless static ratio on the JSON wire
    effects: list[str]
    """Each enzyme it acts on and how, in words."""


class DoseLine(BaseModel):
    """Every dose of one medicine on the shared clock, as simulated (the timeline)."""

    name: str
    role: Literal["victim", "other"]
    dose: str
    route: str
    times: list[float]  # units-ok: JSON wire, hours on the shared clock
    infusion_hours: float | None  # units-ok: JSON wire, hours


class InteractionResponse(BaseModel):
    drug: str
    times_unit: Literal["h"]
    times: list[float]  # units-ok: JSON wire, unit in times_unit
    victim_start: float  # units-ok: JSON wire, unit in times_unit
    schedule: list[DoseLine]
    without: DisplayBand
    with_interaction: DisplayBand
    """With every other medicine at once."""
    medicines: list[MedicineResult]
    medicines_note: str
    enzymes: list[EnzymeCurve]
    auc_ratio: Ratio
    """All other medicines together."""
    combination_note: str | None
    auc_window: str
    static_check: StaticCheck
    method: str
    citations: list[str]
    warnings: list[str]
    assumptions: list[str]
    grade: Grade
    grade_reasons: list[GradeReason]
    samples: int
    seed: int


INTERACTION_METHOD = (
    "Each other medicine's unbound plasma concentration (fu x C, one compartment with "
    "first-order absorption from your CL/F, V/F and ka) acts on the enzymes you listed. Each "
    "enzyme is one pool with first-order turnover: dE/dt = kdeg x (1 + sum of Emax x I / "
    "(EC50 + I)) - (kdeg + sum of kinact x I / (KI + I)) x E, and reversible inhibition A = "
    "1 / (1 + sum of I / Ki), summing over the medicines acting on it. The victim's liver "
    "intrinsic clearance is multiplied by sum of fm x A x E + (1 - sum of fm) at every "
    "moment. Each simulated patient is run without the other medicines, with all of them, "
    "and with each one alone (same sampled clearance), and every AUC ratio is taken patient "
    "by patient."
)
INTERACTION_CITATIONS = [
    "Fahmi OA et al. 2009, Drug Metab Dispos 37:1658-66, doi:10.1124/dmd.108.026252 "
    "(mechanistic static model)",
    "ICH M12 Step 5 (EMA/CHMP/ICH/652460/2022), section 7.5.1.2 and Table 3 (static model "
    "equations; checked against the primary text 2026-12-10)",
]
INTERACTION_BLOCK = (
    "another medicine besides the one entered here interacts with the victim drug: only one "
    "other medicine is modelled at a time on this screen"
)


class RouteListing(BaseModel):
    """One SPEC §7.3 route and whether the engine models it (vp_routes registry)."""

    id: str
    name: str
    status: str
    detail: str
    assumptions: list[str]


class DrugInfo(BaseModel):
    id: str
    name: str
    routes: list[str]
    blocked_routes: dict[str, str]


def _blocked(msg: str) -> HTTPException:
    return HTTPException(422, f"BLOCKED: {msg}")


def _plausible(req: ClinicianRequest) -> None:
    """Refuse entries that no measurement could produce, in the words the screen uses.

    Serum creatinine 0 and a sub-picogram dose used to reach the engine, which raised a
    plain ValueError, which FastAPI turned into ``Internal Server Error`` with no field
    named and no way back (F-041). They are refused here instead, in a sentence that names
    the field and the range, and the screen checks the same bounds before it asks.
    """
    low, high, unit_text = ranges.ACCEPTED["serum_creatinine"]
    creat = req.creatinine.to(unit_text).magnitude
    if not low <= creat <= high:
        raise HTTPException(
            422,
            f"Serum creatinine {display.number(creat)} {display.unit(unit_text)} is outside "
            f"what a measurement could be ({display.span(low, high, unit_text)}), so it looks "
            "like a typing mistake.",
        )
    dose_low, dose_high, dose_unit = ranges.ACCEPTED["dose"]
    dose_mg = req.dose.to(dose_unit).magnitude
    if dose_mg < dose_low:
        raise HTTPException(
            422,
            f"A dose of {display.quantity(req.dose.to('ug').magnitude, 'ug')} is smaller than "
            "anything that can be measured or given (the smallest this accepts is "
            f"{display.quantity(dose_low, dose_unit)}), so it looks like a typing mistake.",
        )
    if dose_mg > dose_high:
        raise HTTPException(
            422,
            f"A dose of {display.quantity(dose_mg, dose_unit)} is larger than any single dose "
            f"this accepts ({display.quantity(dose_high, dose_unit)}), so it looks like a "
            "typing mistake.",
        )


def _check_inputs(req: ClinicianRequest, drug: DrugModel) -> None:
    _plausible(req)
    if req.exclusions:
        reasons = "; ".join(EXCLUSION_TEXT[e] for e in req.exclusions)
        raise _blocked(f"this case is outside what the model covers: {reasons}.")
    if not req.confirmed_none:
        raise HTTPException(422, "confirm that none of the checklist items apply")
    ok, why = availability(req.route, drug.routes, drug.blocked_routes)
    if not ok:
        raise _blocked(why)
    if req.number_of_doses > 1 and req.interval is None:
        raise HTTPException(422, "give the time between doses")
    if (req.route == "iv_infusion") != (req.infusion_duration is not None):
        raise HTTPException(422, "give the infusion duration with the infusion route only")
    if req.number_of_doses == 1 and req.interval is not None:
        raise HTTPException(422, "a single dose has no interval")
    if req.interval is not None and req.interval.to("h").magnitude <= 0:
        raise HTTPException(422, "the time between doses must be positive")


_REFERENCE_GFR = quantity(6.0, "L/h", Dimension.VOLUMETRIC_FLOW)
"""Mid-range adult GFR for the engine's reference physiology.

Only the renal limb uses it, and for a drug cleared by the liver that limb is a rounding
error: Smith 1981 recovered 0.011% to 0.028% of a midazolam dose unchanged in urine. A caller
wanting a patient's own GFR passes their creatinine to ``run`` instead.
"""


def _oral_values(drug: DrugModel) -> Oral:
    """The engine's oral input, from the drug's own sourced records.

    Raises rather than substituting anything: a drug whose oral route is open must have the
    records, and the route is blocked at the registry when it does not (SPEC rule 6).
    """
    if drug.oral is None:
        raise HTTPException(
            500,
            f"{drug.name}: the oral route is open but the drug model carries no oral records",
        )
    return Oral(
        absorption_rate={  # type: ignore[arg-type]
            "median": drug.oral.absorption_rate,
            "cv": drug.oral.absorption_cv,
        },
        fa=drug.oral.fraction_absorbed,
        fg=drug.oral.gut_availability,
    )


def _kidney(req: ClinicianRequest, body: ReferenceBody, eq_src: DraftBundleSource) -> Kidney:
    try:
        egfr = egfr_ckd_epi_2021_cr(req.creatinine, req.age, req.sex, eq_src, acute_care=False)
        bsa = bsa_mosteller(body.height, body.body_weight, eq_src)
    except OutsideValidityError as e:
        raise _blocked(str(e)) from e
    except ValueError as e:
        # The engine's own guards speak plainly enough to show: what must never reach the
        # user is a bare "Internal Server Error" with no field named (F-041).
        raise HTTPException(422, display.sentence(str(e))) from e
    if egfr.verdict.status is DomainStatus.BLOCKED or egfr.reference_bsa is None:
        raise _blocked(f"eGFR: {', '.join(egfr.verdict.reasons)}")
    gfr = check_quantity(
        (egfr.value * bsa.value / egfr.reference_bsa).to("mL/min"), Dimension.VOLUMETRIC_FLOW
    )
    return Kidney(
        egfr_ml_min_173=float(egfr.value.to("mL/min").magnitude),
        body_surface_area_m2=float(bsa.value.to("m**2").magnitude),
        gfr_ml_min=float(gfr.magnitude),
        # The formula is read on screen beside "eGFR 77.4 mL/min/1.73 m²", so it is written
        # the same way: × for multiply and a superscript square (docs/FAULT_LIST.md F-136).
        formula=f"{egfr.formula}; GFR = eGFR × BSA / 1.73 m², BSA (Mosteller) of the "
        "reference body",
        citation=egfr.citation,
        flags=[*egfr.verdict.reasons, *bsa.verdict.reasons],
        note="Midazolam is cleared almost entirely by the liver, so kidney function barely "
        "changes this result; it matters for other drugs.",
    )


def _pbpk_request(
    req: ClinicianRequest, drug: DrugModel, body: ReferenceBody, gfr: pint.Quantity
) -> tuple[PbpkRequest, str]:
    liver = next(t for t in body.tissues if t.name == "liver")
    cl_int = drug.whole_liver_cl_int(liver.part_masses["liver"])
    q_h = _physiology(_body_json(body), gfr).hepatic_blood_flow()
    fu_b = unbound_fraction_in_blood(drug.fu, drug.blood_plasma_ratio)
    cv_obs = drug.observed_clearance_cv()
    cv = intrinsic_clearance_cv(cv_obs, q_h, fu_b, cl_int)
    kp = drug.tissue_kp({t.name: t.part_volumes for t in body.tissues})
    window = quantity(OBSERVATION_HOURS, "h", Dimension.TIME)
    tau = req.interval if req.interval is not None else window
    tail = window if tau.to("h").magnitude < OBSERVATION_HOURS else tau
    horizon = tau * (req.number_of_doses - 1) + tail
    if req.infusion_duration is not None:
        # The observation window starts when the last infusion ends.
        horizon = horizon + req.infusion_duration
    zero_flow = quantity(0, "L/h", Dimension.VOLUMETRIC_FLOW)
    no_reabsorption = quantity(0, "dimensionless", Dimension.DIMENSIONLESS)
    pbpk = PbpkRequest(
        sex=req.sex,
        age=req.age,
        gfr=gfr,
        drug=Drug(
            fu=drug.fu,
            blood_plasma_ratio=drug.blood_plasma_ratio,
            kp=kp,
            hepatic_intrinsic_clearance={"median": cl_int, "cv": cv},  # type: ignore[arg-type]
            renal_secretion=zero_flow,
            fraction_reabsorbed=no_reabsorption,
        ),
        route=req.route,
        oral=_oral_values(drug) if req.route == "oral" else None,
        infusion_duration=req.infusion_duration,
        dose=req.dose,
        interval=tau,
        number_of_doses=req.number_of_doses,
        horizon=horizon,
        samples=SAMPLES,
        seed=SEED,
    )
    cv_obs_pct = cv_obs.to("percent").magnitude
    variability = (
        f"Between-person spread: plasma clearance of midazolam varied with CV = SD / mean = "
        f"{drug.observed_clearance_sd.to('L/h').magnitude:g} / "
        f"{drug.observed_clearance_mean.to('L/h').magnitude:g} = {cv_obs_pct:.0f}% in healthy "
        "volunteers. All of it is put on liver intrinsic clearance: CV(CL_int) = CV(CL) / F_H "
        f"= {cv.to('percent').magnitude:.0f}% for this body (MODEL_ASSUMPTIONS A-0027)."
    )
    return pbpk, variability


def _metrics(run: PbpkRun, last_dose_h: float, *, infusion_h: float = 0.0) -> list[Metric]:
    c = run.plasma.to(DISPLAY_UNIT).magnitude
    grid_h = run.grid.to("h").magnitude
    aucs = np.array(
        [
            auc(run.grid, quantity_array(row, DISPLAY_UNIT), AucMethod.LINEAR_UP_LOG_DOWN)
            .to("ug*h/L")
            .magnitude
            for row in c
        ]
    )
    end_h = float(grid_h[-1])

    def metric(name: str, unit: str, values: np.ndarray, explanation: str) -> Metric:
        p = {q: float(np.percentile(values, q)) for q in (P_LOW, P_MID, P_HIGH)}
        return Metric(
            name=name, unit=unit, p05=p[P_LOW], p50=p[P_MID], p95=p[P_HIGH], explanation=explanation
        )

    after = last_dose_h + infusion_h
    what = "the end of the last infusion" if infusion_h > 0 else "the last dose"
    return [
        metric(
            f"Plasma level {LEVEL_AFTER_H:g} h after {what}",
            DISPLAY_UNIT,
            np.array([np.interp(after + LEVEL_AFTER_H, grid_h, row) for row in c]),
            "Total (bound + unbound) plasma concentration, linearly interpolated between the "
            "two nearest simulated times.",
        ),
        metric(
            f"Plasma level {end_h - after:g} h after {what}",
            DISPLAY_UNIT,
            c[:, -1],
            "Total plasma concentration at the end of the simulated period.",
        ),
        metric(
            f"Total exposure (AUC 0 to {end_h:g} h)",
            "ug*h/L",
            aucs,
            "Area under the plasma curve, linear-up / log-down trapezoids.",
        ),
    ]


def _clearance_check(drug: DrugModel, run: PbpkRun, body: ReferenceBody) -> ClearanceCheck:
    plasma_cl = plasma_clearance(drug, run.phys, run.mc.parameters["cl_int"]).to("L/h").magnitude
    p = {q: float(np.percentile(plasma_cl, q)) for q in (P_LOW, P_MID, P_HIGH)}
    pop = drug.observed_population
    src = next(v.source for v in drug.values if v.key.endswith("iv_clearance_mean_healthy"))
    return ClearanceCheck(
        unit="L/h",
        predicted_p05=p[P_LOW],
        predicted_p50=p[P_MID],
        predicted_p95=p[P_HIGH],
        observed_mean=float(drug.observed_clearance_mean.to("L/h").magnitude),
        observed_sd=float(drug.observed_clearance_sd.to("L/h").magnitude),
        observed_population=pop,
        observed_source=src,
        note=(
            "The model's average clearance comes from liver data (Björkman 2005), not from this "
            "study; only the spread (CV) comes from it. Plasma CL = (B:P) x (CL_H + CL_R), "
            f"for this {body.sex} reference body aged {body.age.to('year').magnitude:g} y."
        ),
    )


TDM_METHOD = (
    "MAP estimate of liver intrinsic clearance (CL_int) from the measured levels and the "
    "population prior: minimise "
    "OBJ = sum_i [(y_i - f_i)^2 / s_i^2 + ln s_i^2] + eta^2 / omega^2, "
    "with CL_int = median x exp(eta), omega^2 = ln(1 + CV^2) and "
    "s_i^2 = SD^2 + (CV_assay x f_i)^2. "
    "The 5th to 95th percentile comes from the full posterior (sampling importance resampling "
    "around the estimate), and the updated curve simulates those posterior samples."
)
TDM_CITATION = (
    "Sheiner LB, Beal SL. Bayesian individualization of pharmacokinetics: simple implementation "
    "and comparison with non-Bayesian methods. J Pharm Sci 1982;71:1344-8. "
    "doi:10.1002/jps.2600711209"
)
TDM_SOURCE = Citation(
    key="sheiner_1982",
    identifier="doi:10.1002/jps.2600711209",
    title="Bayesian individualization of pharmacokinetics: simple implementation and comparison "
    "with non-Bayesian methods",
    year=1982,  # literal-ok: publication year of the cited paper
)


def _early_mask(times_h: list[float], req: PbpkRequest, number_of_doses: int) -> list[bool]:
    """True from each dose start until LEVEL_AFTER_H after the dose (or infusion) ends."""
    tau = interval_h(req)
    span = _infusion_h(req) + LEVEL_AFTER_H
    starts = [i * tau for i in range(number_of_doses)]
    return [any(d <= t < d + span for d in starts) for t in times_h]


def _tissue_levels(
    detail: PbpkResponse, req: PbpkRequest, number_of_doses: int, *, tdm: bool
) -> TissueLevels:
    ug = quantity(1, "mg/L").to(DISPLAY_UNIT).magnitude
    for t in detail.tissues:
        if t.curve.unit != "mg/L":
            raise ValueError(f"tissue {t.name} curve in {t.curve.unit}, expected mg/L")
    return TissueLevels(
        levels=[
            TissueLevel(
                tissue=t.name,
                band=DisplayBand(
                    unit="ug/L",
                    p05=[v * ug for v in t.curve.p05],
                    p50=[v * ug for v in t.curve.p50],
                    p95=[v * ug for v in t.curve.p95],
                ),
                kp=t.kp,
            )
            for t in detail.tissues
        ],
        early=_early_mask(detail.times, req, number_of_doses),
        note=TISSUE_NOTE + (TISSUE_TDM_NOTE if tdm else ""),
    )


def _infusion_h(req: PbpkRequest) -> float:
    """Length of each infusion in hours, 0 for a bolus."""
    d = req.infusion_duration
    return 0.0 if d is None else float(d.to("h").magnitude)


def _tdm_result(  # noqa: PLR0913
    tdm: TdmInput,
    upd: TdmUpdate,
    drug: DrugModel,
    run: PbpkRun,
    last_dose_h: float,
    *,
    infusion_h: float,
) -> TdmResult:
    phys = run.phys
    prior = upd.cl_int_before
    q = np.array([P_LOW, P_MID, P_HIGH], dtype=np.float64) / 100  # literal-ok: percent to fraction
    b = plasma_clearance(drug, phys, prior.from_uniform(q)).to("L/h").magnitude
    post = upd.posterior_run.mc.parameters["cl_int"].to("L/h").magnitude
    a = (
        plasma_clearance(
            drug, phys, quantity_array(np.percentile(post, [P_LOW, P_MID, P_HIGH]), "L/h")
        )
        .to("L/h")
        .magnitude
    )
    most_likely = (
        plasma_clearance(
            drug,
            phys,
            quantity_array(np.array([upd.fit.estimates["cl_int"].to("L/h").magnitude]), "L/h"),
        )
        .to("L/h")
        .magnitude
    )
    c = upd.posterior_run.plasma.to(DISPLAY_UNIT).magnitude
    ordered = sorted(tdm.levels, key=lambda lv: lv.time_after_first_dose.to("h").magnitude)
    return TdmResult(
        n_levels=len(ordered),
        measured_times=[float(lv.time_after_first_dose.to("h").magnitude) for lv in ordered],
        measured_levels=[float(lv.level.to(DISPLAY_UNIT).magnitude) for lv in ordered],
        weighted_residuals=[float(w) for w in upd.weighted_residuals.magnitude],
        clearance_before=ClearanceRange(
            unit="L/h", p05=float(b[0]), p50=float(b[1]), p95=float(b[2]), most_likely=None
        ),
        clearance_after=ClearanceRange(
            unit="L/h",
            p05=float(a[0]),
            p50=float(a[1]),
            p95=float(a[2]),
            most_likely=float(most_likely[0]),
        ),
        plasma_after=DisplayBand(
            unit="ug/L",
            p05=[float(v) for v in np.percentile(c, P_LOW, axis=0)],
            p50=[float(v) for v in np.percentile(c, P_MID, axis=0)],
            p95=[float(v) for v in np.percentile(c, P_HIGH, axis=0)],
        ),
        headline_after=_metrics(upd.posterior_run, last_dose_h, infusion_h=infusion_h),
        effective_sample_size=upd.effective_sample_size,
        proposals=upd.n_proposals,
        method=TDM_METHOD,
        citation=TDM_CITATION,
        warnings=upd.warnings,
        assumptions=["A-0029", "A-0030"],
    )


@dataclass(frozen=True)
class _Prepared:
    drug: DrugModel
    body: ReferenceBody
    kidney: Kidney
    pbpk_req: PbpkRequest
    variability: str


@dataclass(frozen=True)
class _Context:
    drugs: dict[str, DrugModel]
    phys_src: DraftBundleSource
    phys_keys: list[str]
    eq_src: DraftBundleSource

    def prepare(self, req: ClinicianRequest) -> _Prepared:
        """Checks, reference body, kidney and PBPK request shared by every doctor-screen run."""
        if req.drug not in self.drugs:
            raise HTTPException(422, f"no drug model for {req.drug!r}")
        drug = self.drugs[req.drug]
        _check_inputs(req, drug)
        try:
            body = reference_body(self.phys_src, self.phys_keys, req.sex, req.age)
        except OutsideValidityError as e:
            raise HTTPException(422, str(e)) from e
        kidney = _kidney(req, body, self.eq_src)
        gfr = quantity(kidney.gfr_ml_min, "mL/min", Dimension.VOLUMETRIC_FLOW)
        pbpk_req, variability = _pbpk_request(req, drug, body, gfr)
        return _Prepared(drug, body, kidney, pbpk_req, variability)


KIDNEY_SOURCES = ("inker_2021", "mosteller_1987")
"""Equation-bundle sources the doctor screen uses: CKD-EPI 2021 and Mosteller BSA."""


@lru_cache(maxsize=1)
def code_commit() -> str:
    """The code version for the snapshot: VP_CODE_COMMIT if set, else git, else 'unknown'."""
    env = os.environ.get("VP_CODE_COMMIT")
    if env:
        return env
    try:
        out = subprocess.run(
            ["git", "rev-parse", "HEAD"],  # noqa: S607
            cwd=Path(__file__).parent,
            capture_output=True,
            text=True,
            timeout=5,  # literal-ok: seconds to wait for git
            check=True,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown (not a git checkout and VP_CODE_COMMIT not set)"
    return out.stdout.strip()


def _citations(bundles: list[tuple[DraftBundle, tuple[str, ...] | None]]) -> list[Citation]:
    out: list[Citation] = []
    for b, keys in bundles:
        for src in b.sources:
            if keys is None or src.key in keys:
                out.append(
                    Citation(key=src.key, identifier=src.identifier, title=src.title, year=src.year)
                )
    return out


@dataclass(frozen=True)
class ClinicianEngine:
    """The doctor-screen simulation, loaded once from the three draft bundles."""

    run: Callable[[ClinicianRequest], ClinicianResponse]
    interaction: Callable[[InteractionRequest], InteractionResponse]
    drugs: dict[str, DrugModel]
    physiology: Callable[[str, pint.Quantity], Physiology]
    """Reference physiology for a sex and age, built the way a run builds it.

    Exposed so that a caller needing a system value the screens also use, such as liver blood
    flow for an oral bioavailability, reads the same bundle through the same path instead of
    loading it a second time and drifting from it.
    """


def build_engine(
    physiology_bundle: Path, equations_bundle: Path, drug_bundle: Path
) -> ClinicianEngine:
    """Load the bundles once; the demo router and saved runs both call the returned engine."""
    phys_bundle = load_bundle(physiology_bundle)
    phys_sources = [f"{s.key}: {s.identifier}" for s in phys_bundle.sources]
    dbundle = load_bundle(drug_bundle)
    eq_bundle = load_bundle(equations_bundle)
    drugs = {m.spec_id: m for m in [load_drug_model(dbundle, "midazolam")]}
    ctx = _Context(
        drugs=drugs,
        phys_src=DraftBundleSource(phys_bundle),
        phys_keys=[r.key for r in phys_bundle.records],
        eq_src=DraftBundleSource(eq_bundle),
    )
    missing = set(KIDNEY_SOURCES) - {x.key for x in eq_bundle.sources}
    if missing:
        raise ValueError(f"equations bundle lacks sources {sorted(missing)}")
    citations = _citations([(dbundle, None), (phys_bundle, None), (eq_bundle, KIDNEY_SOURCES)])

    def snapshot(req: ClinicianRequest, solver: str, seed: int, samples: int) -> Snapshot:
        snap = Snapshot(
            snapshot_id="",
            request_hash=canonical_hash(req.model_dump(mode="json")),
            drug_bundle=dbundle.hash,
            physiology_bundle=phys_bundle.hash,
            equations_bundle=eq_bundle.hash,
            code_commit=code_commit(),
            solver=solver,
            seed=seed,
            samples=samples,
        )
        sid = canonical_hash(snap.model_dump(mode="json", exclude={"snapshot_id"}))
        return snap.model_copy(update={"snapshot_id": sid})

    def run_clinician(req: ClinicianRequest) -> ClinicianResponse:
        prep = ctx.prepare(req)
        drug, body, kidney, pbpk_req, variability = (
            prep.drug,
            prep.body,
            prep.kidney,
            prep.pbpk_req,
            prep.variability,
        )
        run = run_pbpk(pbpk_req, body)
        reasons = [
            GradeReason(
                code="DRUG_MODEL_UNVERIFIED",
                message=f"{drug.name} model built from {len(drug.records)} draft records "
                "nobody has checked yet",
            ),
            body_reason(body),
            NOT_SCALED_REASON,
            *_route_validation_reasons(drug.spec_id, req.route),
        ]
        detail = pbpk_response(
            pbpk_req, body, run, sources=phys_sources, grade=Grade.D, grade_reasons=reasons
        )
        ug = quantity(1, "mg/L").to(DISPLAY_UNIT).magnitude
        last_dose_h = interval_h(pbpk_req) * (req.number_of_doses - 1)
        tdm = None
        if req.tdm is not None:
            upd = bayes_update(req.tdm, pbpk_req, body, drug, run, samples=SAMPLES, seed=SEED)
            tdm = _tdm_result(
                req.tdm, upd, drug, run, last_dose_h, infusion_h=_infusion_h(pbpk_req)
            )
        kp = pbpk_req.drug.kp
        kp_map = DRUG_SPECS[drug.spec_id].kp_map
        return ClinicianResponse(
            drug=drug.name,
            route=req.route,
            times_unit="h",
            times=detail.times,
            plasma=DisplayBand(
                unit="ug/L",
                p05=[v * ug for v in detail.plasma.p05],
                p50=[v * ug for v in detail.plasma.p50],
                p95=[v * ug for v in detail.plasma.p95],
            ),
            headline=_metrics(run, last_dose_h, infusion_h=_infusion_h(pbpk_req)),
            clearance_check=_clearance_check(drug, run, body),
            kidney=kidney,
            drug_values=[
                DrugValue(
                    key=v.key,
                    value=float(v.value.magnitude),
                    unit=f"{v.value.units:~}" or "dimensionless",
                    source=v.source,
                    source_locator=v.source_locator,
                    population=v.population,
                    note=v.note,
                    verified=v.verified,
                )
                for v in drug.values
            ],
            kp_used=[
                KpRow(
                    tissue=t,
                    kp=float(kp[t].to("").magnitude),
                    from_source_tissues=[f"{p.body_part}: {p.source_tissue}" for p in kp_map[t]],
                )
                for t in kp
            ],
            variability=variability,
            renal_note=drug.renal_note,
            peak_note=PEAK_NOTES[req.route],
            assumptions=[*drug.mapping_assumptions, "A-0027", *ROUTE_ASSUMPTIONS[req.route]],
            body_note=(
                f"Body: the reference {body.sex} aged {body.age.to('year').magnitude:g} y "
                f"({body.body_weight.to('kg').magnitude:.1f} kg, "
                f"{body.height.to('cm').magnitude:.0f} cm). Weight and height are not asked "
                "yet because scaling the body to the patient is not built (A-0023)."
            ),
            grade=Grade.D,
            grade_reasons=reasons,
            samples=run.mc.n,
            seed=run.mc.seed,
            tissues=_tissue_levels(detail, pbpk_req, req.number_of_doses, tdm=tdm is not None),
            detail=detail,
            citations=[
                *citations,
                *([TDM_SOURCE] if tdm else []),
            ],
            snapshot=snapshot(req, detail.solver, run.mc.seed, run.mc.n),
            tdm=tdm,
        )

    def interaction(req: InteractionRequest) -> InteractionResponse:
        v = req.victim
        if v.tdm is not None:
            raise HTTPException(422, "measured levels are not used on the interactions screen")
        if "interacting_medicine" in v.exclusions:
            raise _blocked(INTERACTION_BLOCK + ".")
        prep = ctx.prepare(v)
        drug, body = prep.drug, prep.body
        run = run_interaction(
            InteractionSetup(
                pbpk_req=prep.pbpk_req,
                body=body,
                drug=drug,
                medicines=tuple(req.medicines),
                enzymes=tuple(req.enzymes),
                victim_start=req.victim_start,
            )
        )
        reasons = _interaction_reasons(req, drug, body)
        return _interaction_response(req, drug, run, reasons)

    def physiology(sex: str, age: pint.Quantity) -> Physiology:
        if sex not in ("female", "male"):
            raise ValueError(f"sex must be female or male, got {sex!r}")
        body = reference_body(ctx.phys_src, ctx.phys_keys, sex, age)  # type: ignore[arg-type]
        return physiology_from_reference(body, _REFERENCE_GFR)

    return ClinicianEngine(
        run=run_clinician, interaction=interaction, drugs=drugs, physiology=physiology
    )


def router(engine: ClinicianEngine, ranges: "RangesResponse | None" = None) -> APIRouter:
    """Doctor-screen endpoints (demo mode): typed-in values only, nothing stored."""
    r = APIRouter(prefix="/api/v1/demo/clinician", tags=["demo"])

    @r.get("/drugs")
    def list_drugs() -> list[DrugInfo]:
        return [
            DrugInfo(
                id=d.spec_id,
                name=d.name,
                routes=list(d.routes),
                blocked_routes=d.blocked_routes,
            )
            for d in engine.drugs.values()
        ]

    @r.get("/routes")
    def list_routes() -> list[RouteListing]:
        return [
            RouteListing(
                id=x.id,
                name=x.name,
                status=x.status.value,
                detail=x.detail,
                assumptions=list(x.assumptions),
            )
            for x in ROUTES
        ]

    @r.post("/simulate")
    def simulate(req: ClinicianRequest) -> ClinicianResponse:
        return engine.run(req)

    @r.post("/report", response_class=HTMLResponse)
    def report(req: ClinicianRequest) -> HTMLResponse:
        res = engine.run(req)
        name = f"virtualpatient-report-{res.snapshot.snapshot_id[:12]}.html"
        return HTMLResponse(
            render_report(to_report(req, res, ranges)),
            headers={"Content-Disposition": f'attachment; filename="{name}"'},
        )

    @r.post("/interaction")
    def interaction(req: InteractionRequest) -> InteractionResponse:
        return engine.interaction(req)

    return r


def _band(conc: pint.Quantity) -> DisplayBand:
    c = conc.to(DISPLAY_UNIT).magnitude
    p = {q: np.percentile(c, q, axis=0) for q in (P_LOW, P_MID, P_HIGH)}
    return DisplayBand(
        unit="ug/L",
        p05=[float(x) for x in p[P_LOW]],
        p50=[float(x) for x in p[P_MID]],
        p95=[float(x) for x in p[P_HIGH]],
    )


def _ratio(r: np.ndarray) -> Ratio:
    return Ratio(
        p05=float(np.percentile(r, P_LOW)),
        p50=float(np.percentile(r, P_MID)),
        p95=float(np.percentile(r, P_HIGH)),
    )


def _effects_in_words(m: OtherMedicine) -> list[str]:
    out: list[str] = []
    for e in m.effects:
        how: list[str] = []
        if e.ki is not None:
            how.append(f"reversible inhibition (Ki {e.ki.to(DISPLAY_UNIT).magnitude:.3g} µg/L)")
        if e.kinact is not None and e.ki_inact is not None:
            how.append(
                f"inactivation (kinact {e.kinact.to('1/h').magnitude:.3g} /h, KI "
                f"{e.ki_inact.to(DISPLAY_UNIT).magnitude:.3g} µg/L)"
            )
        if e.emax is not None and e.ec50 is not None:
            how.append(
                f"induction (Emax {e.emax.to('').magnitude:.3g}, EC50 "
                f"{e.ec50.to(DISPLAY_UNIT).magnitude:.3g} µg/L)"
            )
        out.append(f"{e.enzyme}: " + ", ".join(how))
    return out


def _amount(q: pint.Quantity) -> str:
    return f"{q.to('mg').magnitude:g} mg"


def _schedule(req: InteractionRequest, drug: DrugModel) -> list[DoseLine]:
    v = req.victim
    start = float(req.victim_start.to("h").magnitude)
    tau = 0.0 if v.interval is None else float(v.interval.to("h").magnitude)
    infusion = (
        float(v.infusion_duration.to("h").magnitude)
        if v.route == "iv_infusion" and v.infusion_duration is not None
        else None
    )
    victim = DoseLine(
        name=drug.name,
        role="victim",
        dose=_amount(v.dose),
        # The registry is the only place a route is named. A table here gave the same
        # route two names in one app: "IV bolus" on this timeline, "Intravenous bolus"
        # on the doctor screen (F-220).
        route=route_info(v.route).name,
        times=[start + tau * k for k in range(v.number_of_doses)],
        infusion_hours=infusion,
    )
    others = [
        DoseLine(
            name=m.name,
            role="other",
            dose=_amount(m.dose),
            # Every other medicine is modelled as oral population pharmacokinetics.
            route=route_info("oral").name,
            times=[float(t) for t in m.dose_times_h()],
            infusion_hours=None,
        )
        for m in req.medicines
    ]
    return [victim, *others]


COMBINATION_NOTE = (
    "Together is not the product of the single ratios: the medicines act on the same liver "
    "clearance, so their effects on it add (and reversible inhibitors of one enzyme compete), "
    "and the victim's clearance through the liver is limited by blood flow. Compare the "
    "'together' ratio with each medicine alone."
)


def _interaction_response(
    req: InteractionRequest, drug: DrugModel, run: InteractionRun, reasons: list[GradeReason]
) -> InteractionResponse:
    bp = drug.blood_plasma_ratio
    without = run.without.concentrations[VENOUS] / bp
    with_ = run.together.concentrations[VENOUS] / bp
    start = float(run.victim_start.to("h").magnitude)
    end = float(run.end.to("h").magnitude)
    several = len(req.medicines) > 1
    return InteractionResponse(
        drug=drug.name,
        times_unit="h",
        times=[float(t) for t in run.grid.to("h").magnitude],
        victim_start=start,
        schedule=_schedule(req, drug),
        without=_band(without),
        with_interaction=_band(with_),
        medicines=[
            MedicineResult(
                name=m.name,
                start=float(m.start.to("h").magnitude),
                unbound=[float(x) for x in exp.unbound.to(DISPLAY_UNIT).magnitude],
                peak_unbound_ug_l=float(peak.to(DISPLAY_UNIT).magnitude),
                alone=_ratio(alone.to("dimensionless").magnitude),
                static_alone=static,
                effects=_effects_in_words(m),
            )
            for m, exp, peak, alone, static in zip(
                req.medicines, run.exposures, run.peaks, run.alone, run.static_alone, strict=True
            )
        ],
        medicines_note=(
            "Unbound plasma concentration of each other medicine, from the values you typed. "
            "It has no spread: no between-person variability for it is on record (A-0032). The "
            "other medicines do not change each other's levels in this model (A-0042)."
        ),
        enzymes=[
            EnzymeCurve(
                name=act.enzyme,
                reversible=[float(x) for x in act.reversible.to("").magnitude],
                amount=[float(x) for x in act.amount.to("").magnitude],
                activity=[float(x) for x in act.activity.to("").magnitude],
            )
            for act in run.activities
        ],
        auc_ratio=_ratio(run.auc_ratio.to("dimensionless").magnitude),
        combination_note=COMBINATION_NOTE if several else None,
        auc_window=f"AUC of {drug.name} plasma from its first dose ({start:g} h) to {end:g} h, "
        f"with the other {'medicines' if several else 'medicine'} divided by without, for "
        "each simulated patient",
        static_check=run.static,
        method=INTERACTION_METHOD,
        citations=INTERACTION_CITATIONS,
        warnings=run.warnings,
        assumptions=[
            "A-0031",
            "A-0032",
            "A-0033",
            "A-0042",
            *drug.mapping_assumptions,
            "A-0027",
            # The victim is simulated on its route like any other result, so the route's own
            # assumptions belong here too. A-0053 is only about an oral dose: the gut wall is
            # held fixed, so a gut-wall inhibitor's effect on an oral dose is under-predicted.
            *ROUTE_ASSUMPTIONS[req.victim.route],
            *(("A-0053",) if req.victim.route == "oral" else ()),
        ],
        grade=Grade.D,
        grade_reasons=reasons,
        samples=run.without.n,
        seed=run.without.seed,
    )


ROUTE_GROUP_OF = {"iv_bolus": "intravenous", "iv_infusion": "intravenous", "oral": "oral"}
"""Which validated route group each route belongs to; see vp_validation.acceptance."""


def _route_validation_reasons(drug_id: str, route: str) -> list[GradeReason]:
    """What is known about THIS route's accuracy, read from the stored validation record.

    Per route, because SPEC paragraph 7.3 and paragraph 10 make validation per route, and a
    prescriber reading a result for one route must not be reassured by another's. The text
    comes from the same file CI enforces, so the screen and the build cannot tell two stories.

    A route the record does not cover is reported as not compared. It is never reported as
    accepted by default.
    """
    group = ROUTE_GROUP_OF.get(route)
    if group is None:
        return [
            GradeReason(
                code="ROUTE_NOT_COMPARED",
                message=f"nothing has been compared for the {route} route: treat this as "
                "indicative only",
            )
        ]
    try:
        accepted, arms, note = route_group_status(drug_id, group)
    except (FileNotFoundError, KeyError, ValueError):
        return [
            GradeReason(
                code="ROUTE_NOT_COMPARED",
                message=f"no stored validation record for {drug_id} by the {group} route, so "
                "nothing can be said about how accurate this is",
            )
        ]
    if accepted:
        return [
            GradeReason(
                code="MODEL_NOT_VALIDATED",
                message=f"the {group} route meets the acceptance rule against {arms} published "
                "arms, which is not the same as a validated model: one drug, one reference "
                "body. The Validation screen lists what was compared and against what",
            )
        ]
    return [
        GradeReason(
            code="ROUTE_NOT_ACCEPTED",
            message=f"the {group} route does NOT meet the acceptance rule against {arms} "
            f"published arms. {note} Treat this exposure as indicative only",
        )
    ]


def _interaction_reasons(
    req: InteractionRequest, drug: DrugModel, body: ReferenceBody
) -> list[GradeReason]:
    return [
        GradeReason(
            code="PERPETRATOR_TYPED",
            message=f"{', '.join(m.name for m in req.medicines)}: pharmacokinetics and every "
            "interaction constant were typed in, not taken from checked records",
        ),
        GradeReason(
            code="FM_TYPED",
            message=f"fraction of {drug.name} clearance through "
            f"{', '.join(e.name for e in req.enzymes)} (fm) was typed in: no sourced value "
            "is on record",
        ),
        GradeReason(
            code="DRUG_MODEL_UNVERIFIED",
            message=f"{drug.name} model built from {len(drug.records)} draft records "
            "nobody has checked yet",
        ),
        body_reason(body),
        NOT_SCALED_REASON,
        GradeReason(
            code="INTERACTION_NOT_VALIDATED",
            message="the interaction engine is checked against exact mathematics only, "
            "not against any clinical interaction study yet",
        ),
    ]
