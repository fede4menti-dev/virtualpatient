"""Published PK/PD models, run for one patient: the first effect here nobody typed in.

Different from the effect screen next door in the way that matters most. There, every
pharmacodynamic number is the reader's own, so every answer is grade D. Here each number
comes from one paper with the table it is printed in, the patient is checked against that
paper's population and refused outside it, and the result says which assumptions it rests
on.

Safety rules, as for the other demo endpoints:

* Off unless VP_DEMO_MODE=1, and no patient data is stored.
* Plasma and the modelled response only. The model has no tissue compartments.
* Decision support: no dose is recommended, and the response is shown as a band, never as
  one number.
* A route the study did not give the drug by is refused, with the paper's own reason.

The pharmacodynamic model itself is vp_pd's, checked against the closed forms (A-0034).
This module reads the records, checks the patient, wires the model to the Monte Carlo and
words the result.
"""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import pint
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from vp_api import messages
from vp_api.demo import DEMO_SOLVER, DEMO_WORKERS, OUTPUT_POINTS, Band
from vp_api.pk_builder import MAX_DOSES, CompartmentalBuilder, RegimenInputs
from vp_core import Grade, GradeReason
from vp_drug.pd_models import PublishedPdModel, load_published_pd_model
from vp_drug.pd_specs import BLOCKED, PD_SPECS
from vp_drug.population import Covariate
from vp_drug.small_molecule import DrugModelError, SourcedValue
from vp_evidence.drafts import load_bundle
from vp_pd import ConcentrationProfile, IndirectKind, IndirectResponse, indirect_response
from vp_reporting.display import number
from vp_uncertainty import LogNormal, run_monte_carlo
from vp_units import quantity_array
from vp_units.pydantic_types import Mass, Time

MAX_SAMPLES = 2000  # literal-ok: request-size limit, not a clinical value
MIN_SAMPLES = 50  # literal-ok: request-size limit, not a clinical value
PERCENT = 100.0  # literal-ok: percent is per hundred
P_LOW, P_MID, P_HIGH = 5, 50, 95  # literal-ok: percentile levels shown (SPEC §9)
_BASELINE_STREAM = 1  # literal-ok: names a random stream, not a clinical value

ASSUMPTIONS = ("A-0034", "A-0048")

SPREAD_NOTE = (
    "The band is this one effect model over patients who differ in clearance and in the "
    "volume the drug spreads through, and in where their count starts. It is not the "
    "uncertainty in the effect model: the paper estimated no patient-to-patient variability "
    "for the loss rate, the half-effect concentration or the maximum effect, so those are "
    "one set of numbers for everybody."
)

DISCLAIMER = (
    "Decision support only. Not a prescription. Research use only: not validated for clinical use."
)

#: Which of the four indirect response models each spec kind is, in vp_pd's own terms.
_KINDS = {
    "inhibit_production": IndirectKind.INHIBIT_PRODUCTION,
    "inhibit_loss": IndirectKind.INHIBIT_LOSS,
    "stimulate_production": IndirectKind.STIMULATE_PRODUCTION,
    "stimulate_loss": IndirectKind.STIMULATE_LOSS,
}

_WHAT_THE_DRUG_DOES = {
    "inhibit_production": "The drug slows the making of the response",
    "inhibit_loss": "The drug slows the loss of the response",
    "stimulate_production": "The drug speeds the making of the response",
    "stimulate_loss": "The drug speeds the loss of the response",
}

#: How a response unit is read aloud, where "1/nL" would be unreadable in a sentence.
_UNIT_WORDS = {"1/nL": "per nanolitre"}


class PublishedPdRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str = Field(min_length=1, max_length=64)
    route: str = Field(min_length=1, max_length=32)
    dose: Mass
    interval: Time
    number_of_doses: Annotated[int, Field(ge=1, le=MAX_DOSES)]
    horizon: Time
    age: Time
    #: The patient's weight, carried as a quantity so the unit is never assumed.
    weight: Mass | None = None
    samples: Annotated[int, Field(ge=MIN_SAMPLES, le=MAX_SAMPLES)]
    seed: int


class ResponseBand(Band):
    """The same percentile curves, in the response's own unit rather than mg/L."""

    unit: str  # type: ignore[assignment]  # a cell count is not a drug level


class Parameter(BaseModel):
    """One number the model is built from, with where it is printed."""

    key: str
    # units-ok: JSON wire boundary, unit given in the unit field below
    value: float
    unit: str
    source: str
    source_locator: str
    note: str | None
    verified: bool


