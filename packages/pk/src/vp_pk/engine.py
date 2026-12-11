"""Linear compartment PK engine (Phase 1 groundwork; SPEC §8.1 numerics).

Design:
* The system dA/dt = K·A + r(t) is linear with piecewise-constant input r. We integrate one
  segment at a time between dose events (bolus, infusion start/stop), so the solver never
  steps across a discontinuity.
* State = amounts in each compartment, each depot, plus cumulative amount eliminated.
* Mass balance (SPEC §8.1) is checked at every output time on every solve:
  dosed(t) = A_compartments + A_depots + A_eliminated + A_unabsorbed, relative error ≤ 1e-6.
  A violation raises; results are never "corrected".
* Output at a dose time is right-continuous: it includes a bolus given at that instant.
* Two propagators share all bookkeeping: a stiff ODE solver (production) and an exact
  matrix-exponential solution (reference for verification only).
"""

from collections.abc import Callable
from dataclasses import dataclass, replace

import numpy as np
import pint
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict
from scipy.integrate import solve_ivp
from scipy.linalg import expm

from vp_audit import SolverSettings
from vp_pk.model import LinearPKModel
from vp_pk.modulation import ClearanceModulation
from vp_pk.regimen import Bolus, DepotDose, Regimen
from vp_units import Dimension, check_quantity_array, quantity, quantity_array

SOLVER_UNITS = "mg_L_h"
"""Internal unit system: amounts in mg, volumes in L, time in h, flows in L/h."""

_M, _V, _T, _Q, _R = "mg", "L", "h", "L/h", "1/h"

MASS_BALANCE_RTOL = 1e-6  # literal-ok: SPEC §8.1 required mass-balance relative tolerance
REFINEMENT_FACTOR = 10  # literal-ok: tolerance tightening for the accuracy self-check
TINY_SEGMENT_ULPS = 64  # literal-ok: numerical guard (floating-point spacings), not clinical
"""Segments no wider than this many float spacings of max(|t1|, 1 h) are propagated with the
exact matrix exponential instead of the ODE solver. scipy's LSODA loops forever and Radau
returns NaN on segments narrower than about 1e-200 h (VALIDATION.md N-8). The exact path
introduces no approximation."""

Vec = NDArray[np.float64]


class MassBalanceError(ArithmeticError):
    """The solution does not conserve mass within SPEC §8.1 tolerance."""


class SimulationResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    times: pint.Quantity
    amounts: dict[str, pint.Quantity]
    concentrations: dict[str, pint.Quantity]
    eliminated: pint.Quantity
    unabsorbed: pint.Quantity
    dosed: pint.Quantity
    max_mass_balance_error: pint.Quantity
    numerical_error_estimate: pint.Quantity | None
    """Max |difference| from a re-solve at tolerances / REFINEMENT_FACTOR, relative to the
    largest amount of drug present in the body at any output time (VALIDATION.md N-10). None
    for the exact reference path. Mass balance alone cannot detect an inaccurate solve: stiff
    solvers conserve linear invariants even when the curve is wrong (VALIDATION.md N-5). An
    indicator, not a guaranteed bound (campaign 2026-12-10)."""
    exact_segments: int
    """How many integration segments were too narrow for the ODE solver and were propagated
    with the exact matrix exponential instead (TINY_SEGMENT_ULPS). Reported, never hidden."""
    method: str


@dataclass(frozen=True)
class _Mod:
    """Modulated elimination: K(t) = k + Σ f_c(t) · parts[c] (see vp_pk.modulation)."""

    t: Vec
    parts: tuple[Vec, ...]
    factors: tuple[Vec, ...]

    def k_at(self, k: Vec, t: float) -> Vec:
        out = k.copy()
        for part, f in zip(self.parts, self.factors, strict=True):
            out += float(np.interp(t, self.t, f)) * part
        return out


@dataclass(frozen=True)
class _System:
    k: Vec  # (n, n) rate matrix in 1/h (without modulated elimination terms)
    idx: dict[str, int]
    comp_names: tuple[str, ...]
    depot_names: tuple[str, ...]
    volumes: Vec
    n: int
    mod: _Mod | None = None


