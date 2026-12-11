"""Dynamic (time-varying) enzyme interactions coupled to the PBPK engine (SPEC §8.3).

The mechanism forms are those of :mod:`vp_ddi.mechanisms`; here the inhibitor and inducer
concentrations change over time and the enzyme amount follows its own turnover. For one
enzyme acted on by perpetrators j = 1..n, with [I]_j(t) the unbound concentration of
perpetrator j at the enzyme's site (E normalised to its baseline, E(0) = 1):

    reversible  A(t) = 1 / (1 + Σ_j [I]_j / Ki_j)
    turnover    dE/dt = kdeg · (1 + Σ_j Emax_j · [I]_j / (EC50_j + [I]_j))
                        - (kdeg + Σ_j kinact_j · [I]_j / (KI_j + [I]_j)) · E
    activity    a(t) = A(t) · E(t)

and the victim's hepatic intrinsic clearance through that enzyme is scaled by a(t):

    CL_int(t) = CL_int · [ Σ_e fm_e · a_e(t) + (1 - Σ_e fm_e) ]

At constant [I] and steady state, a = A · B · C with B = kdeg / (kdeg + λ) and C = 1 + Emax·[I]
/ (EC50 + [I]): the hepatic factor of the static model with d = 1 (vp_ddi.mechanisms;
ICH M12). The dynamic run therefore reproduces the static AUC ratio exactly in that limit
(tested), and departs from it when exposure changes over the dosing interval.

Assumptions (MODEL_ASSUMPTIONS.md A-0031 to A-0033): several reversible inhibitors of one
enzyme compete for the same site (their [I]/Ki add); inactivation rates and induction
effects add; induction acts on the enzyme synthesis rate; no calibration factor d is
applied in the dynamic run; the victim does not act back on the perpetrator. Gut-wall
metabolism is not modulated (the PBPK gut wall is a fixed F_g, A-0018), so oral victims with
gut-wall metabolism through the affected enzyme are not supported.

Every constant (Ki, KI, kinact, Emax, EC50, kdeg, fm) is passed in by the caller, who
resolves it from the Evidence KB. Concentrations must be mass concentrations (mg/L): a molar
constant needs an explicit molecular weight first (vp_units.mass_to_amount).
"""

from collections.abc import Mapping, Sequence
from typing import Self

import numpy as np
import pint
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, Field, model_validator
from scipy.integrate import solve_ivp

from vp_audit import SolverSettings
from vp_pk import ClearanceModulation, SimulationResult
from vp_pk.pbpk import LIVER, DrugDisposition
from vp_units import Dimension, check_quantity, check_quantity_array, quantity_array

Vec = NDArray[np.float64]
_C = "mg/L"
MIN_POINTS = 2  # literal-ok: linear interpolation needs two grid points


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)


def _conc(q: pint.Quantity, what: str) -> float:
    if q.check(Dimension.MOLAR_CONCENTRATION.value):
        raise ValueError(
            f"{what} is molar; convert it to a mass concentration with an explicit molecular "
            "weight first (vp_units.mass_to_amount)"
        )
    v = float(check_quantity(q, Dimension.MASS_CONCENTRATION).to(_C).magnitude)
    if v <= 0:
        raise ValueError(f"{what} must be greater than zero")
    return v


class Enzyme(_Frozen):
    """An enzyme pool with first-order turnover (degradation rate constant kdeg, from the KB)."""

    name: str = Field(min_length=1)
    kdeg: pint.Quantity

    @model_validator(mode="after")
    def _check(self) -> Self:
        if check_quantity(self.kdeg, Dimension.RATE).magnitude <= 0:
            raise ValueError(f"kdeg of {self.name} must be greater than zero")
        return self


