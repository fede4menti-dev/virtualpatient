"""Published population-PK models, run for one patient: vancomycin (SPEC §7, REQ-101).

Different from the PBPK demo next door in one way that matters: nothing here is typed in by
the user except the patient and the regimen. Every parameter comes from one published model,
with the covariate scaling that paper printed, and a patient outside the covariate ranges of
the study population is refused rather than extrapolated (A-0045).

Safety rules, as for the other demo endpoints:
* Off unless VP_DEMO_MODE=1, and no patient data is stored.
* Plasma only. The model has no tissue compartments, so no tissue level is reported.
* Decision support: the published exposure target is shown beside the result; no dose is
  recommended, and the target is labelled with whose target it is.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import pint
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from vp_api import ranges
from vp_api.app import DISCLAIMER
from vp_api.demo import (
    DEMO_SOLVER,
    DEMO_WORKERS,
    MAX_DOSES,
    MAX_SAMPLES,
    OUTPUT_POINTS,
    Band,
)
from vp_core import DomainStatus, Grade, GradeReason
from vp_drug.poppk_specs import BLOCKED, POPPK_SPECS
from vp_drug.population import (
    COVARIATE_LABEL,
    OutsidePopulationError,
    PatientCovariates,
    PatientFact,
    PopulationPkModel,
    load_population_model,
)
from vp_drug.small_molecule import DrugModelError, SourcedValue
from vp_evidence.drafts import DraftBundle, load_bundle
from vp_patient.coefficients import DraftBundleSource
from vp_patient.equations import Derived, OutsideValidityError, egfr_as_printed_wei_2022
from vp_pk import LinearPKModel, Regimen
from vp_pk.compartmental import CompartmentalParameters, build_model, half_lives
from vp_pk.exposure import auc_between, highest_between
from vp_pk.regimen import Infusion
from vp_reporting import display
from vp_uncertainty import LogNormal, MonteCarloResult, run_monte_carlo
from vp_units import Dimension, quantity, quantity_array
from vp_units.pydantic_types import Mass, MolarConcentration, Time

MIN_SAMPLES = 50  # literal-ok: request-size limit, not a clinical value
CI_LEVEL = 0.95  # literal-ok: confidence level of the reported interval
P_LOW, P_MID, P_HIGH = 5, 50, 95  # literal-ok: percentile levels shown (SPEC §9)
# The longest window this endpoint will simulate, so a slipped keystroke is refused rather
# than returned as an empty chart (F-067).
MAX_HORIZON_H = 8760  # literal-ok: request-size limit (one year), not a clinical value
HOURS_PER_DAY = 24  # literal-ok: the definition of a day, not a clinical value
ASSUMPTIONS = ("A-0045", "A-0046")
CENTRAL = "central"


class PopPkRequest(BaseModel):
    """One patient and one regimen. The model is named, never guessed from the drug name."""

    model_config = ConfigDict(extra="forbid")

    drug_id: str = Field(min_length=1, max_length=64)
    sex: Literal["female", "male"]
    age: Time
    weight: Mass
    creatinine: MolarConcentration
    mannitol_co_administered: bool | None = None
    """Whether mannitol is given with this drug. Asked, never assumed: the model multiplies
    clearance by a published factor when it is, and the answer is not a default (SPEC rule 6)."""
    dose: Mass
    number_of_doses: Annotated[int, Field(ge=1, le=MAX_DOSES)]
    interval: Time | None = None
    """Time between doses. Needed for more than one dose, meaningless for a single dose."""
    infusion_duration: Time
    samples: Annotated[int, Field(ge=MIN_SAMPLES, le=MAX_SAMPLES)]
    seed: int


class Value(BaseModel):
    """One sourced number on the wire, with where it came from."""

    model_config = ConfigDict(extra="forbid")

    key: str
    value: float  # units-ok: JSON wire boundary, unit given in Value.unit
    unit: str
    source: str
    source_locator: str
    note: str | None = None
    verified: bool


class Target(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_id: str
    label: str
    metric: str
    unit: str
    low: float | None  # units-ok: JSON wire boundary, unit given in Target.unit
    high: float | None  # units-ok: JSON wire boundary, unit given in Target.unit
    population: str
    # units-ok: a share of the simulated patients, which is a pure fraction of 1
    inside_probability: float | None = None
    # units-ok: a share of the simulated patients, which is a pure fraction of 1
    inside_probability_low: float | None = None
    # units-ok: a share of the simulated patients, which is a pure fraction of 1
    inside_probability_high: float | None = None
    """Share of simulated patients whose exposure lands inside the published window, with its
    Wilson interval. A share of simulated patients, not a chance that a dose is right."""


class Metric(BaseModel):
    """One exposure number across the simulated patients, never a bare single value."""

    model_config = ConfigDict(extra="forbid")

    metric_id: str
    label: str
    unit: str
    p05: float  # units-ok: JSON wire boundary, unit given in Metric.unit
    p50: float  # units-ok: JSON wire boundary, unit given in Metric.unit
    p95: float  # units-ok: JSON wire boundary, unit given in Metric.unit
    explanation: str


class Derivation(BaseModel):
    """A value this app worked out from the patient's own measurements, and how."""

    model_config = ConfigDict(extra="forbid")

    quantity_name: str
    value: float  # units-ok: JSON wire boundary, unit given in Derivation.unit
    unit: str
    equation_id: str
    formula: str
    citation: str
    records: tuple[Value, ...]
    note: str


class PopPkResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    drug_id: str
    drug_name: str
    model_note: str
    population_note: str
    sources: tuple[str, ...]
    derived: tuple[Derivation, ...]
    parameters: tuple[Metric, ...]
    metrics: tuple[Metric, ...]
    targets: tuple[Target, ...]
    times_h: list[float]  # units-ok: hours, named in the field
    band: Band
    samples: int
    seed: int
    grade: Grade
    grade_reasons: tuple[GradeReason, ...]
    domain_status: DomainStatus
    domain_reasons: tuple[str, ...]
    values: tuple[Value, ...]
    assumptions: tuple[str, ...]
    disclaimer: str


def _wire(v: SourcedValue) -> Value:
    return Value(
        key=v.key,
        value=float(v.value.magnitude),
        unit=f"{v.value.units:~P}",
        source=v.source,
        source_locator=v.source_locator,
        note=v.note,
        verified=v.verified,
    )


FIELD_LABEL = {
    "serum_creatinine": "Serum creatinine",
    "weight": "Body weight",
    "age": "Age",
    "dose": "The dose",
}


def _plausible(req: PopPkRequest) -> None:
    """Refuse a measurement no instrument could produce, in the screen's own words (F-041)."""
    for field, value in (
        ("serum_creatinine", req.creatinine),
        ("weight", req.weight),
        ("age", req.age),
        ("dose", req.dose),
    ):
        low, high, accepted_unit = ranges.ACCEPTED[field]
        got = value.to(accepted_unit).magnitude
        if not low <= got <= high:
            raise HTTPException(
                422,
                f"{FIELD_LABEL[field]} {display.quantity(got, accepted_unit)} is outside "
                f"what a measurement could be ({display.span(low, high, accepted_unit)}), so it "
                "looks like a typing mistake.",
            )
    duration_h = req.infusion_duration.to("h").magnitude
    if duration_h <= 0:
        raise HTTPException(422, "The infusion time must be longer than zero.")
    if duration_h > MAX_HORIZON_H:
        raise HTTPException(
            422,
            f"An infusion of {display.quantity(duration_h, 'h')} is longer than this app will "
            f"simulate ({display.quantity(MAX_HORIZON_H, 'h')}).",
        )
    if req.number_of_doses > 1:
        if req.interval is None:
            raise HTTPException(
                422, "More than one dose needs the time between doses, which was not given."
            )
        interval_h = req.interval.to("h").magnitude
        if interval_h <= 0:
            raise HTTPException(422, "The time between doses must be longer than zero.")
        if interval_h < duration_h:
            raise HTTPException(
                422,
                f"Each infusion takes {display.quantity(duration_h, 'h')}, which is longer than "
                f"the {display.quantity(interval_h, 'h')} between doses, so one dose would not "
                "have finished before the next began. This model cannot run overlapping "
                "infusions.",
            )
        horizon = interval_h * req.number_of_doses
        if horizon > MAX_HORIZON_H:
            raise HTTPException(
                422,
                f"{req.number_of_doses} doses {display.quantity(interval_h, 'h')} apart cover "
                f"{display.quantity(horizon, 'h')}, which is longer than this app will simulate "
                f"({display.quantity(MAX_HORIZON_H, 'h')}).",
            )


