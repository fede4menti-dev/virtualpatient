"""Whole-body PBPK demo: the sourced reference adult body with drug values typed by the user.

Safety rules (as for the other demo endpoints):
* Off unless VP_DEMO_MODE=1. Never enable it in a clinical deployment.
* No patient data: sex and age only select the reference individual; nothing is stored.
* The body comes from unverified draft records (Schlender 2016 and others); the drug values are
  typed by the user. Every response is grade D and says both, plus that the body is the
  reference individual, not scaled to anyone (MODEL_ASSUMPTIONS A-0023).
"""

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import pint
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from vp_api import messages
from vp_api.demo import (
    DEMO_SOLVER,
    DEMO_WORKERS,
    MAX_DOSES,
    MAX_SAMPLES,
    OUTPUT_POINTS,
    WINDOW_POINTS,
    Band,
    UncertainFlow,
    UncertainRate,
)
from vp_core import Grade, GradeReason
from vp_evidence.drafts import load_bundle
from vp_patient.coefficients import DraftBundleSource
from vp_patient.equations import OutsideValidityError
from vp_patient.reference_body import ReferenceBody, reference_body
from vp_pk import LinearPKModel, Regimen
from vp_pk.clearance import (
    hepatic_availability,
    unbound_fraction_in_blood,
    well_stirred_hepatic_clearance,
)
from vp_pk.pbpk import (
    VENOUS,
    DrainsTo,
    DrugDisposition,
    OralAbsorption,
    Physiology,
    RenalHandling,
    TissuePhysiology,
    build_model,
    iv_bolus,
    iv_infusion,
    oral_dose,
)
from vp_pk.regimen import Bolus, DepotDose, Infusion
from vp_uncertainty import LogNormal, MonteCarloResult, run_monte_carlo
from vp_units import Dimension, quantity, quantity_array
from vp_units.pydantic_types import Dimensionless, Mass, MassConcentration, Time, VolumetricFlow

MIN_SAMPLES = 50  # literal-ok: request-size limit, not a clinical value
# The longest window the app will simulate. Not a clinical number: it is here so that a
# slipped keystroke (1000000000 h is 114,000 years) is refused instead of returning an empty
# chart presented as a result (docs/FAULT_LIST.md F-067).
MAX_HORIZON_H = 8760  # literal-ok: request-size limit (one year), not a clinical value
# How long the simulation itself takes. Measured on the reference container (4 worker
# processes, 1,000 samples, midazolam by mouth, 2026-12-31):
#
#     doses   window      time    seconds per simulated hour
#         1     24 h     6.89 s            0.287
#         4     42 h    14.93 s            0.355
#        12     90 h    37.14 s            0.413
#        24    162 h    69.10 s            0.427
#        48    306 h   130.92 s            0.428
#
# Once the fixed set-up is paid for the per-hour cost settles at 0.43 s an hour for those
# 1,000 samples. What is being solved is one system of equations per sampled patient over the
# whole window, so the cost goes with the product of the two:
#
#     time ~= SECONDS_PER_HOUR_SAMPLE x window x samples
#
# Bounding the window alone would have refused a 600-hour settling check that runs 60 patients
# and costs under a second, which is how this constant found its final shape.
SAMPLES_MEASURED_AT = 1000  # literal-ok: the sample count the rate above was measured at
SECONDS_PER_HOUR_SAMPLE = 0.43 / SAMPLES_MEASURED_AT  # literal-ok: measured rate, not clinical
# What one run is allowed to spend. deploy/cloudrun sets the request timeout to 300 seconds;
# a third of it leaves room for the queue, a CPU shared with another request, and building the
# JSON, so a run that fits here still answers rather than timing out.
SIMULATION_BUDGET_S = 100  # literal-ok: request-size limit, not a clinical value
# The most work one run may ask for, in hours of simulation times patients simulated. From the
# two above rather than from taste. MAX_HORIZON_H catches a slipped keystroke; this catches a
# request that is typed correctly, is inside every other bound, and still cannot be answered:
# 200 doses six-hourly at 1,000 patients is 1,218 hours, about nine minutes of work, and the
# hosted demo gives up after five (docs/FAULT_LIST.md F-222).
MAX_HOUR_SAMPLES = int(SIMULATION_BUDGET_S / SECONDS_PER_HOUR_SAMPLE)
HOURS_PER_DAY = 24  # literal-ok: unit conversion, for saying the limit in days too
CI_LEVEL = 0.95  # literal-ok: confidence level of the reported interval
P_LOW, P_MID, P_HIGH = 5, 50, 95  # literal-ok: percentile levels shown (SPEC §9)
EARLY_START_H = 1e-4  # literal-ok: numerical resolution after each dose (h), not clinical
EARLY_POINTS = 40  # literal-ok: number of log-spaced points from EARLY_START_H to one plot step