class Perpetration(_Frozen):
    """What one perpetrator does to one enzyme. Each mechanism is optional; give at least one.

    Reversible: ``ki``. Time-dependent: ``kinact`` and ``ki_inact`` together. Induction:
    ``emax`` (maximal fold increase above baseline) and ``ec50`` together.
    """

    enzyme: str = Field(min_length=1)
    ki: pint.Quantity | None = None
    kinact: pint.Quantity | None = None
    ki_inact: pint.Quantity | None = None
    emax: pint.Quantity | None = None
    ec50: pint.Quantity | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if (self.kinact is None) != (self.ki_inact is None):
            raise ValueError("time-dependent inhibition needs both kinact and KI")
        if (self.emax is None) != (self.ec50 is None):
            raise ValueError("induction needs both Emax and EC50")
        if self.ki is None and self.kinact is None and self.emax is None:
            raise ValueError("give at least one mechanism (Ki, kinact and KI, or Emax and EC50)")
        if self.ki is not None:
            _conc(self.ki, "Ki")
        if self.kinact is not None and self.ki_inact is not None:
            if check_quantity(self.kinact, Dimension.RATE).magnitude < 0:
                raise ValueError("kinact cannot be negative")
            _conc(self.ki_inact, "KI")
        if self.emax is not None and self.ec50 is not None:
            if check_quantity(self.emax, Dimension.DIMENSIONLESS).to("").magnitude < 0:
                raise ValueError("Emax cannot be negative")
            _conc(self.ec50, "EC50")
        return self


class Exposure(_Frozen):
    """Unbound perpetrator concentration at the enzyme's site, tabulated over time.

    Linearly interpolated between grid points; the grid must cover the whole run.
    """

    times: pint.Quantity
    unbound: pint.Quantity

    @model_validator(mode="after")
    def _check(self) -> Self:
        t = np.asarray(check_quantity_array(self.times, Dimension.TIME).to("h").magnitude)
        c = np.asarray(
            check_quantity_array(self.unbound, Dimension.MASS_CONCENTRATION).to(_C).magnitude
        )
        if t.ndim != 1 or t.size < MIN_POINTS or t.shape != c.shape:
            raise ValueError("exposure needs one concentration per time and at least two times")
        if np.any(np.diff(t) <= 0):
            raise ValueError("exposure times must be strictly increasing")
        if np.any(c < 0):
            raise ValueError("unbound concentrations cannot be negative")
        return self

    def on(self, grid_h: Vec) -> Vec:  # units-ok: engine-internal mg/L on an hour grid
        t = np.asarray(self.times.to("h").magnitude, dtype=np.float64)
        if grid_h[0] < t[0] or grid_h[-1] > t[-1]:
            raise ValueError(
                f"the exposure covers {t[0]} to {t[-1]} h but the run needs {grid_h[0]} to "
                f"{grid_h[-1]} h; the engine never extrapolates an exposure"
            )
        return np.interp(grid_h, t, np.asarray(self.unbound.to(_C).magnitude, dtype=np.float64))


class EnzymeActivity(_Frozen):
    """Enzyme state over time, all dimensionless and relative to baseline."""

    enzyme: str
    times: pint.Quantity
    reversible: pint.Quantity
    """A(t): fraction of the enzyme's activity left by reversible inhibition."""
    amount: pint.Quantity
    """E(t)/E0: enzyme amount after inactivation and induction."""
    activity: pint.Quantity
    """a(t) = A(t) · E(t)/E0: what scales the victim's clearance through this enzyme."""


