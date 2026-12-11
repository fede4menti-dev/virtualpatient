"""Interactions screen (Phase 2): a second medicine changes the victim's clearance over time.

The victim is a sourced drug model (midazolam IV, draft records) on the sourced reference body,
exactly as on the doctor screen. The perpetrator and every interaction constant are TYPED by
the user: no perpetrator, Ki, kinact, KI, Emax, EC50, kdeg or fm is in the knowledge base yet,
so every result is grade D and says so.

Perpetrator: one compartment with first-order absorption, described by apparent oral clearance
CL/F, apparent volume V/F and ka (the usual published PopPK summary). The concentration at the
enzyme is its unbound PLASMA concentration fu · C (A-0032): a stand-in for the unbound liver
concentration, which a one-compartment summary cannot give.

The victim's hepatic CL_int is scaled over time by fm · a(t) + (1 - fm), with a(t) from the
enzyme turnover of vp_ddi.dynamic. Each simulated patient is run with and without the
perpetrator using the same sampled CL_int, so the AUC ratio is paired per patient.

Static cross-check (SPEC §8.3): the same mechanisms at the perpetrator's highest unbound
concentration, held constant with the enzyme at steady state, and the well-stirred liver for
an IV victim: ratio = CL(CL_int) / CL(CL_int · (fm · a + 1 - fm)). When all mechanisms act
the same way, the dynamic ratio lies between 1 and this value (tested).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Self

import numpy as np
import pint
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from vp_api.demo import DEMO_SOLVER, DEMO_WORKERS, MAX_DOSES, OUTPUT_POINTS
from vp_api.pbpk_demo import (
    EARLY_POINTS,
    EARLY_START_H,
    PbpkRequest,
    _body_json,
    _PbpkBuilder,
    _physiology,
)
from vp_api.tdm import plasma_clearance
from vp_audit import SolverMethod, SolverSettings
from vp_ddi import Enzyme, EnzymeActivity, Exposure, Perpetration, enzyme_activity
from vp_ddi.mechanisms import induction_fold, reversible_fraction, tdi_fraction
from vp_drug.small_molecule import DrugModel
from vp_patient.reference_body import ReferenceBody
from vp_pk import (
    ClearanceModulation,
    Compartment,
    Depot,
    DepotDose,
    Elimination,
    Infusion,
    LinearPKModel,
    Regimen,
    simulate,
)
from vp_pk.pbpk import LIVER, VENOUS
from vp_uncertainty import LogNormal, MonteCarloResult, run_monte_carlo, simulate_samples
from vp_units import Dimension, quantity, quantity_array
from vp_units.pydantic_types import (
    Dimensionless,
    Mass,
    MassConcentration,
    Rate,
    Time,
    Volume,
    VolumetricFlow,
)

Vec = np.ndarray  # units-ok: engine-internal numeric array alias

TURNOVER_SOLVER = SolverSettings(method=SolverMethod.LSODA, rtol=1e-8, atol=1e-10, solver_units="h")
STEADY_SHARE = 0.02  # literal-ok: warning threshold (2% change in the last hour before the victim)
MIN_OBSERVE_H = (
    24  # literal-ok: shortest window after the victim's last dose (as the doctor screen)
)
MAX_OBSERVE_H = 336  # literal-ok: longest window searched after the victim's last dose (14 days)
AUC_CAPTURE = 0.99  # literal-ok: share of the slowest patients' exposure the window must hold
SLOW_QUANTILE = 0.05  # literal-ok: size the window on the 5th-percentile (slowest) clearance
_UG = "ug/L"


class PerpetratorInput(BaseModel):
    """The other medicine, as a one-compartment oral PopPK summary plus its mechanisms."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    dose: Mass
    number_of_doses: Annotated[int, Field(ge=1, le=MAX_DOSES)]
    interval: Time | None = None
    clearance_over_f: VolumetricFlow
    volume_over_f: Volume
    absorption_rate: Rate
    fu: Dimensionless
    ki: MassConcentration | None = None
    kinact: Rate | None = None
    ki_inact: MassConcentration | None = None
    emax: Dimensionless | None = None
    ec50: MassConcentration | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.number_of_doses > 1 and self.interval is None:
            raise ValueError("give the time between doses of the other medicine")
        if self.number_of_doses == 1 and self.interval is not None:
            raise ValueError("a single dose of the other medicine has no interval")
        for name, v in (
            ("dose", self.dose),
            ("CL/F", self.clearance_over_f),
            ("V/F", self.volume_over_f),
            ("ka", self.absorption_rate),
        ):
            if v.magnitude <= 0:
                raise ValueError(f"{name} of the other medicine must be greater than zero")
        if self.interval is not None and self.interval.magnitude <= 0:
            raise ValueError("the other medicine's dosing interval must be positive")
        fu = float(self.fu.to("").magnitude)
        if not 0 < fu <= 1:
            raise ValueError("fu of the other medicine must be above 0 and at most 1")
        return self

    def perpetration(self, enzyme: str) -> Perpetration:
        return Perpetration(
            enzyme=enzyme,
            ki=self.ki,
            kinact=self.kinact,
            ki_inact=self.ki_inact,
            emax=self.emax,
            ec50=self.ec50,
        )


class EnzymeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=40)
    kdeg: Rate
    fm: Dimensionless
    """Fraction of the victim's hepatic CL_int through this enzyme (typed: not on record)."""


class Ratio(BaseModel):
    """A dimensionless ratio across simulated patients (never a single number)."""

    p05: float  # units-ok: dimensionless ratio on the JSON wire
    p50: float  # units-ok: dimensionless ratio on the JSON wire
    p95: float  # units-ok: dimensionless ratio on the JSON wire


class StaticCheck(BaseModel):
    peak_unbound_ug_l: float  # units-ok: JSON wire, unit in the name
    activity_at_peak: float  # units-ok: dimensionless on the JSON wire
    ratio_at_peak: float  # units-ok: dimensionless on the JSON wire
    same_direction: bool
    """All typed mechanisms push the same way (inhibition only, or induction only)."""
    formula: str
    note: str


class EnzymeCurve(BaseModel):
    name: str
    reversible: list[float]  # units-ok: dimensionless on the JSON wire
    amount: list[float]  # units-ok: dimensionless on the JSON wire
    activity: list[float]  # units-ok: dimensionless on the JSON wire


@dataclass(frozen=True)
class _ModulatedBuilder:
    """Picklable: the victim builder plus a fixed modulation and a dose-time shift."""

    victim: _PbpkBuilder
    shift_h: float  # units-ok: hours, carried as plain text-safe values across processes
    grid_h: tuple[float, ...]  # units-ok: modulation grid in hours across processes
    factor: tuple[float, ...] | None  # units-ok: dimensionless factor across processes

    def __call__(
        self, p: Mapping[str, pint.Quantity]
    ) -> tuple[LinearPKModel, Regimen] | tuple[LinearPKModel, Regimen, ClearanceModulation]:
        model, reg = self.victim(p)
        shift = quantity(self.shift_h, "h")
        doses = tuple(
            d.model_copy(update={"start": d.start + shift})
            if isinstance(d, Infusion)
            else d.model_copy(update={"time": d.time + shift})
            for d in reg.doses
        )
        reg = Regimen(doses=doses)
        if self.factor is None:
            return model, reg
        mod = ClearanceModulation(
            times=quantity_array(np.array(self.grid_h), "h"),
            factors={LIVER: quantity_array(np.array(self.factor), "dimensionless")},
        )
        return model, reg, mod


@dataclass(frozen=True)
class InteractionRun:
    grid: pint.Quantity
    victim_start: pint.Quantity
    end: pint.Quantity
    without: MonteCarloResult
    with_: MonteCarloResult
    exposure: Exposure
    activity: EnzymeActivity
    auc_ratio: pint.Quantity
    """One paired ratio per simulated patient (dimensionless)."""
    static: StaticCheck
    warnings: list[str]


def _dose_times(n: int, interval: pint.Quantity | None) -> np.ndarray:
    tau = 0.0 if interval is None else float(interval.to("h").magnitude)
    return tau * np.arange(n)


def _grid(perp_h: np.ndarray, victim_h: np.ndarray, end: float) -> np.ndarray:
    step = end / (OUTPUT_POINTS - 1)
    doses = np.concatenate([perp_h, victim_h])
    early = (doses[:, None] + np.geomspace(EARLY_START_H, step, EARLY_POINTS)[None, :]).ravel()
    pre = victim_h[victim_h > 0] - EARLY_START_H
    pts = np.concatenate([np.linspace(0.0, end, OUTPUT_POINTS), doses, early, pre])
    return np.unique(pts[(pts >= 0) & (pts <= end)])


