"""Effect endpoint: what a concentration curve does, through a PD model the reader types in.

Safety rules, the same as the other expert screens:

* Off unless VP_DEMO_MODE=1.
* Every pharmacodynamic number is typed in by the reader. No drug in the knowledge base has
  a sourced PD model yet, so nothing here comes from the evidence base and every answer is
  grade D with that said in words (SPEC rules 1 and 3).
* The spread comes from the pharmacokinetics: the PD parameters are one set of numbers the
  reader chose, so the band is "this effect model over patients who differ in clearance and
  volume", never "the uncertainty in the effect". The response says so.

The pharmacodynamic models themselves are vp_pd's, which is checked against the closed forms
(A-0034). This module only wires them to the Monte Carlo and words the result.
"""

from __future__ import annotations

from typing import Annotated, Literal

import numpy as np
import pint
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from vp_api import messages
from vp_api.demo import DEMO_SOLVER, DEMO_WORKERS, OUTPUT_POINTS, Band, Uncertain
from vp_api.pk_builder import MAX_DOSES, CompartmentalBuilder, RegimenInputs
from vp_core import Grade, GradeReason
from vp_pd import (
    ConcentrationProfile,
    IndirectKind,
    IndirectResponse,
    effect_site,
    indirect_response,
    sigmoid_emax,
)
from vp_reporting.display import number
from vp_uncertainty import LogNormal, run_monte_carlo
from vp_units import quantity, quantity_array
from vp_units.pydantic_types import (
    Dimensionless,
    Mass,
    MassConcentration,
    Rate,
    Time,
    Volume,
    VolumetricFlow,
)

MAX_SAMPLES = 2000  # literal-ok: request-size limit, not a clinical value
MIN_SAMPLES = 50  # literal-ok: request-size limit, not a clinical value
MAX_UNIT_LABEL = 24  # literal-ok: how long an effect's unit label may be, not a value

# The effect's unit is a LABEL, not a unit this project's registry knows. An effect is
# whatever the reader is modelling: a blood pressure in mmHg, a sedation score with no unit
# at all, a count of cells per litre. The registry holds only SI and exact definitional
# conversions on purpose (packages/units/definitions.txt), and adding a pressure or a
# "BIS points" unit to it to satisfy a text box would change the registry fingerprint that
# every reproducibility snapshot records. So the arithmetic runs dimensionless, exactly as
# vp_pd writes it, and the label travels beside the numbers without ever being parsed.

ASSUMPTIONS = ("A-0034", "A-0047")

SPREAD_NOTE = (
    "The band is this one effect model over patients who differ in clearance and volume. "
    "It is not the uncertainty in the effect model itself: its numbers were typed in, and "
    "nothing here says how far from the truth they are."
)


class UncertainVolume(Uncertain):
    median: Volume


class UncertainFlow(Uncertain):
    median: VolumetricFlow


class UncertainRate(Uncertain):
    median: Rate


class SigmoidEmaxSpec(BaseModel):
    """E = E0 + Emax * C^n / (EC50^n + C^n), optionally driven by an effect compartment."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["sigmoid_emax"]
    effect_unit: Annotated[str, Field(min_length=1, max_length=MAX_UNIT_LABEL)]
    # units-ok: JSON wire boundary; the unit is effect_unit, which the reader names
    e0: float
    # units-ok: JSON wire boundary; same unit as e0, and may be negative
    emax: float
    ec50: MassConcentration
    hill: Dimensionless
    ke0: Rate | None = None


class IndirectSpec(BaseModel):
    """One of the four indirect response models (Dayneka, Garg & Jusko 1993)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["indirect_response"]
    indirect_kind: Literal["I", "II", "III", "IV"]
    effect_unit: Annotated[str, Field(min_length=1, max_length=MAX_UNIT_LABEL)]
    # units-ok: JSON wire boundary; effect_unit per hour, which the reader names
    kin: float
    kout: Rate
    max_effect: Dimensionless
    c50: MassConcentration
    ke0: Rate | None = None


EffectSpec = Annotated[SigmoidEmaxSpec | IndirectSpec, Field(discriminator="kind")]


class PdRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    route: Literal["iv_bolus", "oral"]
    dose: Mass
    interval: Time
    number_of_doses: Annotated[int, Field(ge=1, le=MAX_DOSES)]
    clearance: UncertainFlow
    volume: UncertainVolume
    absorption_rate: UncertainRate | None = None
    bioavailability: Dimensionless | None = None
    peripheral_volume: Volume | None = None
    intercompartmental_flow: VolumetricFlow | None = None
    horizon: Time
    samples: Annotated[int, Field(ge=MIN_SAMPLES, le=MAX_SAMPLES)]
    seed: int
    effect: EffectSpec