class CatalogueEntry(BaseModel):
    model_id: str
    name: str
    #: The paper every number in this model is printed in, for a screen to cite.
    source: str
    response_label: str
    response_unit: str
    routes: list[str]
    blocked_routes: dict[str, str]
    dose_unit: str
    population_note: str
    model_note: str


class BlockedEntry(BaseModel):
    drug: str
    why: str


class Catalogue(BaseModel):
    models: list[CatalogueEntry]
    blocked: list[BlockedEntry]


class PublishedPdResponse(BaseModel):
    model_id: str
    name: str
    times_unit: Literal["h"]
    # units-ok: JSON wire boundary, unit given in times_unit
    times: list[float]
    concentration: Band
    response: ResponseBand
    response_label: str
    explanation: str
    population_note: str
    model_note: str
    spread_note: str
    parameters: list[Parameter]
    grade: Grade
    grade_reasons: list[GradeReason]
    assumptions: list[str]
    samples: int
    seed: int
    solver: str
    disclaimer: str


def _wire(v: SourcedValue) -> Parameter:
    return Parameter(
        key=v.key,
        value=float(v.value.magnitude),
        unit=f"{v.value.units:~P}" if str(v.value.units) else "dimensionless",
        source=v.source,
        source_locator=v.source_locator,
        note=v.note,
        verified=v.verified,
    )


def _uniform(n: int, seed: int) -> np.ndarray:
    """Uniform draws for the baseline, on their own stream.

    The Monte Carlo has its own Latin hypercube over the pharmacokinetic parameters. The
    baseline is drawn here instead of there because it does not enter the pharmacokinetic
    model at all, and from a stream of its own so that adding or removing a PK parameter
    later cannot silently move every baseline.
    """
    rng = np.random.default_rng([seed, _BASELINE_STREAM])
    return rng.uniform(size=n)


def _grid(req: PublishedPdRequest) -> pint.Quantity:
    end = float(req.horizon.to("h").magnitude)
    tau = float(req.interval.to("h").magnitude)
    last = tau * (req.number_of_doses - 1)
    if last + tau > end:
        raise HTTPException(
            422,
            "the horizon must reach the end of the last dosing interval: "
            f"{number(last + tau)} h of regimen against a horizon of {number(end)} h",
        )
    grid = np.unique(
        np.concatenate([np.linspace(0.0, end, OUTPUT_POINTS), tau * np.arange(req.number_of_doses)])
    )
    return quantity_array(grid, "h")


def _check_patient(model: PublishedPdModel, req: PublishedPdRequest) -> None:
    """Refuse a patient outside the population the paper fitted (SPEC rule 3, A-0045)."""
    age_low, age_high = model.range_for(Covariate.AGE)
    age = req.age.to("year")
    if age < age_low.value or age > age_high.value:
        raise HTTPException(
            422,
            f"this model was fitted to patients from {number(float(age_low.value.magnitude))} "
            f"to {number(float(age_high.value.magnitude))} years old, and this patient is "
            f"{number(float(age.magnitude))}. Outside that range the model is extrapolating, "
            "so it refuses rather than answering.",
        )
    if req.weight is None:
        return
    w_low, w_high = model.range_for(Covariate.WEIGHT)
    w = float(req.weight.to("kg").magnitude)
    if w < float(w_low.value.to("kg").magnitude) or w > float(w_high.value.to("kg").magnitude):
        raise HTTPException(
            422,
            f"this model was fitted to patients from {number(float(w_low.value.magnitude))} to "
            f"{number(float(w_high.value.magnitude))} kg, and this patient is {number(w)} kg. "
            "Outside that range the model is extrapolating, so it refuses rather than "
            "answering.",
        )