def _build(model: LinearPKModel, modulation: ClearanceModulation | None = None) -> _System:
    names = model.compartment_names + model.depot_names
    n = len(names) + 1  # + eliminated
    idx = {name: i for i, name in enumerate(names)}
    elim = n - 1
    vol = np.array([c.volume.to(_V).magnitude for c in model.compartments], dtype=np.float64)
    k = np.zeros((n, n), dtype=np.float64)
    modulated = set(modulation.factors) if modulation is not None else set()
    unknown = modulated - set(model.compartment_names)
    if unknown:
        raise ValueError(f"modulation names unknown compartments {sorted(unknown)}")
    parts = {c: np.zeros((n, n), dtype=np.float64) for c in modulated}

    def eliminate(source: str, rate: float) -> None:
        i = idx[source]
        m = parts.get(source, k)
        m[i, i] -= rate
        m[elim, i] += rate

    for e in model.eliminations:
        eliminate(e.compartment, e.clearance.to(_Q).magnitude / vol[idx[e.compartment]])
    for x in model.exchanges:
        a, b = idx[x.a], idx[x.b]
        q = x.flow.to(_Q).magnitude
        k[a, a] -= q / vol[a]
        k[b, a] += q / vol[a]
        k[b, b] -= q / vol[b]
        k[a, b] += q / vol[b]
    for f in model.flows:
        i = idx[f.source]
        rate = f.clearance.to(_Q).magnitude / (vol[i] * f.partition_value())
        if f.target is None:
            eliminate(f.source, rate)
            continue
        k[i, i] -= rate
        k[idx[f.target], i] += rate
    for d in model.depots:
        di, ti = idx[d.name], idx[d.target]
        ka = d.ka.to(_R).magnitude
        avail = d.availability_value()
        k[di, di] -= ka
        k[ti, di] += ka * avail
        k[elim, di] += ka - ka * avail
    mod = None
    if modulation is not None:
        empty = sorted(c for c, m in parts.items() if not np.any(m))
        if empty:
            raise ValueError(f"no elimination to modulate in compartments {empty}")
        names_sorted = sorted(parts)
        mod = _Mod(
            t=modulation.grid_hours(),
            parts=tuple(parts[c] for c in names_sorted),
            factors=tuple(modulation.factor_values(c) for c in names_sorted),
        )
    return _System(k, idx, model.compartment_names, model.depot_names, vol, n, mod)


@dataclass(frozen=True)
class _Segment:
    """Advance ``y0`` from ``t0`` to ``t1`` with constant input ``r``; report at ``t_eval``."""

    y0: Vec
    t0: float
    t1: float
    r: Vec
    t_eval: Vec


# Returns the states at seg.t_eval (columns) and the state at seg.t1.
Propagator = Callable[[_System, _Segment], tuple[Vec, Vec]]


def _is_tiny(seg: _Segment) -> bool:
    unit_time = 1.0  # literal-ok: 1 h, the float-spacing reference for TINY_SEGMENT_ULPS
    return seg.t1 - seg.t0 <= TINY_SEGMENT_ULPS * float(np.spacing(max(abs(seg.t1), unit_time)))


class _OdePropagator:
    """Stiff ODE solve per segment; counts segments handed to the exact path."""

    def __init__(self, settings: SolverSettings) -> None:
        self.settings = settings
        self.exact_segments = 0

    def __call__(self, sys: _System, seg: _Segment) -> tuple[Vec, Vec]:
        if _is_tiny(seg):
            self.exact_segments += 1
            if sys.mod is not None:
                # f is constant to float precision over a tiny segment: freeze it at t0
                sys = replace(sys, k=sys.mod.k_at(sys.k, seg.t0), mod=None)
            return _exact_propagator(sys, seg)
        return _ode_solve(self.settings, sys, seg)


def _ode_solve(settings: SolverSettings, sys: _System, seg: _Segment) -> tuple[Vec, Vec]:
    # scipy needs strictly increasing t_eval: solve at unique times, then map back
    # (repeated output times crashed the solver before; VALIDATION.md N-3).
    uniq, inverse = np.unique(seg.t_eval, return_inverse=True)
    mod = sys.mod

    def jac(t: float, _y: Vec) -> Vec:
        return sys.k if mod is None else mod.k_at(sys.k, t)

    sol = solve_ivp(
        lambda t, y: jac(t, y) @ y + seg.r,
        (seg.t0, seg.t1),
        seg.y0,
        method=settings.method.value,
        t_eval=np.append(uniq, seg.t1),
        rtol=settings.rtol,
        atol=settings.atol,
        # A callable, not the matrix: LSODA only accepts callables (VALIDATION.md N-4).
        jac=jac,
    )
    if not sol.success:
        raise ArithmeticError(f"ODE solver failed on [{seg.t0}, {seg.t1}] h: {sol.message}")
    y = np.asarray(sol.y, dtype=np.float64)
    return y[:, :-1][:, inverse], y[:, -1]