def enzyme_activity(
    enzyme: Enzyme,
    effects: Sequence[tuple[Exposure, Perpetration]],
    grid: pint.Quantity,
    solver: SolverSettings,
) -> EnzymeActivity:
    """Solve the turnover equation on ``grid`` (hours internally) for one enzyme.

    ``effects`` pairs each perpetrator's exposure with what it does to this enzyme. The ODE
    solver is limited to steps no longer than the largest grid spacing, so it cannot step
    over an exposure peak that the grid resolves.
    """
    g = np.asarray(check_quantity_array(grid, Dimension.TIME).to("h").magnitude, dtype=np.float64)
    if g.ndim != 1 or g.size < MIN_POINTS or g[0] != 0 or np.any(np.diff(g) <= 0):
        raise ValueError("grid must start at 0, be strictly increasing and have two points")
    wrong = [p.enzyme for _, p in effects if p.enzyme != enzyme.name]
    if wrong:
        raise ValueError(f"perpetration for {wrong} passed to enzyme {enzyme.name!r}")
    kd = float(enzyme.kdeg.to("1/h").magnitude)
    inv_ki = np.zeros_like(g)
    # (exposure times h, unbound mg/L, constant 1, constant 2), unit-converted once
    tdi: list[tuple[Vec, Vec, float, float]] = []
    ind: list[tuple[Vec, Vec, float, float]] = []
    for exp, p in effects:
        c = exp.on(g)
        tab = (
            np.asarray(exp.times.to("h").magnitude, dtype=np.float64),
            np.asarray(exp.unbound.to(_C).magnitude, dtype=np.float64),
        )
        if p.ki is not None:
            inv_ki += c / _conc(p.ki, "Ki")
        if p.kinact is not None and p.ki_inact is not None:
            tdi.append((*tab, float(p.kinact.to("1/h").magnitude), _conc(p.ki_inact, "KI")))
        if p.emax is not None and p.ec50 is not None:
            ind.append((*tab, float(p.emax.to("").magnitude), _conc(p.ec50, "EC50")))

    def rhs(t: float, e: Vec) -> Vec:
        synth, lam = 1.0, 0.0
        for tt, cc, kin, k_i in tdi:
            i = float(np.interp(t, tt, cc))
            lam += kin * i / (k_i + i)
        for tt, cc, e_max, ec in ind:
            i = float(np.interp(t, tt, cc))
            synth += e_max * i / (ec + i)
        return np.array([kd * synth - (kd + lam) * e[0]])

    if tdi or ind:
        sol = solve_ivp(
            rhs,
            (float(g[0]), float(g[-1])),
            np.array([1.0]),
            method=solver.method.value,
            t_eval=g,
            rtol=solver.rtol,
            atol=solver.atol,
            max_step=float(np.max(np.diff(g))),
        )
        if not sol.success:
            raise ArithmeticError(f"enzyme turnover solve failed: {sol.message}")
        amount = np.asarray(sol.y[0], dtype=np.float64)
    else:
        amount = np.ones_like(g)
    rev = 1 / (1 + inv_ki)
    dl = "dimensionless"
    return EnzymeActivity(
        enzyme=enzyme.name,
        times=quantity_array(g, "h", Dimension.TIME),
        reversible=quantity_array(rev, dl, Dimension.DIMENSIONLESS),
        amount=quantity_array(amount, dl, Dimension.DIMENSIONLESS),
        activity=quantity_array(rev * amount, dl, Dimension.DIMENSIONLESS),
    )


def hepatic_modulation(
    activities: Sequence[EnzymeActivity], fm: Mapping[str, pint.Quantity]
) -> ClearanceModulation:
    """Liver clearance factor f(t) = Σ_e fm_e · a_e(t) + (1 - Σ_e fm_e) for one victim.

    ``fm`` is the fraction of the victim's hepatic intrinsic clearance through each enzyme
    (from the KB). Every enzyme in ``fm`` needs an activity, all on the same grid.
    """
    by_name = {a.enzyme: a for a in activities}
    missing = sorted(set(fm) - set(by_name))
    if missing:
        raise ValueError(f"no enzyme activity for {missing}")
    if not fm:
        raise ValueError("fm must name at least one enzyme")
    fms = {
        k: float(check_quantity(v, Dimension.DIMENSIONLESS).to("").magnitude) for k, v in fm.items()
    }
    if any(not 0 <= v <= 1 for v in fms.values()) or sum(fms.values()) > 1:
        raise ValueError("each fm must be between 0 and 1 and their sum at most 1")
    grids = [np.asarray(by_name[k].times.to("h").magnitude) for k in fms]
    if any(g.shape != grids[0].shape or np.any(g != grids[0]) for g in grids):
        raise ValueError("enzyme activities must share one time grid")
    f = np.full(grids[0].shape, 1 - sum(fms.values()))
    for k, v in fms.items():
        f = f + v * np.asarray(by_name[k].activity.to("").magnitude)
    return ClearanceModulation(
        times=by_name[next(iter(fms))].times,
        factors={LIVER: quantity_array(f, "dimensionless", Dimension.DIMENSIONLESS)},
    )


def liver_unbound(result: SimulationResult, drug: DrugDisposition) -> Exposure:
    """Unbound concentration in the liver as the PBPK model defines it: fu · C_liver / Kp_liver.

    This is the concentration that drives the drug's own hepatic elimination (vp_pk.pbpk), so
    it is the site concentration for hepatic enzymes (SPEC §8.3: unbound, at the site).
    """
    c = check_quantity_array(result.concentrations[LIVER], Dimension.MASS_CONCENTRATION)
    u = check_quantity_array(c * drug.fu / drug.kp[LIVER], Dimension.MASS_CONCENTRATION)
    return Exposure(times=result.times, unbound=u)