def _covariates(
    req: PopPkRequest, egfr: pint.Quantity, facts: Mapping[PatientFact, bool]
) -> PatientCovariates:
    return PatientCovariates(
        weight=req.weight,
        # This model does not use creatinine clearance: its renal covariate is the eGFR above.
        # The field is given the same measured creatinine so nothing is invented for it.
        creatinine_clearance=egfr,
        age=req.age,
        estimated_gfr=egfr,
        facts=facts,
    )


def _facts(req: PopPkRequest, model: PopulationPkModel) -> Mapping[PatientFact, bool]:
    """Only the facts this model actually asks for, and only when the clinician answered."""
    needed = {fact for _, fact in _needed_facts(model)}
    out: dict[PatientFact, bool] = {}
    if PatientFact.MANNITOL_CO_ADMINISTERED in needed:
        if req.mannitol_co_administered is None:
            raise HTTPException(
                422,
                "This model needs to know whether mannitol is given with this drug: it "
                "multiplies clearance by a published factor when it is. Answer yes or no; the "
                "app will not assume one.",
            )
        out[PatientFact.MANNITOL_CO_ADMINISTERED] = req.mannitol_co_administered
    return out


def _needed_facts(model: PopulationPkModel) -> tuple[tuple[str, PatientFact], ...]:
    out: list[tuple[str, PatientFact]] = []
    for name, param in (
        ("clearance", model.clearance),
        ("central_volume", model.central_volume),
    ):
        out.extend((name, fact) for fact, _ in param.categorical)
    return tuple(out)


def _regimen(req: PopPkRequest) -> Regimen:
    interval_h = 0.0 if req.interval is None else req.interval.to("h").magnitude
    doses = tuple(
        Infusion(
            start=quantity(i * interval_h, "h"),
            duration=req.infusion_duration,
            amount=req.dose,
            compartment=CENTRAL,
        )
        for i in range(req.number_of_doses)
    )
    return Regimen(doses=doses)


def _times(req: PopPkRequest, clearance: pint.Quantity, volume: pint.Quantity) -> pint.Quantity:
    """Plot grid: the whole regimen, plus washout, and never shorter than the exposure window.

    The window the exposure is measured over is decided from the regimen, so the curve has to
    reach the end of it: a grid that stopped at 23 h would turn a day's exposure into a
    23-hour one without saying so.
    """
    interval_h = 0.0 if req.interval is None else req.interval.to("h").magnitude
    last_dose_h = interval_h * (req.number_of_doses - 1)
    p = CompartmentalParameters(clearance=clearance, central_volume=volume)
    washout_half_lives = 4  # literal-ok: plot length, not a clinical value
    tail_h = washout_half_lives * float(half_lives(p)[0].to("h").magnitude)
    step_h = interval_h if req.number_of_doses > 1 else req.infusion_duration.to("h").magnitude
    needed_h = last_dose_h + (interval_h if req.number_of_doses > 1 else HOURS_PER_DAY)
    end_h = min(max(last_dose_h + step_h + tail_h, needed_h), MAX_HORIZON_H)
    return quantity_array(np.linspace(0.0, end_h, OUTPUT_POINTS), "h", Dimension.TIME)


@dataclass(frozen=True)
class _PopPkBuilder:
    """Picklable builder: the request travels as JSON text into each worker process.

    A closure cannot be sent to a worker, and a pint quantity pickled into one lands in a
    foreign unit registry, so the volume travels as a plain number with its unit beside it.
    """

    request_json: str
    volume: float  # units-ok: magnitude only; volume_unit names it
    volume_unit: str

    def __call__(self, p: Mapping[str, pint.Quantity]) -> tuple[LinearPKModel, Regimen]:
        req = PopPkRequest.model_validate_json(self.request_json)
        params = CompartmentalParameters(
            clearance=p["clearance"],
            central_volume=quantity(self.volume, self.volume_unit, Dimension.VOLUME),
        )
        return build_model(params), _regimen(req)


