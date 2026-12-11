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

from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import pint
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from vp_api.demo import MAX_DOSES
from vp_api.pbpk_demo import (
    NOT_SCALED_REASON,
    Drug,
    PbpkRequest,
    PbpkResponse,
    PbpkRun,
    _body_json,
    _physiology,
    body_reason,
    pbpk_response,
    run_pbpk,
)
from vp_core import DomainStatus, Grade, GradeReason
from vp_drug.small_molecule import DRUG_SPECS, DrugModel, load_drug_model
from vp_evidence.drafts import load_bundle
from vp_patient.coefficients import DraftBundleSource
from vp_patient.equations import OutsideValidityError, bsa_mosteller, egfr_ckd_epi_2021_cr
from vp_patient.reference_body import ReferenceBody, reference_body
from vp_pk.clearance import (
    intrinsic_clearance_cv,
    unbound_fraction_in_blood,
    well_stirred_hepatic_clearance,
)
from vp_pk.nca import AucMethod, auc
from vp_units import Dimension, check_quantity, quantity, quantity_array
from vp_units.pydantic_types import Mass, MolarConcentration, Time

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


class ClinicianRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sex: Literal["female", "male"]
    age: Time
    creatinine: MolarConcentration
    exclusions: list[Exclusion]
    confirmed_none: bool
    """The clinician confirmed that nothing on the checklist applies."""
    drug: str = Field(min_length=1)
    route: Literal["iv_bolus", "oral"]
    dose: Mass
    number_of_doses: Annotated[int, Field(ge=1, le=MAX_DOSES)]
    interval: Time | None = None


class DisplayBand(BaseModel):
    unit: Literal["ug/L"]
    # units-ok: JSON wire boundary, unit given in ``unit``
    p05: list[float]
    # units-ok: JSON wire boundary, unit given in ``unit``
    p50: list[float]
    # units-ok: JSON wire boundary, unit given in ``unit``
    p95: list[float]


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
    detail: PbpkResponse
    """The full whole-body result (tissues, derived values) for the 'show working' view."""


class DrugInfo(BaseModel):
    id: str
    name: str
    routes: list[str]
    blocked_routes: dict[str, str]


def _blocked(msg: str) -> HTTPException:
    return HTTPException(422, f"BLOCKED: {msg}")


def _check_inputs(req: ClinicianRequest, drug: DrugModel) -> None:
    if req.exclusions:
        reasons = "; ".join(EXCLUSION_TEXT[e] for e in req.exclusions)
        raise _blocked(f"this case is outside what the model covers: {reasons}.")
    if not req.confirmed_none:
        raise HTTPException(422, "confirm that none of the checklist items apply")
    if req.route not in drug.routes:
        raise _blocked(drug.blocked_routes.get(req.route, f"route {req.route} not covered"))
    if req.number_of_doses > 1 and req.interval is None:
        raise HTTPException(422, "give the time between doses")
    if req.number_of_doses == 1 and req.interval is not None:
        raise HTTPException(422, "a single dose has no interval")
    if req.interval is not None and req.interval.to("h").magnitude <= 0:
        raise HTTPException(422, "the time between doses must be positive")


