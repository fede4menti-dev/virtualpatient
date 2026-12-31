"""Interactions screen (Phase 2): other medicines change the victim's clearance over time.

The victim is a sourced drug model (midazolam IV, draft records) on the sourced reference body,
exactly as on the doctor screen. The other medicines and every interaction constant are TYPED
by the user: no perpetrator, Ki, kinact, KI, Emax, EC50, kdeg or fm is in the knowledge base
yet, so every result is grade D and says so.

Up to MAX_OTHER other medicines act on up to MAX_ENZYMES enzymes. Each medicine is one
compartment with first-order absorption, described by apparent oral clearance CL/F, apparent
volume V/F and ka (the usual published PopPK summary), with its own first-dose time on the
shared clock. The concentration at the enzyme is its unbound PLASMA concentration fu · C
(A-0032): a stand-in for the unbound liver concentration, which a one-compartment summary
cannot give. The other medicines do not change each other's levels, and the victim does not
change theirs (A-0042).

For each enzyme e, every medicine acting on it enters the turnover of vp_ddi.dynamic (their
reversible terms, inactivation rates and induction effects add, A-0031), giving a_e(t). The
victim's hepatic CL_int is scaled by f(t) = Σ_e fm_e · a_e(t) + (1 - Σ_e fm_e). Each simulated
patient is run without the other medicines, with all of them together, and (when there are
several) with each one alone, using the same sampled CL_int, so every AUC ratio is paired per
patient. With one medicine and one enzyme this is exactly the earlier single-pair run (tested
against stored results).

Static cross-check (SPEC §8.3): the same mechanisms with every medicine held at its highest
unbound concentration at once, the enzymes at steady state, and the well-stirred liver for an
IV victim: ratio = CL(CL_int) / CL(CL_int · f). When all mechanisms act the same way, the
dynamic ratio lies between 1 and this value (tested).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Annotated, Self

import numpy as np
import pint
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator

from vp_api import messages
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
from vp_ddi import (
    Enzyme,
    EnzymeActivity,
    Exposure,
    Perpetration,
    enzyme_activity,
    hepatic_modulation,
)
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
from vp_reporting import display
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
# How close to baseline counts as recovered. The same 2%: an enzyme within 2% of its
# uninhibited activity is doing its job again, and a ratio built on it is about 1.
RECOVERED_SHARE = STEADY_SHARE
# A screening figure only contradicts a ratio of 1 if it is plainly an interaction itself.
# Below this the two agree and there is nothing to explain.
NOTABLE_RATIO = 1.25  # literal-ok: when a screening figure is worth explaining, not clinical
MIN_OBSERVE_H = (
    24  # literal-ok: shortest window after the victim's last dose (as the doctor screen)
)
MAX_OBSERVE_H = 336  # literal-ok: longest window searched after the victim's last dose (14 days)
AUC_CAPTURE = 0.99  # literal-ok: share of the slowest patients' exposure the window must hold
SLOW_QUANTILE = 0.05  # literal-ok: size the window on the 5th-percentile (slowest) clearance
_UG = "ug/L"
MAX_OTHER = 4  # literal-ok: other medicines per run (each adds one paired Monte Carlo run)
PERCENT = 100  # literal-ok: fraction to percent, for messages that speak the screen's units
MAX_ENZYMES = 4  # literal-ok: enzymes per run (CYP3A, 2C9, 2C19, 2D6 is the usual screening set)


class EffectInput(BaseModel):
    """What one other medicine does to one enzyme. Give at least one mechanism."""

    model_config = ConfigDict(extra="forbid")

    enzyme: str = Field(min_length=1, max_length=40)
    ki: MassConcentration | None = None
    kinact: Rate | None = None
    ki_inact: MassConcentration | None = None
    emax: Dimensionless | None = None
    ec50: MassConcentration | None = None

    def perpetration(self) -> Perpetration:
        return Perpetration(
            enzyme=self.enzyme,
            ki=self.ki,
            kinact=self.kinact,
            ki_inact=self.ki_inact,
            emax=self.emax,
            ec50=self.ec50,
        )


class OtherMedicine(BaseModel):
    """Another medicine: a one-compartment oral PopPK summary, its schedule and its effects."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=80)
    start: Time
    """First dose, on the shared clock (time 0 is the earliest first dose of any medicine)."""
    dose: Mass
    number_of_doses: Annotated[int, Field(ge=1, le=MAX_DOSES)]
    interval: Time | None = None
    clearance_over_f: VolumetricFlow
    volume_over_f: Volume
    absorption_rate: Rate
    fu: Dimensionless
    effects: Annotated[list[EffectInput], Field(min_length=1, max_length=MAX_ENZYMES)]

    @model_validator(mode="after")
    def _check(self) -> Self:
        who = f"{self.name}:"
        if self.number_of_doses > 1 and self.interval is None:
            raise ValueError(f"{who} give the time between doses")
        if self.number_of_doses == 1 and self.interval is not None:
            raise ValueError(f"{who} a single dose has no interval")
        for name, v in (
            ("dose", self.dose),
            ("CL/F", self.clearance_over_f),
            ("V/F", self.volume_over_f),
            ("ka", self.absorption_rate),
        ):
            if v.magnitude <= 0:
                raise ValueError(f"{who} {name} must be greater than zero")
        if self.interval is not None and self.interval.magnitude <= 0:
            raise ValueError(f"{who} the dosing interval must be positive")
        if self.start.magnitude < 0:
            raise ValueError(f"{who} the first dose cannot be before time 0")
        fu = float(self.fu.to("").magnitude)
        if not 0 < fu <= 1:
            raise ValueError(f"{who} fu must be above 0 and at most 1")
        names = [e.enzyme.casefold() for e in self.effects]
        if len(set(names)) != len(names):
            raise ValueError(
                f"{who} each enzyme can be listed once; put all its mechanisms together"
            )
        return self

    def dose_times_h(self) -> np.ndarray:  # units-ok: hours, named in the method
        """Dose times on the shared clock, in hours."""
        return float(self.start.to("h").magnitude) + _dose_times(
            self.number_of_doses, self.interval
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
    activity_at_peak: dict[str, float]  # units-ok: dimensionless per enzyme on the JSON wire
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
    together: MonteCarloResult
    exposures: list[Exposure]
    """One per other medicine, in request order."""
    activities: list[EnzymeActivity]
    """One per enzyme, with every medicine acting at once."""
    auc_ratio: pint.Quantity
    """All medicines together: one paired ratio per simulated patient (dimensionless)."""
    alone: list[pint.Quantity]
    """Each medicine on its own: one paired ratio per simulated patient, in request order."""
    static: StaticCheck
    static_alone: list[float]  # units-ok: dimensionless static ratio per medicine
    peaks: list[pint.Quantity]
    """Highest unbound concentration of each medicine over the run."""
    warnings: list[str]


def _dose_times(n: int, interval: pint.Quantity | None) -> np.ndarray:
    tau = 0.0 if interval is None else float(interval.to("h").magnitude)
    return tau * np.arange(n)


def _grid(others_h: np.ndarray, victim_h: np.ndarray, end: float) -> np.ndarray:
    step = end / (OUTPUT_POINTS - 1)
    doses = np.concatenate([others_h, victim_h])
    early = (doses[:, None] + np.geomspace(EARLY_START_H, step, EARLY_POINTS)[None, :]).ravel()
    pre = victim_h[victim_h > 0] - EARLY_START_H
    pts = np.concatenate([np.linspace(0.0, end, OUTPUT_POINTS), doses, early, pre])
    return np.unique(pts[(pts >= 0) & (pts <= end)])


def medicine_exposure(m: OtherMedicine, grid: pint.Quantity) -> Exposure:
    """Unbound plasma concentration of an other medicine, fu · C(t), on ``grid`` (A-0032)."""
    model = LinearPKModel(
        compartments=(Compartment(name="central", volume=m.volume_over_f),),
        eliminations=(Elimination(compartment="central", clearance=m.clearance_over_f),),
        depots=(Depot(name="gut", target="central", ka=m.absorption_rate),),
    )
    one = quantity(1, "dimensionless")
    reg = Regimen(
        doses=tuple(
            DepotDose(time=quantity(float(t), "h"), amount=m.dose, depot="gut", bioavailability=one)
            for t in m.dose_times_h()
        )
    )
    res = simulate(model, reg, grid, DEMO_SOLVER)
    amount = (res.concentrations["central"] * m.volume_over_f).to("mg").magnitude
    noise = DEMO_SOLVER.atol  # the solver's absolute tolerance, in mg (A-0032)
    if np.any(amount < -noise):
        raise HTTPException(422, f"{m.name}: concentration went below zero beyond solver noise")
    # Round-off at or below the solver's own tolerance is reported as zero, not hidden: the
    # tolerance is stated in A-0032 and a larger negative value is refused above.
    amount = np.where(amount < 0, 0.0, amount)
    c = quantity_array(amount, "mg", Dimension.MASS) / m.volume_over_f * m.fu
    return Exposure(times=res.times, unbound=c.to("mg/L"))


def _auc_from(conc: np.ndarray, grid_h: np.ndarray, start: float) -> np.ndarray:
    keep = grid_h >= start
    return np.asarray(np.trapezoid(conc[:, keep], grid_h[keep], axis=1))


@dataclass(frozen=True)
class InteractionSetup:
    pbpk_req: PbpkRequest
    body: ReferenceBody
    drug: DrugModel
    medicines: tuple[OtherMedicine, ...]
    enzymes: tuple[EnzymeInput, ...]
    victim_start: pint.Quantity


@dataclass(frozen=True)
class _Plan:
    """Checked inputs: engine objects per enzyme and what each medicine does to it."""

    enzymes: tuple[Enzyme, ...]
    fm: dict[str, pint.Quantity]
    acting: tuple[tuple[tuple[int, Perpetration], ...], ...]
    """Per enzyme (request order): (medicine index, its perpetration) for each medicine on it."""


def _pct(fraction: float) -> str:
    """A fraction as the screen writes it: 1.3 -> "130%"."""
    return f"{display.number(fraction * PERCENT)}%"


def _plan(setup: InteractionSetup) -> _Plan:
    """Refuse what the run cannot represent, with a reason the user can act on (422)."""
    names = [e.name.casefold() for e in setup.enzymes]
    if len(set(names)) != len(names):
        raise HTTPException(422, "each enzyme can be listed once")
    fms = [float(e.fm.to("").magnitude) for e in setup.enzymes]
    # The screen labels these boxes in percent, so the refusal is written in percent too: a
    # message quoting 1.3 when the reader typed 70 and 60 names a number that is nowhere on
    # their screen (docs/FAULT_LIST.md F-059).
    if any(not 0 < f <= 1 for f in fms):
        raise HTTPException(
            422,
            "the share of liver clearance through each enzyme must be above 0% and at most 100%",
        )
    if sum(fms) > 1:
        raise HTTPException(
            422,
            f"the shares through the enzymes add up to {_pct(sum(fms))}: together they cannot "
            "be more than 100%, which is all of the victim's liver clearance",
        )
    meds = [m.name.casefold() for m in setup.medicines]
    if len(set(meds)) != len(meds):
        raise HTTPException(422, "give each other medicine a different name")
    if setup.drug.name.casefold() in meds:
        raise HTTPException(422, f"{setup.drug.name} is the victim drug, not another medicine")
    start = float(setup.victim_start.to("h").magnitude)
    if start < 0:
        raise HTTPException(422, "the first dose of the victim drug cannot be before time 0")
    first = min([start, *(float(m.start.to("h").magnitude) for m in setup.medicines)])
    if first != 0:
        raise HTTPException(
            422,
            "time 0 is the first dose of the regimen: the earliest first dose (of any "
            f"medicine) must be at 0 h, not {first:g} h",
        )
    by_name = {e.name.casefold(): e for e in setup.enzymes}
    for m in setup.medicines:
        unknown = [x.enzyme for x in m.effects if x.enzyme.casefold() not in by_name]
        if unknown:
            raise HTTPException(
                422, f"{m.name} acts on {', '.join(unknown)}, which is not in the enzyme list"
            )
    try:
        enzymes = tuple(Enzyme(name=e.name, kdeg=e.kdeg) for e in setup.enzymes)
        acting = tuple(
            tuple(
                (j, x.perpetration().model_copy(update={"enzyme": e.name}))
                for j, m in enumerate(setup.medicines)
                for x in m.effects
                if x.enzyme.casefold() == e.name.casefold()
            )
            for e in setup.enzymes
        )
    except ValueError as err:
        raise HTTPException(422, str(err)) from err
    idle = [e.name for e, a in zip(setup.enzymes, acting, strict=True) if not a]
    if idle:
        raise HTTPException(
            422, f"no other medicine acts on {', '.join(idle)}: remove it or add an effect"
        )
    return _Plan(
        enzymes=enzymes,
        fm={e.name: e.fm for e in setup.enzymes},
        acting=acting,
    )


def _exposures(setup: InteractionSetup, grid_h: np.ndarray) -> list[Exposure]:
    grid = quantity_array(grid_h, "h", Dimension.TIME)
    return [medicine_exposure(m, grid) for m in setup.medicines]


def _activities(
    plan: _Plan, exposures: Sequence[Exposure], include: frozenset[int], grid_h: np.ndarray
) -> list[EnzymeActivity]:
    """Each enzyme's activity with only the medicines in ``include`` acting (A-0031)."""
    grid = quantity_array(grid_h, "h", Dimension.TIME)
    try:
        return [
            enzyme_activity(
                enz,
                [(exposures[j], perp) for j, perp in acting if j in include],
                grid,
                TURNOVER_SOLVER,
            )
            for enz, acting in zip(plan.enzymes, plan.acting, strict=True)
        ]
    except (ValueError, ArithmeticError) as e:
        raise HTTPException(422, f"enzyme turnover: {e}") from e


def _factor(plan: _Plan, activities: Sequence[EnzymeActivity]) -> np.ndarray:
    """f(t) = Σ fm_e · a_e(t) + (1 - Σ fm_e), the victim's liver clearance factor."""
    mod = hepatic_modulation(activities, plan.fm)
    return np.asarray(mod.factors[LIVER].to("").magnitude, dtype=np.float64)


def _subsets(n: int) -> list[frozenset[int]]:
    """All medicines together first, then each one alone (only when there are several)."""
    together = frozenset(range(n))
    return [together] if n == 1 else [together, *(frozenset({j}) for j in range(n))]


def _simulate(
    setup: InteractionSetup, grid_h: np.ndarray, factors: Sequence[np.ndarray]
) -> tuple[MonteCarloResult, list[MonteCarloResult]]:
    """Without any other medicine, then once per factor, all on the same sampled patients."""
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
        with_ = [
            simulate_samples(
                _ModulatedBuilder(base, start, gt, tuple(float(x) for x in f)),
                without.parameters,
                grid,
                DEMO_SOLVER,
                seed=req.seed,
                workers=DEMO_WORKERS,
            )
            for f in factors
        ]
    except (ArithmeticError, ValueError) as e:
        raise HTTPException(422, messages.plain(f"simulation failed: {e}")) from e
    return without, with_


GUT_WALL_UNDERPREDICTION = (
    "The victim's dose is by mouth and an enzyme is being inhibited. If that enzyme also sits "
    "in the gut wall, as CYP3A4 does, the real interaction is larger than this: inhibiting it "
    "lets more of each oral dose through the gut, and this model holds that fraction fixed "
    "(A-0053)."
)


def _recovered(
    grid_h: np.ndarray,
    activities: Sequence[EnzymeActivity],
    start: float,
    last_other_h: float,
    static_ratio: float,
) -> str | None:
    """Why the simulated ratio and the screening figure beside it disagree, when they do.

    They can both be right about different moments. The screening figure is the worst case at
    the perpetrator's highest unbound level; the simulated ratio is what happens at the dose
    the reader actually asked about. Put the victim's dose long enough after the perpetrator's
    last one and the enzyme is back to baseline, so the ratio is 1.00 while the figure beside
    it still reads sevenfold, with nothing to say they are describing moments 5,000 hours
    apart (docs/FAULT_LIST.md F-223).

    Silent unless every enzyme is within ``RECOVERED_SHARE`` of baseline at the victim's dose
    AND the screening figure is itself plainly an interaction: otherwise there is no
    contradiction on screen to explain.
    """
    if start <= last_other_h or static_ratio < NOTABLE_RATIO:
        return None
    i0 = int(np.flatnonzero(grid_h <= start)[-1])
    at_dose = [
        float(np.asarray(a.activity.to("").magnitude, dtype=np.float64)[i0]) for a in activities
    ]
    if any(abs(1.0 - x) > RECOVERED_SHARE for x in at_dose):
        return None
    gap = start - last_other_h
    which = "The enzyme is" if len(activities) == 1 else "The enzymes are"
    return (
        f"{which} back to normal by the time the victim drug is given: its first dose is "
        f"{gap:,.0f} h after the last dose of the other medicine, which is long enough for "
        f"the activity to return to baseline, so the simulated ratio is about 1. The "
        f"screening cross-check below reads {static_ratio:,.2f} because it is the worst case "
        f"at the other medicine's highest level, and that moment has passed. Move the "
        f"victim's first dose closer to see the interaction itself."
    )


def _warnings(
    grid_h: np.ndarray,
    activities: Sequence[EnzymeActivity],
    factor: np.ndarray,
    start: float,
    oral_inhibited: bool,
) -> list[str]:
    """``oral_inhibited``: the victim is dosed by mouth and at least one enzyme is inhibited.

    Which enzymes sit in the gut wall is not on record, and the enzyme name here is typed by
    the reader, so the warning says "if that enzyme also sits in the gut wall" rather than
    claiming to know. It is raised for inhibition only: induction of a gut enzyme pushes an
    oral dose the other way, so the same words would be false.
    """
    out: list[str] = []
    if oral_inhibited:
        out.append(GUT_WALL_UNDERPREDICTION)
    if start > 0:
        i0 = int(np.flatnonzero(grid_h <= start)[-1])
        j = int(np.flatnonzero(grid_h <= max(start - 1, 0))[-1])
        for act in activities:
            a = np.asarray(act.activity.to("").magnitude, dtype=np.float64)
            if abs(a[i0] - a[j]) > STEADY_SHARE * a[i0]:
                which = "The enzyme" if len(activities) == 1 else f"{act.enzyme}"
                out.append(
                    f"{which} was still changing when the victim drug started (more than 2% "
                    "in the last hour): the result depends strongly on the timing you entered."
                )
    if np.any(factor <= 0):
        out.append("Clearance through the enzymes reached zero at some point.")
    return out


@dataclass(frozen=True)
class _LongRun:
    """The longest window searched, with every medicine's exposure on it (computed once)."""

    grid_h: np.ndarray
    exposures: list[Exposure]
    others_h: np.ndarray
    """Every dose time of every other medicine, in hours."""


def _window(
    setup: InteractionSetup,
    plan: _Plan,
    include: frozenset[int],
    long_run: _LongRun,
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
    grid_h, exposures, others_h = long_run.grid_h, long_run.exposures, long_run.others_h
    longest = float(grid_h[-1])
    factor = _factor(plan, _activities(plan, exposures, include, grid_h))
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
    end = min(max(end, last + MIN_OBSERVE_H, float(others_h.max())), longest)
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
    """Simulate the victim without, with all, and with each other medicine. 422 on bad input."""
    plan = _plan(setup)
    req = setup.pbpk_req
    start = float(setup.victim_start.to("h").magnitude)
    others_h = np.concatenate([m.dose_times_h() for m in setup.medicines])
    victim_h = start + _dose_times(req.number_of_doses, req.interval)
    subsets = _subsets(len(setup.medicines))
    long_h = _grid(others_h, victim_h, max(float(victim_h[-1]) + MAX_OBSERVE_H, others_h.max()))
    long_run = _LongRun(long_h, _exposures(setup, long_h), others_h)
    windows = [_window(setup, plan, inc, long_run, victim_h) for inc in subsets]
    end = max(w[0] for w in windows)
    captured = min(w[1] for w in windows)
    grid_h = _grid(others_h, victim_h, end)
    exposures = _exposures(setup, grid_h)
    acts = [_activities(plan, exposures, inc, grid_h) for inc in subsets]
    factors = [_factor(plan, a) for a in acts]
    without, with_ = _simulate(setup, grid_h, factors)
    bp = float(req.drug.blood_plasma_ratio.to("").magnitude)
    c0 = without.concentrations[VENOUS].to("mg/L").magnitude / bp
    auc0 = _auc_from(c0, grid_h, start)
    ratios = [
        _auc_from(w.concentrations[VENOUS].to("mg/L").magnitude / bp, grid_h, start) / auc0
        for w in with_
    ]
    peaks = [
        quantity(float(e.on(grid_h).max()), "mg/L", Dimension.MASS_CONCENTRATION) for e in exposures
    ]
    dl = "dimensionless"
    static = _static_check(setup, plan, peaks, subsets[0])
    alone = ratios if len(subsets) == 1 else ratios[1:]
    static_alone = (
        [static.ratio_at_peak]
        if len(subsets) == 1
        else [_static_check(setup, plan, peaks, inc).ratio_at_peak for inc in subsets[1:]]
    )
    # First in the list when it applies, because it explains the headline figure itself.
    recovered = _recovered(grid_h, acts[0], start, float(others_h.max()), static.ratio_at_peak)
    return InteractionRun(
        grid=quantity_array(grid_h, "h", Dimension.TIME),
        victim_start=quantity(start, "h", Dimension.TIME),
        end=quantity(end, "h", Dimension.TIME),
        without=without,
        together=with_[0],
        exposures=exposures,
        activities=acts[0],
        auc_ratio=quantity_array(ratios[0], dl, Dimension.DIMENSIONLESS),
        alone=[quantity_array(r, dl, Dimension.DIMENSIONLESS) for r in alone],
        static=static,
        static_alone=static_alone,
        peaks=peaks,
        warnings=([recovered] if recovered is not None else [])
        + _warnings(
            grid_h,
            acts[0],
            factors[0],
            start,
            oral_inhibited=setup.pbpk_req.route == "oral"
            and any(
                p.ki is not None or p.kinact is not None
                for acting in plan.acting
                for _, p in acting
            ),
        )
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


def static_activity(
    enz: Enzyme, acting: Sequence[tuple[Perpetration, pint.Quantity]]
) -> pint.Quantity:
    """a = A · B · C with every medicine held at its unbound peak at once (d = 1).

    The sums are those of the dynamic model (A-0031):
        A = 1 / (1 + Σ [I]j / Ki,j)
        B = kdeg / (kdeg + Σ kinact,j · [I]j / (KI,j + [I]j))
        C = 1 + Σ Emax,j · [I]j / (EC50,j + [I]j)
    With one medicine these are the closed forms of vp_ddi.mechanisms (tested).
    """
    one = quantity(1, "dimensionless", Dimension.DIMENSIONLESS)
    inv = quantity(0, "dimensionless", Dimension.DIMENSIONLESS)
    lam = enz.kdeg * 0
    ind = quantity(0, "dimensionless", Dimension.DIMENSIONLESS)
    for perp, i_u in acting:
        if perp.ki is not None:
            inv = inv + (i_u / perp.ki).to("dimensionless")
        if perp.kinact is not None and perp.ki_inact is not None:
            lam = lam + perp.kinact * (i_u / (perp.ki_inact + i_u)).to("dimensionless")
        if perp.emax is not None and perp.ec50 is not None:
            ind = ind + perp.emax * (i_u / (perp.ec50 + i_u)).to("dimensionless")
    a = one / (one + inv) * (enz.kdeg / (enz.kdeg + lam)) * (one + ind)
    return a.to("dimensionless")


_STATIC_MECHANISMS = (
    "Per enzyme, a = A x B x C with every medicine at its highest unbound level at once: "
    "A = 1 / (1 + sum of [I]u / Ki), B = kdeg / (kdeg + sum of kinact x [I]u / (KI + [I]u)), "
    "C = 1 + sum of Emax x [I]u / (EC50 + [I]u). "
)

_IV_RATIO = (
    "Ratio = CL(CL_int) / CL(CL_int x (sum of fm x a + 1 - sum of fm)), well-stirred liver, "
    "median CL_int: for a dose given into the blood the AUC ratio is the clearance ratio."
)

_ORAL_RATIO = (
    "Ratio = 1 / (sum of fm x a + 1 - sum of fm): for a dose given by mouth the AUC is "
    "F_gut x f_abs x Dose / (fu_b x CL_int), which depends on intrinsic clearance alone and "
    "not on liver blood flow, so the ratio is not the clearance ratio. It is the larger of "
    "the two, because the clearance ratio is held down by a blood flow that first pass "
    "cancels out."
)

_STATIC_NOTE = (
    "Static model with each medicine held at its highest unbound concentration, all at the "
    "same time, and the enzymes at steady state: the screening worst case (ICH M12 notes the "
    "static model can overpredict). When every mechanism pushes the same way, the dynamic "
    "answer should lie between 1 (no interaction) and this value. With an inhibitor and an "
    "inducer together, it can fall outside. "
)

_IV_STATIC_NOTE = (
    "This is the clearance ratio, which is the AUC ratio for a dose given into the blood."
)

_ORAL_STATIC_NOTE = (
    "This is the hepatic term of the oral AUC ratio. The gut wall is not in it: an inhibitor "
    "of an enzyme that also sits in the gut wall raises the fraction of an oral dose that "
    "escapes the gut, and this model holds that fraction fixed, so a real oral interaction "
    "with such a medicine can be larger than the figure shown here. Judge an oral dose on "
    "that footing (A-0053)."
)


def _static_check(
    setup: InteractionSetup,
    plan: _Plan,
    peaks: Sequence[pint.Quantity],
    include: frozenset[int],
) -> StaticCheck:
    phys = _physiology(_body_json(setup.body), setup.pbpk_req.gfr)
    cl_int = setup.pbpk_req.drug.hepatic_intrinsic_clearance.median
    cl0 = plasma_clearance(setup.drug, phys, cl_int).to("L/h").magnitude[0]
    f = quantity(1, "dimensionless", Dimension.DIMENSIONLESS)
    activity: dict[str, float] = {}
    for enz, acting in zip(plan.enzymes, plan.acting, strict=True):
        a_ss = static_activity(enz, [(p, peaks[j]) for j, p in acting if j in include])
        activity[enz.name] = float(a_ss.magnitude)
        fm = plan.fm[enz.name].to("dimensionless")
        f = f - fm + fm * a_ss
    cl1 = plasma_clearance(setup.drug, phys, cl_int * f).to("L/h").magnitude[0]
    used = [p for acting in plan.acting for j, p in acting if j in include]
    inhibits = any(p.ki is not None or p.kinact is not None for p in used)
    induces = any(p.emax is not None for p in used)
    oral = setup.pbpk_req.route == "oral"
    return StaticCheck(
        activity_at_peak=activity,
        ratio_at_peak=float(1.0 / f.magnitude if oral else cl0 / cl1),
        same_direction=not (inhibits and induces),
        formula=_STATIC_MECHANISMS + (_ORAL_RATIO if oral else _IV_RATIO),
        note=_STATIC_NOTE + (_ORAL_STATIC_NOTE if oral else _IV_STATIC_NOTE),
    )