def perpetrator_exposure(p: PerpetratorInput, grid: pint.Quantity) -> Exposure:
    """Unbound plasma concentration of the perpetrator, fu · C(t), on ``grid`` (A-0032)."""
    model = LinearPKModel(
        compartments=(Compartment(name="central", volume=p.volume_over_f),),
        eliminations=(Elimination(compartment="central", clearance=p.clearance_over_f),),
        depots=(Depot(name="gut", target="central", ka=p.absorption_rate),),
    )
    one = quantity(1, "dimensionless")
    reg = Regimen(
        doses=tuple(
            DepotDose(time=quantity(float(t), "h"), amount=p.dose, depot="gut", bioavailability=one)
            for t in _dose_times(p.number_of_doses, p.interval)
        )
    )
    res = simulate(model, reg, grid, DEMO_SOLVER)
    amount = (res.concentrations["central"] * p.volume_over_f).to("mg").magnitude
    noise = DEMO_SOLVER.atol  # the solver's absolute tolerance, in mg (A-0032)
    if np.any(amount < -noise):
        raise HTTPException(422, "perpetrator concentration went below zero beyond solver noise")
    # Round-off at or below the solver's own tolerance is reported as zero, not hidden: the
    # tolerance is stated in A-0032 and a larger negative value is refused above.
    amount = np.where(amount < 0, 0.0, amount)
    c = quantity_array(amount, "mg", Dimension.MASS) / p.volume_over_f * p.fu
    return Exposure(times=res.times, unbound=c.to("mg/L"))


def _auc_from(conc: np.ndarray, grid_h: np.ndarray, start: float) -> np.ndarray:
    keep = grid_h >= start
    return np.asarray(np.trapezoid(conc[:, keep], grid_h[keep], axis=1))


@dataclass(frozen=True)
class InteractionSetup:
    pbpk_req: PbpkRequest
    body: ReferenceBody
    drug: DrugModel
    perpetrator: PerpetratorInput
    enzyme: EnzymeInput
    victim_start: pint.Quantity


def _simulate_pair(
    setup: InteractionSetup, grid_h: np.ndarray, factor: np.ndarray
) -> tuple[MonteCarloResult, MonteCarloResult]:
    req = setup.pbpk_req
    start = float(setup.victim_start.to("h").magnitude)
    base = _PbpkBuilder(req.model_dump_json(), _body_json(setup.body))
    hic = req.drug.hepatic_intrinsic_clearance
    grid = quantity_array(grid_h, "h", Dimension.TIME)
    gt = tuple(float(x) for x in grid_h)
    try:
        without = run_monte_carlo(
            _ModulatedBuilder(base, start, gt, None),
            {"cl_int": LogNormal(median=hic.median, cv=hic.cv)},
            grid,
            DEMO_SOLVER,
            n=req.samples,
            seed=req.seed,
            workers=DEMO_WORKERS,
        )
        with_ = simulate_samples(
            _ModulatedBuilder(base, start, gt, tuple(float(x) for x in factor)),
            without.parameters,
            grid,
            DEMO_SOLVER,
            seed=req.seed,
            workers=DEMO_WORKERS,
        )
    except (ArithmeticError, ValueError) as e:
        raise HTTPException(422, f"simulation failed: {e}") from e
    return without, with_


def _warnings(grid_h: np.ndarray, a: np.ndarray, factor: np.ndarray, start: float) -> list[str]:
    out: list[str] = []
    if start > 0:
        i0 = int(np.flatnonzero(grid_h <= start)[-1])
        j = int(np.flatnonzero(grid_h <= max(start - 1, 0))[-1])
        if abs(a[i0] - a[j]) > STEADY_SHARE * a[i0]:
            out.append(
                "The enzyme was still changing when the victim drug started (more than 2% in "
                "the last hour): the result depends strongly on the timing you entered."
            )
    if np.any(factor <= 0):
        out.append("Clearance through the enzyme reached zero at some point.")
    return out


def _turnover(
    setup: InteractionSetup, enz: Enzyme, perp: Perpetration, grid_h: np.ndarray
) -> tuple[pint.Quantity, Exposure, EnzymeActivity]:
    grid = quantity_array(grid_h, "h", Dimension.TIME)
    exposure = perpetrator_exposure(setup.perpetrator, grid)
    try:
        act = enzyme_activity(enz, [(exposure, perp)], grid, TURNOVER_SOLVER)
    except (ValueError, ArithmeticError) as e:
        raise HTTPException(422, f"enzyme turnover: {e}") from e
    return grid, exposure, act