def _exact_propagator(sys: _System, seg: _Segment) -> tuple[Vec, Vec]:
    """Exact solution via the augmented matrix exponential [[K, r], [0, 0]]."""
    n = sys.n
    aug = np.zeros((n + 1, n + 1), dtype=np.float64)
    aug[:n, :n] = sys.k
    aug[:n, n] = seg.r

    def at(h: float) -> Vec:
        e = np.asarray(expm(aug * h), dtype=np.float64)
        out: Vec = e[:n, :n] @ seg.y0 + e[:n, n]
        return out

    cols = [at(float(t) - seg.t0) for t in seg.t_eval]
    ys: Vec = np.column_stack(cols) if cols else np.zeros((n, 0), dtype=np.float64)
    return ys, at(seg.t1 - seg.t0)


@dataclass
class _Doses:
    instant: list[tuple[float, int, float]]  # (time h, state index, mg into state)
    dosed_instant: list[tuple[float, float]]  # (time h, mg administered)
    unabsorbed: list[tuple[float, float]]  # (time h, mg never reaching a depot)
    infusions: list[tuple[float, float, int, float]]  # (start h, end h, index, mg/h)


def _collect(sys: _System, regimen: Regimen) -> _Doses:
    out = _Doses([], [], [], [])
    for d in regimen.doses:
        if isinstance(d, Bolus):
            if d.compartment not in sys.comp_names:
                raise ValueError(f"bolus into unknown compartment {d.compartment!r}")
            t, amt = d.time.to(_T).magnitude, d.amount.to(_M).magnitude
            out.instant.append((t, sys.idx[d.compartment], amt))
            out.dosed_instant.append((t, amt))
        elif isinstance(d, DepotDose):
            if d.depot not in sys.depot_names:
                raise ValueError(f"dose into unknown depot {d.depot!r}")
            t, amt = d.time.to(_T).magnitude, d.amount.to(_M).magnitude
            f = d.bioavailability.to("dimensionless").magnitude
            out.instant.append((t, sys.idx[d.depot], amt * f))
            out.unabsorbed.append((t, amt - amt * f))
            out.dosed_instant.append((t, amt))
        else:
            if d.compartment not in sys.comp_names:
                raise ValueError(f"infusion into unknown compartment {d.compartment!r}")
            start, dur = d.start.to(_T).magnitude, d.duration.to(_T).magnitude
            out.infusions.append(
                (start, start + dur, sys.idx[d.compartment], d.amount.to(_M).magnitude / dur)
            )
    return out


def _integrate(sys: _System, doses: _Doses, t_out: Vec, propagate: Propagator) -> Vec:
    horizon = float(t_out[-1])
    breaks = sorted(
        {0.0, horizon}
        | {t for t, _, _ in doses.instant if t <= horizon}
        | {s for s, _, _, _ in doses.infusions if s <= horizon}
        | {e for _, e, _, _ in doses.infusions if e <= horizon}
    )
    y = np.zeros(sys.n, dtype=np.float64)
    states = np.zeros((sys.n, t_out.size), dtype=np.float64)
    t_cur = breaks[0]
    for b in [*breaks[1:], None]:
        for td, i, amt in doses.instant:
            if td == t_cur:
                y[i] += amt
        if b is None:
            states[:, t_out == t_cur] = y[:, None]
            break
        r = np.zeros(sys.n, dtype=np.float64)
        for s, e, i, rate in doses.infusions:
            if s <= t_cur < e:
                r[i] += rate
        mask = (t_out >= t_cur) & (t_out < b)
        ys, y = propagate(sys, _Segment(y.copy(), t_cur, b, r, t_out[mask]))
        states[:, mask] = ys
        t_cur = b
    return states


def _mass_balance(states: Vec, doses: _Doses, t_out: Vec) -> tuple[Vec, Vec, float]:
    dosed = np.array(
        [
            sum(a for td, a in doses.dosed_instant if td <= t)
            + sum(rate * min(max(t - s, 0.0), e - s) for s, e, _, rate in doses.infusions)
            for t in t_out
        ],
        dtype=np.float64,
    )
    unabsorbed = np.array(
        [sum(a for td, a in doses.unabsorbed if td <= t) for t in t_out], dtype=np.float64
    )
    total = states.sum(axis=0) + unabsorbed
    err = np.abs(dosed - total)
    rel = np.where(dosed > 0, err / np.where(dosed > 0, dosed, 1.0), err)
    worst = float(rel.max())
    if worst > MASS_BALANCE_RTOL:
        i = int(rel.argmax())
        raise MassBalanceError(
            f"mass balance violated at t={t_out[i]} h: dosed {dosed[i]} mg, accounted "
            f"{total[i]} mg (relative error {worst:.3e} > {MASS_BALANCE_RTOL})"
        )
    return dosed, unabsorbed, worst