class EffectBand(Band):
    """The same percentile curves, in the effect's own unit rather than mg/L."""

    unit: str  # type: ignore[assignment]  # the reader names it; mg/L is not implied


class PdResponse(BaseModel):
    times_unit: Literal["h"]
    # units-ok: JSON wire boundary, unit given in times_unit
    times: list[float]
    concentration: Band
    effect: EffectBand
    effect_site: Band | None
    effect_explanation: str
    spread_note: str
    grade: Grade
    grade_reasons: list[GradeReason]
    assumptions: list[str]
    samples: int
    seed: int
    solver: str
    disclaimer: str


DISCLAIMER = (
    "Decision support only. Not a prescription. Research use only: not validated for clinical use."
)


def _grid(req: PdRequest) -> tuple[pint.Quantity, float]:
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
    return quantity_array(grid, "h"), end


def _emax_words(spec: SigmoidEmaxSpec) -> str:
    hill = float(spec.hill.to("dimensionless").magnitude)
    shape = "" if hill == 1 else f"^{number(hill)}"
    driver = "the effect-site concentration Ce" if spec.ke0 else "the plasma concentration C"
    return (
        f"E = E0 + Emax x C{shape} / (EC50{shape} + C{shape}), with E0 = "
        f"{number(spec.e0)} {spec.effect_unit}, Emax = {number(spec.emax)} {spec.effect_unit} "
        f"and EC50 = {number(float(spec.ec50.to('mg/L').magnitude))} mg/L, driven by {driver}."
    )


def _indirect_words(spec: IndirectSpec) -> str:
    kout = float(spec.kout.to("1/h").magnitude)
    baseline = spec.kin / kout
    which = {
        "I": "the drug slows the response's production",
        "II": "the drug slows the response's loss",
        "III": "the drug speeds the response's production",
        "IV": "the drug speeds the response's loss",
    }[spec.indirect_kind]
    half = "IC50" if spec.indirect_kind in ("I", "II") else "SC50"
    most = "Imax" if spec.indirect_kind in ("I", "II") else "Smax"
    return (
        f"Indirect response model {spec.indirect_kind}: {which}. The response starts at its "
        f"baseline kin / kout = {number(spec.kin)} / {number(kout)} per hour = "
        f"{number(baseline)} {spec.effect_unit}, and the drug changes it by "
        f"{most} x C / ({half} + C) with {most} = "
        f"{number(float(spec.max_effect.to('dimensionless').magnitude))} and {half} = "
        f"{number(float(spec.c50.to('mg/L').magnitude))} mg/L."
    )


def _effect_for_sample(
    req: PdRequest, times: pint.Quantity, conc_mg_l: np.ndarray
) -> tuple[np.ndarray, np.ndarray | None]:
    """The effect for one simulated patient, and its effect-site curve when there is one."""
    profile = ConcentrationProfile(times=times, concentration=quantity_array(conc_mg_l, "mg/L"))
    spec = req.effect
    driver = quantity_array(conc_mg_l, "mg/L")
    ce: np.ndarray | None = None
    if spec.ke0 is not None:
        site = effect_site(
            profile,
            ke0=spec.ke0,
            initial=quantity(0.0, "mg/L"),
            grid=times,
        )
        ce = np.asarray(site.to("mg/L").magnitude, dtype=np.float64)
        driver = site
    if isinstance(spec, SigmoidEmaxSpec):
        # E0 = 0 and Emax = 1 give the saturation fraction itself, from vp_pd's own stable
        # form; the reader's E0 and Emax then scale it. Same arithmetic, no unit invented.
        frac = sigmoid_emax(
            driver,
            e0=quantity(0.0, "dimensionless"),
            emax=quantity(1.0, "dimensionless"),
            ec50=spec.ec50,
            hill=spec.hill,
        )
        f = np.asarray(frac.to("dimensionless").magnitude, dtype=np.float64)
        return spec.e0 + spec.emax * f, ce
    # kin is "effect units per hour" and the effect's unit is a label, so the solve runs in
    # units of 1/h and the baseline kin/kout comes out as the reader's own number.
    model = IndirectResponse(
        kind=IndirectKind(spec.indirect_kind),
        kin=quantity(spec.kin, "1/h"),
        kout=spec.kout,
        max_effect=spec.max_effect,
        c50=spec.c50,
    )
    driven = ConcentrationProfile(times=times, concentration=driver)
    r = indirect_response(model, driven, times, DEMO_SOLVER)
    return np.asarray(r.to("dimensionless").magnitude, dtype=np.float64), ce