def _window(
    setup: InteractionSetup,
    enz: Enzyme,
    perp: Perpetration,
    perp_h: np.ndarray,
    victim_h: np.ndarray,
) -> tuple[float, float]:
    """End of the run (h) and the share of exposure it captures for a slow patient.

    A strong inhibitor slows the victim's elimination many times, so a fixed window after the
    last dose cuts off much of its exposure and understates the AUC ratio (found 2026-12-11:
    a 24 h window gave a median ratio of 4.4 where the full exposure gives about 6). The window
    is grown, with the interaction applied, until it holds AUC_CAPTURE of the exposure of a
    patient at the 5th-percentile clearance, up to MAX_OBSERVE_H after the last dose.
    """
    req = setup.pbpk_req
    last = float(victim_h[-1])
    longest = max(last + MAX_OBSERVE_H, float(perp_h[-1]))
    grid_h = _grid(perp_h, victim_h, longest)
    _, _, act = _turnover(setup, enz, perp, grid_h)
    fm = float(setup.enzyme.fm.to("").magnitude)
    factor = fm * np.asarray(act.activity.to("").magnitude) + (1 - fm)
    hic = req.drug.hepatic_intrinsic_clearance
    slow = LogNormal(median=hic.median, cv=hic.cv).from_uniform(np.array([SLOW_QUANTILE]))[0]
    base = _PbpkBuilder(req.model_dump_json(), _body_json(setup.body))
    builder = _ModulatedBuilder(
        base, float(victim_h[0]), tuple(float(x) for x in grid_h), tuple(float(x) for x in factor)
    )
    model, reg, mod = builder({"cl_int": slow})  # type: ignore[misc]
    res = simulate(model, reg, quantity_array(grid_h, "h"), DEMO_SOLVER, modulation=mod)
    c = res.concentrations[VENOUS].to("mg/L").magnitude
    venous = next(x.volume for x in model.compartments if x.name == VENOUS)
    # The solver's absolute tolerance (mg) spread over the venous pool: below this a
    # concentration is round-off, whatever its sign (M-23, A-0033).
    noise = DEMO_SOLVER.atol / float(venous.to("L").magnitude)
    keep = grid_h >= victim_h[0]
    t, c = grid_h[keep], c[keep]
    cum, total = exposure_with_tail(t, c, noise)
    captured = float(cum[-1] / total) if np.isfinite(total) and total > 0 else 0.0
    reach = t[np.flatnonzero(cum >= AUC_CAPTURE * total)] if np.isfinite(total) else np.array([])
    end = float(np.ceil(reach[0])) if reach.size else longest
    end = min(max(end, last + MIN_OBSERVE_H, float(perp_h[-1])), longest)
    return end, captured


def exposure_with_tail(t: Vec, c: Vec, noise: float) -> tuple[Vec, float]:  # units-ok: h, mg/L
    """Cumulative trapezoid AUC of ``c`` (mg/L) on ``t`` (h), and the total with the tail.

    After the window: nothing when the last value is at or below the solver's noise floor
    (round-off sits on either side of zero, so its sign means nothing); a log-linear tail
    C_last · Δt / ln(C_prev / C_last) while the curve is still falling; unknown (infinite)
    if it is above the noise floor and not falling (A-0033).
    """
    cum = np.concatenate([[0.0], np.cumsum(np.diff(t) * (c[1:] + c[:-1]) / 2)])
    if c[-1] <= noise:
        tail = 0.0
    elif c[-2] > c[-1]:
        tail = float(c[-1] * (t[-1] - t[-2]) / np.log(c[-2] / c[-1]))
    else:
        tail = float(np.inf)
    return cum, float(cum[-1] + tail)