def _build(req: PopPkRequest, volume: pint.Quantity) -> _PopPkBuilder:
    return _PopPkBuilder(
        request_json=req.model_dump_json(),
        volume=float(volume.to("L").magnitude),
        volume_unit="L",
    )


@dataclass(frozen=True)
class _Window:
    """The stretch of time an exposure is measured over, and what to call it on screen."""

    start: pint.Quantity
    end: pint.Quantity
    metric_id: str
    label: str
    note: str


def _window(req: PopPkRequest, times: pint.Quantity) -> _Window:
    """The exposure window: a day of continued dosing, or one dosing interval when longer.

    A 24-hour exposure is only meaningful when a day holds whole dosing intervals. The window
    therefore ENDS at the moment the next dose would have been given, so the doses inside it
    are the ones a patient on this regimen actually receives, and never runs past the end of
    the simulated curve. Nothing is scaled up from a shorter stretch: SPEC §14 forbids a
    number being presented as something it was not computed over.
    """
    interval_h = 0.0 if req.interval is None else req.interval.to("h").magnitude
    last_dose_h = interval_h * (req.number_of_doses - 1)
    horizon_h = float(times[-1].to("h").magnitude)
    if req.number_of_doses > 1 and interval_h > HOURS_PER_DAY:
        start_h = last_dose_h
        end_h = min(last_dose_h + interval_h, horizon_h)
        hours = display.number(end_h - start_h)
        return _Window(
            start=quantity(start_h, "h"),
            end=quantity(end_h, "h"),
            metric_id="auc_interval",
            label=f"AUC over one dosing interval ({hours} h)",
            note=(
                f"The doses are {hours} h apart, which is longer than a day, so the exposure is "
                "measured over one whole dosing interval instead of over 24 hours. It is not "
                "scaled to a day: that would report a number the model never computed."
            ),
        )
    tail_h = interval_h if req.number_of_doses > 1 else HOURS_PER_DAY
    end_h = min(last_dose_h + tail_h, horizon_h)
    start_h = max(0.0, end_h - HOURS_PER_DAY)
    covered = end_h - start_h
    if covered < HOURS_PER_DAY:
        hours = display.number(covered)
        return _Window(
            start=quantity(start_h, "h"),
            end=quantity(end_h, "h"),
            metric_id="auc_partial",
            label=f"AUC over the first {hours} h",
            note=(
                f"This regimen lasts {hours} h, which is less than a day, so the exposure is the "
                "whole of it. It is not scaled up to 24 hours, and it cannot be compared with a "
                "24-hour target."
            ),
        )
    return _Window(
        start=quantity(start_h, "h"),
        end=quantity(end_h, "h"),
        metric_id="auc_24",
        label="AUC over 24 hours",
        note=(
            f"The 24 hours from {display.quantity(start_h, 'h')} to "
            f"{display.quantity(end_h, 'h')} after the first dose: the last full day of this "
            "regimen, ending when the next dose would have been due."
        ),
    )


def _metric_from(
    metric_id: str, label: str, unit_text: str, values: Sequence[float], explanation: str
) -> Metric:
    arr = np.asarray(values, dtype=np.float64)
    return Metric(
        metric_id=metric_id,
        label=label,
        unit=unit_text,
        p05=float(np.percentile(arr, P_LOW)),
        p50=float(np.percentile(arr, P_MID)),
        p95=float(np.percentile(arr, P_HIGH)),
        explanation=explanation,
    )


def _exposure(
    mc: MonteCarloResult, start: pint.Quantity, end: pint.Quantity
) -> tuple["np.ndarray", "np.ndarray"]:
    """AUC over the window and the highest level in it, one of each per simulated patient."""
    times = mc.times
    conc = mc.concentrations[CENTRAL]
    aucs: list[float] = []
    peaks: list[float] = []
    for row in range(mc.n):
        c = conc[row, :]
        aucs.append(float(auc_between(times, c, start=start, end=end).to("mg*h/L").magnitude))
        peak, _when = highest_between(times, c, start=start, end=end)
        peaks.append(float(peak.to("mg/L").magnitude))
    return np.asarray(aucs), np.asarray(peaks)