def _band(rows: np.ndarray, unit: str) -> EffectBand:
    p05, p50, p95 = (np.percentile(rows, p, axis=0) for p in (5, 50, 95))
    return EffectBand(
        unit=unit,
        p05=[float(x) for x in p05],
        p50=[float(x) for x in p50],
        p95=[float(x) for x in p95],
    )


def router() -> APIRouter:
    r = APIRouter(prefix="/api/v1/demo", tags=["demo"])

    @r.post("/pd")
    def effect_demo(req: PdRequest) -> PdResponse:
        if req.route == "oral" and (req.absorption_rate is None or req.bioavailability is None):
            raise HTTPException(
                422, "the oral route needs an absorption rate and a bioavailability"
            )
        if (req.peripheral_volume is None) != (req.intercompartmental_flow is None):
            raise HTTPException(
                422, "a peripheral volume and an intercompartmental flow go together"
            )
        times, _end = _grid(req)
        dists = {
            "clearance": LogNormal(median=req.clearance.median, cv=req.clearance.cv),
            "volume": LogNormal(median=req.volume.median, cv=req.volume.cv),
        }
        if req.route == "oral" and req.absorption_rate is not None:
            dists["ka"] = LogNormal(median=req.absorption_rate.median, cv=req.absorption_rate.cv)
        build = CompartmentalBuilder(
            inputs_json=RegimenInputs(
                route=req.route,
                dose=req.dose,
                interval=req.interval,
                number_of_doses=req.number_of_doses,
                bioavailability=req.bioavailability,
                peripheral_volume=req.peripheral_volume,
                intercompartmental_flow=req.intercompartmental_flow,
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
        conc = mc.concentrations["central"].to("mg/L").magnitude
        try:
            pairs = [_effect_for_sample(req, times, row) for row in conc]
        except (ArithmeticError, ValueError) as e:
            raise HTTPException(422, messages.plain(f"the effect model refused this: {e}")) from e
        effects = np.asarray([p[0] for p in pairs], dtype=np.float64)
        sites = [p[1] for p in pairs]
        spec = req.effect
        words = _emax_words(spec) if isinstance(spec, SigmoidEmaxSpec) else _indirect_words(spec)
        if spec.ke0 is not None:
            words += (
                " The effect site fills from the plasma at ke0 = "
                f"{number(float(spec.ke0.to('1/h').magnitude))} per hour, so the effect lags "
                "behind the level in the blood."
            )
        site_band: Band | None = None
        if sites[0] is not None:
            rows = np.asarray([s for s in sites if s is not None], dtype=np.float64)
            p05, p50, p95 = (np.percentile(rows, p, axis=0) for p in (5, 50, 95))
            site_band = Band(
                unit="mg/L",
                p05=[float(x) for x in p05],
                p50=[float(x) for x in p50],
                p95=[float(x) for x in p95],
            )
        plasma = mc.percentiles("central", [5, 50, 95])
        return PdResponse(
            times_unit="h",
            times=[float(t) for t in times.to("h").magnitude],
            concentration=Band(
                unit="mg/L",
                p05=[float(x) for x in plasma[5].to("mg/L").magnitude],
                p50=[float(x) for x in plasma[50].to("mg/L").magnitude],
                p95=[float(x) for x in plasma[95].to("mg/L").magnitude],
            ),
            effect=_band(effects, spec.effect_unit),
            effect_site=site_band,
            effect_explanation=words,
            spread_note=SPREAD_NOTE,
            grade=Grade.D,
            grade_reasons=[
                GradeReason(
                    code="USER_SUPPLIED_PARAMETERS",
                    message=(
                        "every pharmacokinetic and pharmacodynamic number here was typed in "
                        "on this screen, not read from a sourced record"
                    ),
                ),
                GradeReason(
                    code="NO_VALIDATED_MODEL",
                    message=(
                        "no drug in the knowledge base has a pharmacodynamic model yet, and "
                        "no predicted effect has been compared with a measured one"
                    ),
                ),
            ],
            assumptions=list(ASSUMPTIONS),
            samples=mc.n,
            seed=mc.seed,
            solver=f"{DEMO_SOLVER.method.value} rtol={DEMO_SOLVER.rtol} atol={DEMO_SOLVER.atol}",
            disclaimer=DISCLAIMER,
        )

    return r