def _words(model: PublishedPdModel) -> str:
    pd = model.spec.pd
    unit = _UNIT_WORDS.get(pd.response_unit, pd.response_unit)
    kout = float(model.loss_rate.value.to("1/day").magnitude)
    baseline = float(model.baseline.value.magnitude)
    imax = float(model.max_effect.value.to("dimensionless").magnitude)
    c50 = float(model.half_effect.value.to("ng/mL").magnitude)
    hill = float(model.hill.value.to("dimensionless").magnitude)
    shape = "" if hill == 1 else f"^{number(hill)}"
    most = "Imax" if pd.kind.startswith("inhibit") else "Smax"
    half = "IC50" if pd.kind.startswith("inhibit") else "SC50"
    floor = baseline * (1 - imax) if pd.kind == "inhibit_production" else None
    limit = (
        ""
        if floor is None
        else (
            f" With production fully blocked the count settles at baseline x (1 - {most}) = "
            f"{number(floor)} {unit}, which is as low as this model goes."
        )
    )
    return (
        f"{_WHAT_THE_DRUG_DOES[pd.kind]}. {pd.response_label} starts at its published "
        f"baseline of {number(baseline)} {unit} and is lost at "
        f"{number(kout)} per day, so it is made at baseline x kout = "
        f"{number(baseline * kout)} {unit} per day. The drug changes that by "
        f"{most} x C{shape} / ({half}{shape} + C{shape}) with {most} = {number(imax)} and "
        f"{half} = {number(c50)} ng/mL.{limit}"
    )


def _grade(model: PublishedPdModel) -> tuple[Grade, list[GradeReason]]:
    """Better than typed-in numbers, not as good as a validated model (SPEC §9)."""
    reasons = [
        GradeReason(
            code="UNVERIFIED_PARAMETERS",
            message=(
                f"all {len(model.sourced())} numbers come from draft records that one person "
                "extracted and nobody has checked against the paper yet"
            ),
        ),
        GradeReason(
            code="SINGLE_SOURCE_POPULATION",
            message=(
                "the whole model comes from one study of 70 people, so nothing here has been "
                "checked against a second population"
            ),
        ),
        GradeReason(
            code="EQUATION_NOT_READ",
            message=(
                "the paper's governing equation is published only as an image, so where the "
                "maximum effect sits is read off the paper's definitions rather than quoted "
                "(assumption A-0048)"
            ),
        ),
        GradeReason(
            code="NO_MEASURED_COMPARISON",
            message=(
                "one prediction from this model has been checked against a published figure, "
                "the proportion of baseline eosinophils left at week 12 on 75 mg into a vein, "
                "and came out within 1.5-fold of it. That figure is the source paper's own "
                "dose-response fit rather than a raw measured count, so it shows two models "
                "of the same data agreeing. One point is not a validation set"
            ),
        ),
    ]
    return Grade.C, reasons


def _catalogue(sources: dict[str, str]) -> Catalogue:
    return Catalogue(
        models=[
            CatalogueEntry(
                model_id=s.model_id,
                name=s.name,
                source=sources.get(s.model_id, "not recorded"),
                response_label=s.pd.response_label,
                response_unit=s.pd.response_unit,
                routes=list(s.routes),
                blocked_routes=dict(s.blocked_routes),
                dose_unit=s.dose_unit,
                population_note=s.population_note,
                model_note=s.model_note,
            )
            for s in PD_SPECS.values()
        ],
        blocked=[BlockedEntry(drug=d, why=w) for d, w in BLOCKED.items()],
    )