def _equation_records(bundle: DraftBundle, prefix: str) -> tuple[Value, ...]:
    """The coefficient records one equation reads, so the screen can show where each came from.

    ``Derived.records`` carries record ids and versions, not values, so the values are read
    here from the same bundle the equation reads them from.
    """
    by_source = {s.key: f"{s.title} ({s.year}), {s.kind}:{s.identifier}" for s in bundle.sources}
    return tuple(
        Value(
            key=r.key,
            value=float(r.quantity().magnitude),
            unit=f"{r.quantity().units:~P}",
            source=by_source[r.source],
            source_locator=r.source_locator,
            note=r.note,
            verified=False,
        )
        for r in bundle.records
        if r.key.startswith(prefix)
    )


def _derived_egfr(
    req: PopPkRequest, source: DraftBundleSource, records: tuple[Value, ...]
) -> tuple[Derivation, Derived]:
    try:
        got = egfr_as_printed_wei_2022(req.creatinine, req.age, req.sex, source)
    except OutsideValidityError as e:
        raise HTTPException(422, f"BLOCKED: {e}") from e
    note = (
        "Worked out as the paper that built this model prints it, not with the 2021 CKD-EPI "
        "equation, because the model's own coefficients were estimated against this one "
        "(A-0046). It is shown here because it drives the model, not as this patient's kidney "
        "function."
    )
    return (
        Derivation(
            # Not the record key: a clinician reads what the number is, not what it is
            # called in the knowledge base.
            quantity_name="Kidney function this model is driven by",
            value=float(got.value.to("mL/min").magnitude),
            unit="mL/min",
            equation_id=got.equation_id,
            formula=got.formula,
            citation=got.citation,
            records=records,
            note=note,
        ),
        got,
    )


def _grade(
    mc: MonteCarloResult, model: PopulationPkModel, egfr: Derived
) -> tuple[Grade, tuple[GradeReason, ...]]:
    """Grade D while every record is a draft, with the reasons spelled out (SPEC §11)."""
    reasons = [
        GradeReason(
            code="UNVERIFIED_PARAMETERS",
            message=(
                f"all {len(model.values)} model parameters come from draft records that one "
                "person extracted and nobody has checked against the paper yet"
            ),
        ),
        GradeReason(
            code="SINGLE_SOURCE_POPULATION",
            message=(
                "the whole model comes from one study in one hospital, so nothing here has been "
                "checked against a second population"
            ),
        ),
        GradeReason(
            code="VOLUME_FIXED_FROM_ANOTHER_STUDY",
            message=(
                "the central volume was not estimated from this study's data: it was fixed at "
                "60.2 L from an earlier model, so every peak rests on that other study"
            ),
        ),
    ]
    # The eGFR equation's own ceiling can repeat a code this model already reported (both
    # read draft records), and the same reason twice reads as two problems.
    seen = {r.code for r in reasons}
    for r in egfr.ceiling.reasons:
        if r.code not in seen:
            seen.add(r.code)
            reasons.append(
                GradeReason(
                    code=r.code,
                    message=f"{r.message} (in the equation that works the kidney function out)",
                )
            )
    worst = float(mc.worst_numerical_error.to("dimensionless").magnitude)
    noisy = 1e-3  # literal-ok: when solver error is worth naming beside a result
    if worst > noisy:
        reasons.append(
            GradeReason(
                code="NUMERICAL_ERROR",
                message=(
                    f"the solver's own error reached {display.number(worst * 100)} per cent of "
                    "the most drug in the body, which is large enough to read beside the result"
                ),
            )
        )
    return Grade.D, tuple(reasons)


def _blocked_note(drug_id: str) -> str:
    """Why this drug in particular is not here, when it is one of the families left out."""
    wanted = drug_id.strip().lower()
    for family, why in BLOCKED.items():
        if wanted and wanted in family.lower():
            return f" Not shipped: {family}. {why}"
    return ""