def _kidney(req: ClinicianRequest, body: ReferenceBody, eq_src: DraftBundleSource) -> Kidney:
    try:
        egfr = egfr_ckd_epi_2021_cr(req.creatinine, req.age, req.sex, eq_src, acute_care=False)
        bsa = bsa_mosteller(body.height, body.body_weight, eq_src)
    except OutsideValidityError as e:
        raise _blocked(str(e)) from e
    if egfr.verdict.status is DomainStatus.BLOCKED or egfr.reference_bsa is None:
        raise _blocked(f"eGFR: {', '.join(egfr.verdict.reasons)}")
    gfr = check_quantity(
        (egfr.value * bsa.value / egfr.reference_bsa).to("mL/min"), Dimension.VOLUMETRIC_FLOW
    )
    return Kidney(
        egfr_ml_min_173=float(egfr.value.to("mL/min").magnitude),
        body_surface_area_m2=float(bsa.value.to("m**2").magnitude),
        gfr_ml_min=float(gfr.magnitude),
        formula=f"{egfr.formula}; GFR = eGFR x BSA / 1.73 m2, BSA (Mosteller) of the "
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
        route="iv_bolus",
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


def _metrics(run: PbpkRun, last_dose_h: float) -> list[Metric]:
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

    return [
        metric(
            f"Plasma level {LEVEL_AFTER_H:g} h after the last dose",
            DISPLAY_UNIT,
            np.array([np.interp(last_dose_h + LEVEL_AFTER_H, grid_h, row) for row in c]),
            "Total (bound + unbound) plasma concentration, linearly interpolated between the "
            "two nearest simulated times.",
        ),
        metric(
            f"Plasma level {end_h - last_dose_h:g} h after the last dose",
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
    q_h = run.phys.hepatic_blood_flow()
    fu_b = unbound_fraction_in_blood(drug.fu, drug.blood_plasma_ratio)
    bp = float(drug.blood_plasma_ratio.to("").magnitude)
    k = run.phys.tissue("kidney").flow().to("L/h").magnitude
    x = float((drug.fu * run.phys.gfr).to("L/h").magnitude) / bp
    renal_blood = k * x / (k + x)
    cl_ints = run.mc.parameters["cl_int"]
    plasma_cl = np.array(
        [
            bp
            * (
                well_stirred_hepatic_clearance(q_h, fu_b, quantity(float(v), "L/h"))
                .to("L/h")
                .magnitude
                + renal_blood
            )
            for v in cl_ints.to("L/h").magnitude
        ]
    )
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


def router(physiology_bundle: Path, equations_bundle: Path, drug_bundle: Path) -> APIRouter:
    phys_bundle = load_bundle(physiology_bundle)
    phys_src = DraftBundleSource(phys_bundle)
    phys_keys = [r.key for r in phys_bundle.records]
    phys_sources = [f"{s.key}: {s.identifier}" for s in phys_bundle.sources]
    eq_src = DraftBundleSource(load_bundle(equations_bundle))
    dbundle = load_bundle(drug_bundle)
    drugs = {m.spec_id: m for m in [load_drug_model(dbundle, "midazolam")]}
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
            for d in drugs.values()
        ]

    @r.post("/simulate")
    def simulate(req: ClinicianRequest) -> ClinicianResponse:
        if req.drug not in drugs:
            raise HTTPException(422, f"no drug model for {req.drug!r}")
        drug = drugs[req.drug]
        _check_inputs(req, drug)
        try:
            body = reference_body(phys_src, phys_keys, req.sex, req.age)
        except OutsideValidityError as e:
            raise HTTPException(422, str(e)) from e
        kidney = _kidney(req, body, eq_src)
        gfr = quantity(kidney.gfr_ml_min, "mL/min", Dimension.VOLUMETRIC_FLOW)
        pbpk_req, variability = _pbpk_request(req, drug, body, gfr)
        run = run_pbpk(pbpk_req, body)
        reasons = [
            GradeReason(
                code="DRUG_MODEL_UNVERIFIED",
                message=f"{drug.name} model built from {len(drug.records)} draft records "
                "nobody has checked yet",
            ),
            body_reason(body),
            NOT_SCALED_REASON,
            GradeReason(
                code="MODEL_NOT_VALIDATED",
                message="checked against one study of healthy volunteers so far; not validated "
                "(docs/VALIDATION.md)",
            ),
        ]
        detail = pbpk_response(
            pbpk_req, body, run, sources=phys_sources, grade=Grade.D, grade_reasons=reasons
        )
        ug = quantity(1, "mg/L").to(DISPLAY_UNIT).magnitude
        last_dose_h = float((pbpk_req.interval * (req.number_of_doses - 1)).to("h").magnitude)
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
            headline=_metrics(run, last_dose_h),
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
            peak_note=NO_PEAK_NOTE,
            assumptions=[*drug.mapping_assumptions, "A-0027", "A-0028"],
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
            detail=detail,
        )

    return r