def router(bundle_path: Path) -> APIRouter:
    r = APIRouter(prefix="/api/v1/demo", tags=["demo"])
    bundle = load_bundle(bundle_path)

    # One line per source in the bundle, so a screen can cite the paper beside a range
    # rather than the model's own name.
    sources = {
        spec.model_id: ", ".join(f"{src.title} ({src.year})" for src in bundle.sources)
        for spec in PD_SPECS.values()
    }

    @r.get("/published-pd/models")
    def models() -> Catalogue:
        return _catalogue(sources)

    @r.post("/published-pd")
    def published_pd(req: PublishedPdRequest) -> PublishedPdResponse:
        spec = PD_SPECS.get(req.model_id)
        if spec is None:
            known = ", ".join(sorted(PD_SPECS)) or "none"
            raise HTTPException(
                422,
                f"there is no published effect model called {req.model_id} here. "
                f"The models that are: {known}.",
            )
        if req.route not in spec.routes:
            why = spec.blocked_routes.get(req.route)
            if why is None:
                allowed = ", ".join(spec.routes)
                why = f"this model was fitted to {allowed} only."
            raise HTTPException(422, why)
        try:
            model = load_published_pd_model(bundle, spec)
        except DrugModelError as e:
            raise HTTPException(422, messages.plain(str(e))) from e
        _check_patient(model, req)
        times = _grid(req)

        cl_cv = model.clearance_cv
        vc_cv = model.central_volume_cv
        if cl_cv is None or vc_cv is None:
            raise HTTPException(
                422,
                "this model does not publish how much clearance and volume vary between "
                "patients, so a band cannot be drawn for it.",
            )
        dists = {
            "clearance": LogNormal(
                median=model.clearance.value,
                cv=cl_cv.value.to("dimensionless"),
            ),
            "volume": LogNormal(
                median=model.central_volume.value,
                cv=vc_cv.value.to("dimensionless"),
            ),
        }
        build = CompartmentalBuilder(
            inputs_json=RegimenInputs(
                route="iv_bolus",
                dose=req.dose,
                interval=req.interval,
                number_of_doses=req.number_of_doses,
                # Q = Kcp x Vc: the paper prints the rate constant and the volume, never Q.
                peripheral_volume=model.peripheral_volume.value,
                intercompartmental_flow=model.intercompartmental_clearance(),
            ).model_dump_json()
        )
        try:
            mc = run_monte_carlo(
                build,
                dists,
                times,
                DEMO_SOLVER,
                n=req.samples,
                seed=req.seed,
                workers=DEMO_WORKERS,
            )
        except (ArithmeticError, ValueError) as e:
            raise HTTPException(422, messages.plain(f"the simulation failed: {e}")) from e

        pd_model = IndirectResponse(
            kind=_KINDS[spec.pd.kind],
            # The solve is normalised to R/R0, so kin enters only through kout; the baseline
            # multiplies the answer below, which is where each patient's own baseline goes.
            kin=model.loss_rate.value,
            kout=model.loss_rate.value,
            max_effect=model.max_effect.value,
            c50=model.half_effect.value,
        )
        # Each patient starts from their own count. The paper gives a between-patient
        # variability for the baseline and for nothing else in the effect model, so this is
        # the only pharmacodynamic spread there is, and the note beside the result says so.
        # Drawn through the project's own LogNormal, whose median is the typical value, which
        # is the shape the source's own footnote describes: %CV = 100 x sqrt(exp(ETA) - 1).
        baseline = float(model.baseline.value.magnitude)
        if model.baseline_cv is None:
            baselines = np.full(req.samples, baseline, dtype=np.float64)
        else:
            draws = LogNormal(
                median=model.baseline.value, cv=model.baseline_cv.value.to("dimensionless")
            ).from_uniform(_uniform(req.samples, req.seed))
            baselines = np.asarray(draws.magnitude, dtype=np.float64)

        conc = mc.concentrations["central"].to("mg/L").magnitude
        try:
            rows = np.asarray(
                [
                    b
                    * np.asarray(
                        indirect_response(
                            pd_model,
                            ConcentrationProfile(
                                times=times, concentration=quantity_array(row, "mg/L")
                            ),
                            times,
                            DEMO_SOLVER,
                        )
                        .to("dimensionless")
                        .magnitude,
                        dtype=np.float64,
                    )
                    for row, b in zip(conc, baselines, strict=True)
                ],
                dtype=np.float64,
            )
        except (ArithmeticError, ValueError) as e:
            raise HTTPException(422, messages.plain(f"the effect model refused this: {e}")) from e

        p05, p50, p95 = (np.percentile(rows, p, axis=0) for p in (P_LOW, P_MID, P_HIGH))
        plasma = mc.percentiles("central", [P_LOW, P_MID, P_HIGH])
        grade, reasons = _grade(model)
        return PublishedPdResponse(
            model_id=spec.model_id,
            name=spec.name,
            times_unit="h",
            times=[float(t) for t in times.to("h").magnitude],
            concentration=Band(
                unit="mg/L",
                p05=[float(x) for x in plasma[P_LOW].to("mg/L").magnitude],
                p50=[float(x) for x in plasma[P_MID].to("mg/L").magnitude],
                p95=[float(x) for x in plasma[P_HIGH].to("mg/L").magnitude],
            ),
            response=ResponseBand(
                unit=spec.pd.response_unit,
                p05=[float(x) for x in p05],
                p50=[float(x) for x in p50],
                p95=[float(x) for x in p95],
            ),
            response_label=spec.pd.response_label,
            explanation=_words(model),
            population_note=spec.population_note,
            model_note=spec.model_note,
            spread_note=SPREAD_NOTE,
            parameters=[_wire(v) for v in model.sourced()],
            grade=grade,
            grade_reasons=reasons,
            assumptions=list(ASSUMPTIONS),
            samples=req.samples,
            seed=req.seed,
            solver=DEMO_SOLVER.method.value,
            disclaimer=DISCLAIMER,
        )

    return r