def _outside_population(e: OutsidePopulationError) -> str:
    """The refusal in the screen's own words and units, not a library's formatting."""
    unit_text = f"{e.low.units:~P}"
    got = float(e.got.to(e.low.units).magnitude)
    low = float(e.low.magnitude)
    high = float(e.high.to(e.low.units).magnitude)
    return (
        f"{e.drug_name}: this patient's {COVARIATE_LABEL[e.covariate]} is "
        f"{display.quantity(got, unit_text)}, outside the "
        f"{display.span(low, high, unit_text)} of the patients this model was built from, so "
        f"it would be guessing rather than predicting. Source: {e.source}."
    )


def router(bundle_path: Path, equations_path: Path) -> APIRouter:
    """Routes for the population models in ``bundle_path`` (demo mode only).

    ``equations_path`` is the patient-equation bundle, which holds the coefficients of the
    eGFR equation these models are driven by. It is passed in rather than looked up, so the
    server does not depend on which directory it was started from.
    """
    api = APIRouter(prefix="/api/v1/demo/poppk", tags=["poppk"])
    bundle = load_bundle(bundle_path)
    equation_bundle = load_bundle(equations_path)
    equations = DraftBundleSource(equation_bundle)
    egfr_records = _equation_records(equation_bundle, "egfr_as_printed_wei_2022.")
    models = {drug_id: load_population_model(bundle, spec) for drug_id, spec in POPPK_SPECS.items()}

    class CovariateRange(BaseModel):
        """One covariate range of the source population: what the model may be asked about."""

        model_config = ConfigDict(extra="forbid")

        covariate: str
        label: str
        unit: str
        low: float  # units-ok: JSON wire boundary, unit given in CovariateRange.unit
        high: float  # units-ok: JSON wire boundary, unit given in CovariateRange.unit
        source: str
        source_locator: str

    class DrugSummary(BaseModel):
        model_config = ConfigDict(extra="forbid")

        drug_id: str
        name: str
        routes: tuple[str, ...]
        blocked_routes: dict[str, str]
        population_note: str
        model_note: str
        needs_mannitol_answer: bool
        covariate_ranges: tuple[CovariateRange, ...]

    @api.get("/drugs")
    def drugs() -> dict[str, object]:
        """Which population models are shipped, and which drug families are not, with reasons."""
        out = []
        for drug_id, model in models.items():
            out.append(
                DrugSummary(
                    drug_id=drug_id,
                    name=model.name,
                    routes=model.spec.routes,
                    blocked_routes=dict(model.spec.blocked_routes),
                    population_note=model.spec.population_note,
                    model_note=model.spec.model_note,
                    needs_mannitol_answer=any(
                        fact is PatientFact.MANNITOL_CO_ADMINISTERED
                        for _, fact in _needed_facts(model)
                    ),
                    covariate_ranges=tuple(
                        CovariateRange(
                            covariate=covariate.value,
                            label=COVARIATE_LABEL[covariate],
                            unit=f"{low.value.units:~P}",
                            low=float(low.value.magnitude),
                            high=float(high.value.to(low.value.units).magnitude),
                            source=low.source,
                            source_locator=low.source_locator,
                        )
                        for covariate, low, high in model.validity
                    ),
                )
            )
        return {"drugs": [d.model_dump() for d in out], "not_shipped": dict(BLOCKED)}

    @api.post("")
    def run(req: PopPkRequest) -> PopPkResponse:
        model = models.get(req.drug_id)
        if model is None:
            raise HTTPException(
                422,
                f"There is no population model for {req.drug_id!r} in this app. It has "
                f"{', '.join(sorted(models))}.{_blocked_note(req.drug_id)}",
            )
        _plausible(req)
        derivation, egfr = _derived_egfr(req, equations, egfr_records)
        facts = _facts(req, model)
        covariates = _covariates(req, egfr.value, facts)
        try:
            typical = model.parameters(covariates)
        except OutsidePopulationError as e:
            raise HTTPException(422, _outside_population(e)) from e
        except DrugModelError as e:
            raise HTTPException(422, str(e)) from e
        cv = model.variability("clearance")
        if cv is None:
            raise HTTPException(
                500,
                f"The {model.name} model has no published between-patient variability for "
                "clearance, so a single answer would be presented as if it were certain.",
            )
        times = _times(req, typical.clearance, typical.central_volume)
        mc = run_monte_carlo(
            _build(req, typical.central_volume),
            {"clearance": LogNormal(median=typical.clearance, cv=cv)},
            times,
            DEMO_SOLVER,
            n=req.samples,
            seed=req.seed,
            workers=DEMO_WORKERS,
        )
        window = _window(req, times)
        aucs, peaks = _exposure(mc, window.start, window.end)
        bands = mc.percentiles(CENTRAL, (P_LOW, P_MID, P_HIGH))
        targets: list[Target] = []
        for t in model.targets:
            low = None if t.low is None else float(t.low.value.to(t.unit).magnitude)
            high = None if t.high is None else float(t.high.value.to(t.unit).magnitude)
            inside = None
            # A target stated over 24 hours is only compared with an exposure measured over
            # 24 hours. Over any other window the target is still shown, with no share
            # beside it, rather than compared with something it does not describe.
            comparable = t.metric == window.metric_id
            if low is not None and high is not None and comparable:
                p = mc.probability(
                    [bool(low <= a <= high) for a in aucs],
                    quantity(CI_LEVEL, "dimensionless", Dimension.DIMENSIONLESS),
                )
                inside = p
            targets.append(
                Target(
                    target_id=t.target_id,
                    label=t.label,
                    metric=t.metric,
                    unit=t.unit,
                    low=low,
                    high=high,
                    population=t.population,
                    inside_probability=(
                        None
                        if inside is None
                        else float(inside.estimate.to("dimensionless").magnitude)
                    ),
                    inside_probability_low=(
                        None
                        if inside is None
                        else float(inside.lower.to("dimensionless").magnitude)
                    ),
                    inside_probability_high=(
                        None
                        if inside is None
                        else float(inside.upper.to("dimensionless").magnitude)
                    ),
                )
            )
        grade, grade_reasons = _grade(mc, model, egfr)
        return PopPkResponse(
            drug_id=req.drug_id,
            drug_name=model.name,
            model_note=model.spec.model_note,
            population_note=model.spec.population_note,
            sources=model.sources,
            derived=(derivation,),
            parameters=(
                _metric_from(
                    "clearance",
                    "Clearance",
                    "L/h",
                    [float(v.to("L/h").magnitude) for v in mc.parameters["clearance"]],
                    f"{model.clearance.explain(covariates)}, then spread over "
                    f"{display.number(float(cv.to('dimensionless').magnitude) * 100)} per cent "
                    "between-patient variation as the paper reports it",
                ),
                _metric_from(
                    "central_volume",
                    "Central volume",
                    "L",
                    [float(typical.central_volume.to("L").magnitude)] * mc.n,
                    f"{model.central_volume.explain(covariates)}, the same for every simulated "
                    "patient because the paper fixed it and published no variability for it",
                ),
            ),
            metrics=(
                _metric_from(
                    window.metric_id,
                    window.label,
                    "mg*h/L",
                    [float(a) for a in aucs],
                    f"{window.note} The area under the concentration-time curve is added up by "
                    "the trapezoidal rule over the simulated curve: each step between two "
                    "computed points is a trapezium, and the AUC is their sum.",
                ),
                _metric_from(
                    "cmax_window",
                    "Highest level in that stretch",
                    "mg/L",
                    [float(p) for p in peaks],
                    f"The highest plasma level reached in the same stretch of time. {window.note}",
                ),
            ),
            targets=tuple(targets),
            times_h=[float(t) for t in times.to("h").magnitude],
            band=Band(
                unit="mg/L",
                p05=[float(v) for v in bands[P_LOW].to("mg/L").magnitude],
                p50=[float(v) for v in bands[P_MID].to("mg/L").magnitude],
                p95=[float(v) for v in bands[P_HIGH].to("mg/L").magnitude],
            ),
            samples=mc.n,
            seed=mc.seed,
            grade=grade,
            grade_reasons=grade_reasons,
            domain_status=egfr.verdict.status,
            domain_reasons=egfr.verdict.reasons,
            values=tuple(_wire(v) for v in model.values),
            assumptions=ASSUMPTIONS,
            disclaimer=DISCLAIMER,
        )

    return api