class Drug(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fu: Dimensionless
    blood_plasma_ratio: Dimensionless
    kp: dict[str, Dimensionless] = Field(description="Tissue:plasma partition, every tissue")
    hepatic_intrinsic_clearance: UncertainFlow
    renal_secretion: VolumetricFlow
    fraction_reabsorbed: Dimensionless


class Oral(BaseModel):
    model_config = ConfigDict(extra="forbid")

    absorption_rate: UncertainRate
    fa: Dimensionless
    fg: Dimensionless


class PbpkRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sex: Literal["female", "male"]
    age: Time
    gfr: VolumetricFlow
    drug: Drug
    route: Literal["iv_bolus", "iv_infusion", "oral"]
    oral: Oral | None = None
    infusion_duration: Time | None = None
    """Length of each constant-rate infusion (iv_infusion only)."""
    dose: Mass
    interval: Time | None = None
    """Time between doses. Not needed, and not used, for a single dose (F-148)."""
    number_of_doses: Annotated[int, Field(ge=1, le=MAX_DOSES)]
    horizon: Time
    target_lower: MassConcentration | None = None
    target_upper: MassConcentration | None = None
    samples: Annotated[int, Field(ge=MIN_SAMPLES, le=MAX_SAMPLES)]
    seed: int


class TissueRow(BaseModel):
    name: str
    # units-ok: JSON wire boundary, unit in the field name (L)
    volume_l: float
    # units-ok: JSON wire boundary, unit in the field name (L/h); None for the lung
    blood_flow_l_per_h: float | None
    drains_to: str
    # units-ok: JSON wire boundary, dimensionless Kp as entered
    kp: float
    # units-ok: JSON wire boundary, mg/L of tissue, median curve
    median_cmax_mg_per_l: float
    # units-ok: JSON wire boundary, hours
    median_tmax_h: float
    curve: Band
    """Tissue concentration percentiles over time (same times as the plasma band)."""


class Derived(BaseModel):
    """Whole-body numbers at the median intrinsic clearance, each with its formula."""

    name: str
    # units-ok: JSON wire boundary, unit in ``unit``
    value: float
    unit: str
    formula: str


class BodySummary(BaseModel):
    sex: str
    # units-ok: JSON wire boundary, years
    age_years: float
    # units-ok: JSON wire boundary, kg
    body_weight_kg: float
    # units-ok: JSON wire boundary, cm
    height_cm: float
    # units-ok: JSON wire boundary, L
    arterial_volume_l: float
    # units-ok: JSON wire boundary, L
    venous_volume_l: float
    interpolated_between: tuple[int, int]
    record_count: int
    all_verified: bool
    sources: list[str]


class PbpkResponse(BaseModel):
    times_unit: Literal["h"]
    # units-ok: JSON wire boundary, unit given in times_unit
    times: list[float]
    plasma: Band
    body: BodySummary
    tissues: list[TissueRow]
    derived: list[Derived]
    probability_in_window: str | None
    # units-ok: dimensionless fractions 0 to 1 on the JSON wire
    probability_ci: tuple[float, float] | None
    window_definition: str | None
    grade: Grade
    grade_reasons: list[GradeReason]
    samples: int
    seed: int
    solver: str
    # units-ok: dimensionless, relative to the peak amount in the body
    worst_numerical_error: float


def _body_json(body: ReferenceBody) -> str:
    """Plain-number copy of the body: it must cross into worker processes (no pint objects)."""
    return json.dumps(
        {
            "arterial_l": float(body.arterial_volume.to("L").magnitude),
            "venous_l": float(body.venous_volume.to("L").magnitude),
            "tissues": [
                {
                    "name": t.name,
                    "volume_l": float(t.volume.to("L").magnitude),
                    "flow_l_h": None
                    if t.blood_flow is None
                    else float(t.blood_flow.to("L/h").magnitude),
                    "drains_to": t.drains_to,
                }
                for t in body.tissues
            ],
        }
    )


def _physiology(body_json: str, gfr: pint.Quantity) -> Physiology:
    b = json.loads(body_json)
    return Physiology(
        arterial_volume=quantity(b["arterial_l"], "L"),
        venous_volume=quantity(b["venous_l"], "L"),
        tissues=tuple(
            TissuePhysiology(
                name=t["name"],
                volume=quantity(t["volume_l"], "L"),
                blood_flow=None if t["flow_l_h"] is None else quantity(t["flow_l_h"], "L/h"),
                drains_to=DrainsTo(t["drains_to"]),
            )
            for t in b["tissues"]
        ),
        gfr=gfr,
    )


def _drug(req: PbpkRequest, cl_int: pint.Quantity) -> DrugDisposition:
    d = req.drug
    return DrugDisposition(
        fu=d.fu,
        blood_plasma_ratio=d.blood_plasma_ratio,
        kp=dict(d.kp),
        hepatic_intrinsic_clearance=cl_int,
        renal=RenalHandling(
            secretion_clearance=d.renal_secretion, fraction_reabsorbed=d.fraction_reabsorbed
        ),
    )


def _oral(req: PbpkRequest, p: Mapping[str, pint.Quantity]) -> OralAbsorption:
    """Absorption for one run, taking the sampled rate when there is one.

    A Monte Carlo run samples ``ka`` and passes it in. A Bayesian TDM fit does not: it varies
    clearance alone, so the parameter map holds no ``ka`` and absorption is held at the
    population median. That is a real limitation and the TDM result says so when a level was
    drawn before absorption was complete, rather than letting an absorption difference be
    fitted as if it were a clearance difference (docs/MODEL_ASSUMPTIONS.md A-0052).
    """
    if req.oral is None:
        raise ValueError("oral route needs the oral absorption values")
    ka = p.get("ka", req.oral.absorption_rate.median)
    return OralAbsorption(ka=ka, fa=req.oral.fa, fg=req.oral.fg)


@dataclass(frozen=True)
class _PbpkBuilder:
    """Picklable builder: the request and body travel as JSON text into worker processes."""

    request_json: str
    body_json: str

    def __call__(self, p: Mapping[str, pint.Quantity]) -> tuple[LinearPKModel, Regimen]:
        req = PbpkRequest.model_validate_json(self.request_json)
        phys = _physiology(self.body_json, req.gfr)
        drug = _drug(req, p["cl_int"])
        oral = _oral(req, p) if req.route == "oral" else None
        doses: list[Bolus | Infusion | DepotDose] = []
        for i in range(req.number_of_doses):
            t = quantity(interval_h(req) * i, "h")
            if oral is not None:
                doses.append(oral_dose(t, req.dose, oral))
            elif req.infusion_duration is not None:
                doses.append(iv_infusion(t, req.infusion_duration, req.dose))
            else:
                doses.append(iv_bolus(t, req.dose))
        return build_model(phys, drug, oral), Regimen(doses=tuple(doses))


def pbpk_builder(req: PbpkRequest, body: ReferenceBody) -> _PbpkBuilder:
    """The picklable model builder for ``req`` on ``body`` (also used by Bayesian TDM)."""
    return _PbpkBuilder(req.model_dump_json(), _body_json(body))


def _derived(req: PbpkRequest, phys: Physiology) -> list[Derived]:
    d = req.drug
    cl_int = d.hepatic_intrinsic_clearance.median
    fu_b = unbound_fraction_in_blood(d.fu, d.blood_plasma_ratio)
    q_h = phys.hepatic_blood_flow()
    cl_h = well_stirred_hepatic_clearance(q_h, fu_b, cl_int)
    f_h = hepatic_availability(q_h, fu_b, cl_int)
    bp = d.blood_plasma_ratio.to("dimensionless").magnitude
    v_blood = (phys.arterial_volume + phys.venous_volume).to("L").magnitude
    vss = bp * v_blood + sum(
        t.volume.to("L").magnitude * d.kp[t.name].to("dimensionless").magnitude
        for t in phys.tissues
    )
    q_k = phys.tissue("kidney").flow().to("L/h").magnitude
    x = (
        (d.fu * req.gfr + d.renal_secretion).to("L/h").magnitude
        * (1 - d.fraction_reabsorbed.to("dimensionless").magnitude)
        / bp
    )
    out = [
        Derived(
            name="Cardiac output",
            value=float(phys.cardiac_output().to("L/h").magnitude),
            unit="L/h",
            formula="Q_CO = sum of organ blood flows (reference body)",
        ),
        Derived(
            name="Hepatic blood flow",
            value=float(q_h.to("L/h").magnitude),
            unit="L/h",
            formula="Q_H = Q_hepatic artery + Q_splanchnic (portal)",
        ),
        Derived(
            name="Hepatic blood clearance (well-stirred)",
            value=float(cl_h.to("L/h").magnitude),
            unit="L/h",
            formula="CL_H = Q_H * fu_b * CL_int / (Q_H + fu_b * CL_int), fu_b = fu / (B:P)",
        ),
        Derived(
            name="Hepatic availability",
            value=float(f_h.to("dimensionless").magnitude),
            unit="fraction",
            formula="F_H = 1 - CL_H / Q_H",
        ),
        Derived(
            name="Renal blood clearance",
            value=float(q_k * x / (q_k + x)) if q_k + x > 0 else 0.0,
            unit="L/h",
            formula="CL_R = Q_K * x / (Q_K + x), x = (fu * GFR + CL_sec) * (1 - F_reab) / (B:P)",
        ),
        Derived(
            name="Volume of distribution at steady state (plasma)",
            value=float(vss),
            unit="L",
            formula="Vss = (B:P) * V_blood + sum(V_T * Kp_T)",
        ),
    ]
    if req.oral is not None:
        fa = req.oral.fa.to("dimensionless").magnitude
        fg = req.oral.fg.to("dimensionless").magnitude
        out.append(
            Derived(
                name="Oral bioavailability",
                value=float(fa * fg * f_h.to("dimensionless").magnitude),
                unit="fraction",
                formula="F = F_a * F_g * F_H",
            )
        )
    return out


def interval_h(req: PbpkRequest) -> float:  # units-ok: hours, named in the function
    """Hours between doses.

    A single dose has nothing between it and the next one, so no interval is asked for and
    none is invented: the one dose is at hour 0 and the spacing is never used
    (docs/FAULT_LIST.md F-148). More than one dose without an interval is refused rather
    than spaced by a guess.
    """
    if req.interval is not None:
        return float(req.interval.to("h").magnitude)
    if req.number_of_doses > 1:
        raise HTTPException(
            422,
            "interval: more than one dose needs the time between doses; none was given",
        )
    return 0.0


def max_simulated_hours(samples: int) -> int:
    """The longest window a run of ``samples`` patients can cover inside the time budget.

    One figure or the other has to give: the work is the window times the patients, so the
    answer for the doctor screen's 1,000 patients is not the answer for a 60-patient check.
    """
    return int(MAX_HOUR_SAMPLES / samples)


def _grid(req: PbpkRequest) -> tuple[np.ndarray, float, float]:
    end = float(req.horizon.to("h").magnitude)
    tau = interval_h(req)
    last = tau * (req.number_of_doses - 1)
    if last + tau > end:
        raise HTTPException(422, "horizon must reach the end of the last dosing interval")
    if end > MAX_HORIZON_H:
        raise HTTPException(
            422,
            f"the longest window this app simulates is {MAX_HORIZON_H} hours (one year); "
            f"you asked for {end:,.0f}",
        )
    work = end * req.samples
    if work > MAX_HOUR_SAMPLES:
        most = max_simulated_hours(req.samples)
        days = most / HOURS_PER_DAY
        raise HTTPException(
            422,
            f"this course covers {end:,.0f} hours, and the longest the app can simulate in the "
            f"time it is given is {most:,} hours ({days:.0f} days) for the "
            f"{req.samples:,} patients it is asked to simulate. Every hour of the course is "
            f"solved once per patient, so a longer course would still be running when the "
            f"server gives up. Ask for fewer doses, or a shorter interval between them.",
        )
    doses = tau * np.arange(req.number_of_doses)
    step = end / (OUTPUT_POINTS - 1)
    # Dense, log-spaced points just after each dose: an IV bolus first mixes into the venous
    # pool, and that fast first phase is far shorter than the plot step. Without these points
    # the trapezoid AUC overstates it (found 2026-12-11: 50 vs Dose/CL = 31.5 ug*h/L).
    early = (doses[:, None] + np.geomspace(EARLY_START_H, step, EARLY_POINTS)[None, :]).ravel()
    # A point just before each repeat dose, so the jump at the dose is not drawn or integrated
    # as a slope from the previous plot point (found 2026-12-11: 3 doses gave AUC 238 against
    # an upper bound of Dose/CL = 192 ug*h/L).
    pre = doses[1:] - EARLY_START_H
    # An infusion's end is a kink in the curve: put the end times on the grid, with the same
    # dense points after them, so neither the plot nor the AUC cuts the corner.
    dur = 0.0 if req.infusion_duration is None else float(req.infusion_duration.to("h").magnitude)
    if last + dur > end:
        raise HTTPException(422, "the last infusion must end within the simulated period")
    ends = doses + dur if dur > 0 else np.array([])
    late = (ends[:, None] + np.geomspace(EARLY_START_H, step, EARLY_POINTS)[None, :]).ravel()
    grid = np.unique(
        np.concatenate(
            [
                np.linspace(0.0, end, OUTPUT_POINTS),
                doses,
                early[early <= end],
                pre,
                ends,
                late[late <= end],
                np.linspace(last, last + tau, WINDOW_POINTS),
            ]
        )
    )
    return grid, last, tau


def _check(req: PbpkRequest, names: set[str]) -> None:
    if set(req.drug.kp) != names:
        missing, extra = sorted(names - set(req.drug.kp)), sorted(set(req.drug.kp) - names)
        raise HTTPException(422, f"Kp needed for every tissue; missing {missing}, unknown {extra}")
    if (req.route == "oral") != (req.oral is not None):
        raise HTTPException(422, "oral values go with the oral route only")
    if (req.route == "iv_infusion") != (req.infusion_duration is not None):
        raise HTTPException(422, "an infusion duration goes with the infusion route only")
    if req.infusion_duration is not None:
        dur = float(req.infusion_duration.to("h").magnitude)
        if dur <= 0:
            raise HTTPException(422, "the infusion duration must be greater than zero")
        if req.number_of_doses > 1 and dur > interval_h(req):
            raise HTTPException(422, "each infusion must end before the next one starts")
    if (req.target_lower is None) != (req.target_upper is None):
        raise HTTPException(422, "give both target limits or neither")
    lo, hi = req.target_lower, req.target_upper
    if lo is not None and hi is not None and lo.to("mg/L").magnitude >= hi.to("mg/L").magnitude:
        raise HTTPException(422, "target_lower must be below target_upper")
    # A CV of zero is not a narrow spread, it is no spread, and the engine asks for a fixed
    # value instead of a distribution. Said here, in the app's own words: letting LogNormal's
    # own validator raise reached the screen as a bare HTTP 500 before F-226, and catching it
    # below would put pydantic's wording in front of a clinician instead (F-078, F-175).
    for what, spread in (
        ("the liver clearance", req.drug.hepatic_intrinsic_clearance.cv),
        ("absorption from the gut", req.oral.absorption_rate.cv if req.oral else None),
    ):
        if spread is not None and float(spread.to("dimensionless").magnitude) <= 0:
            raise HTTPException(
                422,
                f"the between-patient variability of {what} is zero, so there is no spread to "
                "simulate. This app answers with a range across simulated patients, so it needs "
                "a variability above zero. Enter the measured variability for this drug, or, if "
                "you want the one typical-patient curve, read the median of a run with the "
                "measured variability instead.",
            )


NOT_SCALED_REASON = GradeReason(
    code="REFERENCE_INDIVIDUAL_NOT_SCALED",
    message="reference adult for this sex and age, not scaled to any person's weight, height "
    "or body composition",
)


def body_reason(body: ReferenceBody) -> GradeReason:
    return GradeReason(
        code="REFERENCE_BODY_UNVERIFIED",
        message=f"body built from {len(body.records)} draft records nobody has checked yet",
    )


@dataclass(frozen=True)
class PbpkRun:
    """One Monte Carlo PBPK run: every sample kept, every value with its unit."""

    grid: pint.Quantity
    """Output times (time), 1-D."""
    last: pint.Quantity
    """Time of the last dose."""
    tau: pint.Quantity
    """Dosing interval (the single-dose window when only one dose is given)."""
    plasma: pint.Quantity
    """Plasma concentration, one row per simulated patient (venous blood / B:P)."""
    mc: MonteCarloResult
    phys: Physiology


def _distribution(what: str, spread: UncertainFlow | UncertainRate) -> LogNormal:
    """One named log-normal, so a refusal says which of the request's distributions it is about.

    LogNormal is a general class and pydantic names only its own field, so a median of zero
    came back as "median must be a value above zero" whichever box it came from
    (docs/FAULT_LIST.md F-248).
    """
    try:
        return LogNormal(median=spread.median, cv=spread.cv)
    except ValueError as e:
        raise ValueError(f"{what}: {messages.plain(str(e))}") from e


def run_pbpk(req: PbpkRequest, body: ReferenceBody) -> PbpkRun:
    """Simulate the request on the reference body. Raises HTTPException on bad input."""
    _check(req, {t.name for t in body.tissues})
    body_json = _body_json(body)
    phys = _physiology(body_json, req.gfr)
    grid, last, tau = _grid(req)
    times = quantity_array(grid, "h", Dimension.TIME)
    # Building the distributions is inside the try, not before it. LogNormal refuses a CV of
    # zero ("use a fixed value, not a distribution"), and a reader may legitimately ask for no
    # between-patient spread: before F-226 that raised out of an unguarded constructor and
    # reached the screen as a bare HTTP 500 telling them to try again later, which no amount of
    # trying again would fix.
    try:
        hic = req.drug.hepatic_intrinsic_clearance
        dists = {"cl_int": _distribution("liver intrinsic clearance", hic)}
        if req.oral is not None:
            dists["ka"] = _distribution("absorption rate", req.oral.absorption_rate)
        mc = run_monte_carlo(
            _PbpkBuilder(req.model_dump_json(), body_json),
            dists,
            times,
            DEMO_SOLVER,
            n=req.samples,
            seed=req.seed,
            workers=DEMO_WORKERS,
        )
    except ValueError as e:
        raise HTTPException(422, messages.plain(f"this cannot be simulated as entered: {e}")) from e
    except ArithmeticError as e:
        raise HTTPException(422, messages.plain(f"the simulation failed: {e}")) from e
    bp = float(req.drug.blood_plasma_ratio.to("dimensionless").magnitude)
    plasma = quantity_array(
        mc.concentrations[VENOUS].to("mg/L").magnitude / bp,
        "mg/L",
        Dimension.MASS_CONCENTRATION,
        ndim=2,
    )
    return PbpkRun(
        grid=times,
        last=quantity(last, "h", Dimension.TIME),
        tau=quantity(tau, "h", Dimension.TIME),
        plasma=plasma,
        mc=mc,
        phys=phys,
    )


def pbpk_response(  # noqa: PLR0913
    req: PbpkRequest,
    body: ReferenceBody,
    run: PbpkRun,
    *,
    sources: list[str],
    grade: Grade,
    grade_reasons: list[GradeReason],
) -> PbpkResponse:
    """The whole-body response for a finished run."""
    grid = run.grid.to("h").magnitude
    last = float(run.last.to("h").magnitude)
    tau = float(run.tau.to("h").magnitude)
    plasma = run.plasma.to("mg/L").magnitude
    mc, phys = run.mc, run.phys
    pct = {p: np.percentile(plasma, p, axis=0) for p in (P_LOW, P_MID, P_HIGH)}
    rows = []
    for t in body.tissues:
        ct = mc.concentrations[t.name].to("mg/L").magnitude
        tp = {p: np.percentile(ct, p, axis=0) for p in (P_LOW, P_MID, P_HIGH)}
        med = tp[P_MID]
        i = int(np.argmax(med))
        rows.append(
            TissueRow(
                name=t.name,
                volume_l=float(t.volume.to("L").magnitude),
                blood_flow_l_per_h=None
                if t.blood_flow is None
                else float(t.blood_flow.to("L/h").magnitude),
                drains_to=t.drains_to,
                kp=float(req.drug.kp[t.name].to("dimensionless").magnitude),
                median_cmax_mg_per_l=float(med[i]),
                median_tmax_h=float(grid[i]),
                curve=Band(
                    unit="mg/L",
                    p05=tp[P_LOW].tolist(),
                    p50=med.tolist(),
                    p95=tp[P_HIGH].tolist(),
                ),
            )
        )
    prob_text, prob_ci, window_def = None, None, None
    if req.target_lower is not None and req.target_upper is not None:
        win = (grid >= last) & (grid <= last + tau)
        seg = plasma[:, win]
        lo = req.target_lower.to("mg/L").magnitude
        hi = req.target_upper.to("mg/L").magnitude
        inside = (seg.max(axis=1) <= hi) & (seg.min(axis=1) >= lo)
        prob = mc.probability(inside.tolist(), quantity(CI_LEVEL, "dimensionless"))
        prob_text = prob.as_percent()
        prob_ci = (float(prob.lower.magnitude), float(prob.upper.magnitude))
        window_def = (
            "share of simulated patients whose plasma concentration stays between the "
            "targets for the whole of the last dosing interval"
        )
    return PbpkResponse(
        times_unit="h",
        times=grid.tolist(),
        plasma=Band(
            unit="mg/L",
            p05=pct[P_LOW].tolist(),
            p50=pct[P_MID].tolist(),
            p95=pct[P_HIGH].tolist(),
        ),
        body=BodySummary(
            sex=body.sex,
            age_years=float(body.age.to("year").magnitude),
            body_weight_kg=float(body.body_weight.to("kg").magnitude),
            height_cm=float(body.height.to("cm").magnitude),
            arterial_volume_l=float(body.arterial_volume.to("L").magnitude),
            venous_volume_l=float(body.venous_volume.to("L").magnitude),
            interpolated_between=body.interpolated_between,
            record_count=len(body.records),
            all_verified=body.all_verified,
            sources=sources,
        ),
        tissues=rows,
        derived=_derived(req, phys),
        probability_in_window=prob_text,
        probability_ci=prob_ci,
        window_definition=window_def,
        grade=grade,
        grade_reasons=list(grade_reasons),
        samples=mc.n,
        seed=mc.seed,
        solver=f"{DEMO_SOLVER.method.value} rtol={DEMO_SOLVER.rtol} atol={DEMO_SOLVER.atol}",
        worst_numerical_error=float(mc.worst_numerical_error.magnitude),
    )


def router(bundle_path: Path) -> APIRouter:
    bundle = load_bundle(bundle_path)
    src = DraftBundleSource(bundle)
    keys = [r.key for r in bundle.records]
    sources = [f"{s.key}: {s.identifier}" for s in bundle.sources]
    r = APIRouter(prefix="/api/v1/demo", tags=["demo"])

    @r.post("/pbpk")
    def pbpk_demo(req: PbpkRequest) -> PbpkResponse:
        try:
            body = reference_body(src, keys, req.sex, req.age)
        except OutsideValidityError as e:
            raise HTTPException(422, str(e)) from e
        run = run_pbpk(req, body)
        reasons = [
            GradeReason(
                code="DEMO_USER_PARAMETERS",
                message="drug values and GFR typed by the user, not from the evidence base",
            ),
            body_reason(body),
            NOT_SCALED_REASON,
            GradeReason(code="MODEL_NOT_VALIDATED", message="no validated drug model is involved"),
        ]
        return pbpk_response(req, body, run, sources=sources, grade=Grade.D, grade_reasons=reasons)

    return r