def run_interaction(setup: InteractionSetup) -> InteractionRun:
    """Simulate the victim with and without the perpetrator. Raises HTTPException on bad input."""
    fm = float(setup.enzyme.fm.to("").magnitude)
    if not 0 < fm <= 1:
        raise HTTPException(422, "fm must be above 0 and at most 1")
    start = float(setup.victim_start.to("h").magnitude)
    if start < 0:
        raise HTTPException(422, "the first dose of the victim drug cannot be before time 0")
    try:
        enz = Enzyme(name=setup.enzyme.name, kdeg=setup.enzyme.kdeg)
        perp = setup.perpetrator.perpetration(enz.name)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    req = setup.pbpk_req
    perp_h = _dose_times(setup.perpetrator.number_of_doses, setup.perpetrator.interval)
    victim_h = start + _dose_times(req.number_of_doses, req.interval)
    end, captured = _window(setup, enz, perp, perp_h, victim_h)
    grid_h = _grid(perp_h, victim_h, end)
    grid, exposure, act = _turnover(setup, enz, perp, grid_h)
    a = np.asarray(act.activity.to("").magnitude, dtype=np.float64)
    factor = fm * a + (1 - fm)
    without, with_ = _simulate_pair(setup, grid_h, factor)
    bp = float(req.drug.blood_plasma_ratio.to("").magnitude)
    c0 = without.concentrations[VENOUS].to("mg/L").magnitude / bp
    c1 = with_.concentrations[VENOUS].to("mg/L").magnitude / bp
    ratio = _auc_from(c1, grid_h, start) / _auc_from(c0, grid_h, start)
    peak = quantity(float(exposure.on(grid_h).max()), "mg/L", Dimension.MASS_CONCENTRATION)
    return InteractionRun(
        grid=grid,
        victim_start=quantity(start, "h", Dimension.TIME),
        end=quantity(end, "h", Dimension.TIME),
        without=without,
        with_=with_,
        exposure=exposure,
        activity=act,
        auc_ratio=quantity_array(ratio, "dimensionless", Dimension.DIMENSIONLESS),
        static=_static_check(setup, enz=enz, perp=perp, peak=peak),
        warnings=_warnings(grid_h, a, factor, start)
        + (
            []
            if captured >= AUC_CAPTURE
            else [
                f"Even {MAX_OBSERVE_H} h after the last dose the window holds only "
                f"{captured:.0%} of the exposure in the slowest 5% of simulated patients: the "
                "AUC ratio understates the full effect."
            ]
        ),
    )


def static_activity(enz: Enzyme, perp: Perpetration, i_u: pint.Quantity) -> pint.Quantity:
    """a = A · B · C at constant [I]u, from the closed forms of vp_ddi.mechanisms (d = 1)."""
    one = quantity(1, "dimensionless", Dimension.DIMENSIONLESS)
    a = reversible_fraction(i_u, perp.ki) if perp.ki is not None else one
    b = (
        tdi_fraction(i_u, perp.kinact, perp.ki_inact, enz.kdeg)
        if perp.kinact is not None and perp.ki_inact is not None
        else one
    )
    c = (
        induction_fold(i_u, perp.emax, perp.ec50, one)
        if perp.emax is not None and perp.ec50 is not None
        else one
    )
    return (a * b * c).to("dimensionless")


def _static_check(
    setup: InteractionSetup, *, enz: Enzyme, perp: Perpetration, peak: pint.Quantity
) -> StaticCheck:
    phys = _physiology(_body_json(setup.body), setup.pbpk_req.gfr)
    cl_int = setup.pbpk_req.drug.hepatic_intrinsic_clearance.median
    fm = setup.enzyme.fm.to("dimensionless")
    cl0 = plasma_clearance(setup.drug, phys, cl_int).to("L/h").magnitude[0]
    a_ss = static_activity(enz, perp, peak)
    cl1 = plasma_clearance(setup.drug, phys, cl_int * (fm * a_ss + 1 - fm)).to("L/h").magnitude[0]
    inhibits = perp.ki is not None or perp.kinact is not None
    induces = perp.emax is not None
    return StaticCheck(
        peak_unbound_ug_l=float(peak.to(_UG).magnitude),
        activity_at_peak=float(a_ss.magnitude),
        ratio_at_peak=float(cl0 / cl1),
        same_direction=not (inhibits and induces),
        formula=(
            "a = A x B x C at constant [I]u: A = 1 / (1 + [I]u / Ki), B = kdeg / (kdeg + "
            "kinact x [I]u / (KI + [I]u)), C = 1 + Emax x [I]u / (EC50 + [I]u). Ratio = "
            "CL(CL_int) / CL(CL_int x (fm x a + 1 - fm)), well-stirred liver, median CL_int"
        ),
        note=(
            "Static model with the other medicine held at its highest unbound concentration "
            "and the enzyme at steady state: the screening worst case (ICH M12 notes the static "
            "model can overpredict). When every mechanism pushes the same way, the dynamic "
            "answer should lie between 1 (no interaction) and this value. With an inhibitor "
            "that also induces, it can fall outside. For an IV victim the ratio uses the "
            "well-stirred liver, not the oral AUC formula of ICH M12."
        ),
    )