def _run(  # noqa: PLR0913
    model: LinearPKModel,
    regimen: Regimen,
    times: pint.Quantity,
    propagate: Propagator,
    method: str,
    *,
    modulation: ClearanceModulation | None = None,
) -> SimulationResult:
    sys = _build(model, modulation)
    t_out = check_quantity_array(times, Dimension.TIME).to(_T).magnitude.astype(np.float64)
    if t_out.size == 0 or np.any(t_out < 0) or np.any(np.diff(t_out) < 0):
        raise ValueError("output times must be non-empty, >= 0 and non-decreasing")
    if sys.mod is not None and t_out[-1] > sys.mod.t[-1]:
        raise ValueError(
            f"the modulation grid ends at {sys.mod.t[-1]} h, before the last output time "
            f"{t_out[-1]} h; the engine never extrapolates a modulation"
        )
    doses = _collect(sys, regimen)
    states = _integrate(sys, doses, t_out, propagate)
    dosed, unabsorbed, worst = _mass_balance(states, doses, t_out)
    amounts = {
        name: quantity_array(states[sys.idx[name]], _M, Dimension.MASS)
        for name in sys.comp_names + sys.depot_names
    }
    concs = {
        name: quantity_array(states[i] / sys.volumes[i], f"{_M}/{_V}", Dimension.MASS_CONCENTRATION)
        for i, name in enumerate(sys.comp_names)
    }
    return SimulationResult(
        times=quantity_array(t_out, _T, Dimension.TIME),
        amounts=amounts,
        concentrations=concs,
        eliminated=quantity_array(states[sys.n - 1], _M, Dimension.MASS),
        unabsorbed=quantity_array(unabsorbed, _M, Dimension.MASS),
        dosed=quantity_array(dosed, _M, Dimension.MASS),
        max_mass_balance_error=quantity(worst, "dimensionless", Dimension.DIMENSIONLESS),
        numerical_error_estimate=None,
        exact_segments=propagate.exact_segments if isinstance(propagate, _OdePropagator) else 0,
        method=method,
    )


def simulate(
    model: LinearPKModel,
    regimen: Regimen,
    times: pint.Quantity,
    settings: SolverSettings,
    *,
    modulation: ClearanceModulation | None = None,
) -> SimulationResult:
    """Production path: stiff ODE solver with the caller's explicit tolerances.

    Solves twice (second time with tolerances divided by REFINEMENT_FACTOR) and reports the
    difference as ``numerical_error_estimate``. Downstream grading decides what is acceptable;
    the engine never hides it. ``modulation`` scales elimination over time (vp_pk.modulation).
    """
    if settings.solver_units != SOLVER_UNITS:
        raise ValueError(
            f"settings.solver_units must be {SOLVER_UNITS!r} (atol is interpreted in mg), "
            f"got {settings.solver_units!r}"
        )
    coarse = _run(
        model,
        regimen,
        times,
        _OdePropagator(settings),
        settings.method.value,
        modulation=modulation,
    )
    fine_settings = settings.model_copy(
        update={
            "rtol": settings.rtol / REFINEMENT_FACTOR,
            "atol": settings.atol / REFINEMENT_FACTOR,
        }
    )
    fine = _run(
        model,
        regimen,
        times,
        _OdePropagator(fine_settings),
        settings.method.value,
        modulation=modulation,
    )
    # Normalise by the most drug ever present in the body (compartments + depots), not the
    # cumulative amount dosed: over a 28-day regimen the latter is ~35x larger and hid the
    # error (VALIDATION.md N-10).
    in_body = np.sum([amt.to(_M).magnitude for amt in coarse.amounts.values()], axis=0)
    scale = float(np.max(in_body))
    worst = 0.0
    for name, amt in coarse.amounts.items():
        d = np.abs(amt.to(_M).magnitude - fine.amounts[name].to(_M).magnitude)
        worst = max(worst, float(d.max()))
    estimate = worst / scale if scale > 0 else worst
    return coarse.model_copy(
        update={
            "numerical_error_estimate": quantity(estimate, "dimensionless", Dimension.DIMENSIONLESS)
        }
    )


def simulate_reference(
    model: LinearPKModel, regimen: Regimen, times: pint.Quantity
) -> SimulationResult:
    """Verification path: exact matrix-exponential solution. Not for clinical runs."""
    return _run(model, regimen, times, _exact_propagator, "matrix_exponential")
