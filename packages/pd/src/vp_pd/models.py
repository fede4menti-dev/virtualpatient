"""Pharmacodynamic model library (SPEC §8.4): direct Emax, effect compartment, indirect response.

Every function takes a drug concentration over time (from the PK engine, or measured) and the
model constants, which the caller resolves from the Evidence KB with their source. Nothing here
holds a clinical value. Concentrations are mass concentrations (mg/L); a molar EC50 needs an
explicit molecular weight first (vp_units.mass_to_amount).

Equations and sources (metadata checked on PubMed, 2026-12-11; texts not read):

* Sigmoid Emax (Hill), Holford & Sheiner 1981, Clin Pharmacokinet 6:429-453,
  doi:10.2165/00003088-198106060-00002:  E = E0 + Emax · C^n / (EC50^n + C^n).
* Effect compartment, Sheiner et al. 1979, Clin Pharmacol Ther 25:358-371,
  doi:10.1002/cpt1979253358:  dCe/dt = ke0 · (Cp - Ce).
* Indirect response models I to IV, Dayneka, Garg & Jusko 1993, J Pharmacokinet Biopharm
  21:457-478, doi:10.1007/BF01061691, with I(C) = Imax·C/(IC50 + C), S(C) = Smax·C/(SC50 + C):

      I    dR/dt = kin · (1 - I(C)) - kout · R          (inhibition of production)
      II   dR/dt = kin - kout · (1 - I(C)) · R          (inhibition of loss)
      III  dR/dt = kin · (1 + S(C)) - kout · R          (stimulation of production)
      IV   dR/dt = kin - kout · (1 + S(C)) · R          (stimulation of loss)

  The response starts at its baseline R0 = kin / kout (A-0034).

Validity: the equations are empirical; they hold for whatever concentration range and
population the constants were estimated in, which the caller's KB records carry. Outside
that range the caller must flag the result as extrapolated (SPEC rule 3).
"""

from enum import StrEnum
from typing import Self

import numpy as np
import pint
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, model_validator
from scipy.integrate import solve_ivp
from scipy.special import expit

from vp_audit import SolverSettings
from vp_units import Dimension, check_quantity, check_quantity_array, quantity_array

Vec = NDArray[np.float64]
_C = "mg/L"
_T = "h"
MIN_POINTS = 2  # literal-ok: linear interpolation needs two points
SERIES_BELOW = 1e-4  # literal-ok: switch to the Taylor series of g(x) (numerical, not clinical)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)


def _positive_conc(q: pint.Quantity, what: str) -> float:
    if q.check(Dimension.MOLAR_CONCENTRATION.value):
        raise ValueError(
            f"{what} is molar; convert it to a mass concentration with an explicit molecular "
            "weight first (vp_units.mass_to_amount)"
        )
    v = float(check_quantity(q, Dimension.MASS_CONCENTRATION).to(_C).magnitude)
    if not np.isfinite(v) or v <= 0:
        raise ValueError(f"{what} must be greater than zero")
    return v


def _rate(q: pint.Quantity, what: str) -> float:
    v = float(check_quantity(q, Dimension.RATE).to(f"1/{_T}").magnitude)
    if not np.isfinite(v) or v <= 0:
        raise ValueError(f"{what} must be greater than zero")
    return v


def _hours(grid: pint.Quantity) -> Vec:
    g = np.asarray(check_quantity_array(grid, Dimension.TIME).to(_T).magnitude, dtype=np.float64)
    if g.ndim != 1 or g.size < MIN_POINTS or np.any(np.diff(g) <= 0):
        raise ValueError("times must be strictly increasing with at least two points")
    return g


class ConcentrationProfile(_Frozen):
    """Drug concentration over time, read between points by linear interpolation.

    It never extrapolates: asking for a time outside [first, last] is an error, not a guess.
    """

    times: pint.Quantity
    concentration: pint.Quantity

    @model_validator(mode="after")
    def _check(self) -> Self:
        t = _hours(self.times)
        if self.concentration.check(Dimension.MOLAR_CONCENTRATION.value):
            raise ValueError("molar concentrations need an explicit molecular weight first")
        c = check_quantity_array(self.concentration, Dimension.MASS_CONCENTRATION).magnitude
        if np.shape(c) != t.shape:
            raise ValueError("times and concentrations must have the same length")
        if not np.all(np.isfinite(c)) or np.any(c < 0):
            raise ValueError("concentrations must be finite and not negative")
        return self

    def hours(self) -> Vec:
        return _hours(self.times)

    def mg_l(self) -> Vec:
        return np.asarray(self.concentration.to(_C).magnitude, dtype=np.float64)

    def on(self, grid_h: Vec) -> Vec:  # units-ok: engine-internal hours in, mg/L out
        t = self.hours()
        if grid_h[0] < t[0] or grid_h[-1] > t[-1]:
            raise ValueError("the concentration profile does not cover the requested times")
        return np.interp(grid_h, t, self.mg_l())


def sigmoid_emax(
    concentration: pint.Quantity,
    *,
    e0: pint.Quantity,
    emax: pint.Quantity,
    ec50: pint.Quantity,
    hill: pint.Quantity,
) -> pint.Quantity:
    """E = E0 + Emax · C^n / (EC50^n + C^n) (Holford & Sheiner 1981; n = 1 is the plain Emax).

    ``e0`` and ``emax`` carry the effect's unit and must share a dimension; ``emax`` may be
    negative (an effect that falls with concentration). C must not be negative.
    """
    if not e0.check(emax.dimensionality):
        raise ValueError("E0 and Emax must be in the same kind of unit")
    k = _positive_conc(ec50, "EC50")
    n = float(check_quantity(hill, Dimension.DIMENSIONLESS).to("").magnitude)
    if not np.isfinite(n) or n <= 0:
        raise ValueError("the Hill coefficient must be greater than zero")
    c = np.asarray(
        check_quantity_array(concentration, Dimension.MASS_CONCENTRATION).to(_C).magnitude,
        dtype=np.float64,
    )
    if not np.all(np.isfinite(c)) or np.any(c < 0):
        raise ValueError("concentrations must be finite and not negative")
    # r / (1 + r) with r = (C / EC50)^n, written to stay finite for very large r.
    with np.errstate(divide="ignore"):
        x = n * (np.log(c) - np.log(k))
    frac = np.where(c > 0, expit(x), 0.0)
    unit = e0.units
    return e0 + emax.to(unit) * frac


def _g(x: Vec) -> Vec:
    """g(x) = 1 - (1 - e^-x) / x, the weight of the segment's slope; series for small x."""
    small = x < SERIES_BELOW
    xs = np.where(small, 1.0, x)
    direct = 1 + np.expm1(-xs) / xs
    series = x / 2 - x**2 / 6 + x**3 / 24  # literal-ok: Taylor coefficients 1/2, 1/6, 1/24
    return np.where(small, series, direct)


def effect_site(
    profile: ConcentrationProfile,
    *,
    ke0: pint.Quantity,
    initial: pint.Quantity,
    grid: pint.Quantity,
) -> pint.Quantity:
    """Effect-site concentration Ce on ``grid`` from dCe/dt = ke0 · (Cp - Ce) (Sheiner 1979).

    Exact (no ODE solver) for the piecewise-linear Cp that ``profile`` defines: over a step
    of length Δ with x = ke0 · Δ,

        Ce1 = Ce0 · e^-x + Cp0 · (1 - e^-x) + (Cp1 - Cp0) · g(x),   g(x) = 1 - (1 - e^-x) / x.

    ``initial`` is Ce at the profile's first time; nothing is assumed for it.
    """
    k = _rate(ke0, "ke0")
    ce0 = float(check_quantity(initial, Dimension.MASS_CONCENTRATION).to(_C).magnitude)
    if not np.isfinite(ce0) or ce0 < 0:
        raise ValueError("the initial effect-site concentration must not be negative")
    out = _hours(grid)
    t = profile.hours()
    if out[0] < t[0] or out[-1] > t[-1]:
        raise ValueError("the concentration profile does not cover the requested times")
    pts = np.union1d(t[(t >= t[0]) & (t <= out[-1])], out)
    cp = profile.on(pts)
    x = k * np.diff(pts)
    decay = np.exp(-x)
    weight = _g(x)
    ce = np.empty_like(pts)
    ce[0] = ce0
    for i in range(pts.size - 1):
        ce[i + 1] = ce[i] * decay[i] + cp[i] * (1 - decay[i]) + (cp[i + 1] - cp[i]) * weight[i]
    return quantity_array(ce[np.searchsorted(pts, out)], _C, Dimension.MASS_CONCENTRATION)


class IndirectKind(StrEnum):
    """The four basic indirect response models of Dayneka, Garg & Jusko 1993."""

    INHIBIT_PRODUCTION = "I"
    INHIBIT_LOSS = "II"
    STIMULATE_PRODUCTION = "III"
    STIMULATE_LOSS = "IV"


class IndirectResponse(_Frozen):
    """Constants of one indirect response model. ``kin`` carries the response's unit per time.

    ``max_effect`` is Imax (0 < Imax ≤ 1) for models I and II, Smax (> 0) for III and IV;
    ``c50`` is IC50 or SC50.
    """

    kind: IndirectKind
    kin: pint.Quantity
    kout: pint.Quantity
    max_effect: pint.Quantity
    c50: pint.Quantity

    @model_validator(mode="after")
    def _check(self) -> Self:
        _rate(self.kout, "kout")
        _positive_conc(self.c50, "IC50/SC50")
        if not np.isfinite(float(self.kin.magnitude)) or float(self.kin.magnitude) <= 0:
            raise ValueError("kin must be greater than zero")
        m = float(check_quantity(self.max_effect, Dimension.DIMENSIONLESS).to("").magnitude)
        inhibits = self.kind in (IndirectKind.INHIBIT_PRODUCTION, IndirectKind.INHIBIT_LOSS)
        if inhibits and not 0 < m <= 1:
            raise ValueError("Imax must be above 0 and at most 1")
        if not inhibits and m <= 0:
            raise ValueError("Smax must be greater than zero")
        return self

    def baseline(self) -> pint.Quantity:
        """R0 = kin / kout, the steady state without drug (A-0034)."""
        return (self.kin / self.kout).to_reduced_units()


def indirect_response(
    model: IndirectResponse,
    profile: ConcentrationProfile,
    grid: pint.Quantity,
    solver: SolverSettings,
) -> pint.Quantity:
    """Response R on ``grid``, starting at baseline at the grid's first time (Dayneka 1993).

    Solved as r = R / R0 in hours, so the solver's tolerances are relative to the baseline;
    steps are no longer than the finest spacing that resolves both the grid and the profile.
    """
    g = _hours(grid)
    kout = _rate(model.kout, "kout")
    m = float(model.max_effect.to("").magnitude)
    c50 = _positive_conc(model.c50, "IC50/SC50")
    t = profile.hours()
    if g[0] < t[0] or g[-1] > t[-1]:
        raise ValueError("the concentration profile does not cover the requested times")
    knots = np.union1d(t[(t >= g[0]) & (t <= g[-1])], g)
    tab_c = profile.on(knots)
    kind = model.kind

    def rhs(time: float, r: Vec) -> Vec:
        c = float(np.interp(time, knots, tab_c))
        f = m * c / (c50 + c)
        if kind is IndirectKind.INHIBIT_PRODUCTION:
            d = kout * (1 - f) - kout * r[0]
        elif kind is IndirectKind.INHIBIT_LOSS:
            d = kout - kout * (1 - f) * r[0]
        elif kind is IndirectKind.STIMULATE_PRODUCTION:
            d = kout * (1 + f) - kout * r[0]
        else:
            d = kout - kout * (1 + f) * r[0]
        return np.array([d])

    sol = solve_ivp(
        rhs,
        (float(g[0]), float(g[-1])),
        np.array([1.0]),
        method=solver.method.value,
        t_eval=g,
        rtol=solver.rtol,
        atol=solver.atol,
        max_step=float(np.max(np.diff(knots))),
    )
    if not sol.success:
        raise ArithmeticError(f"indirect response solve failed: {sol.message}")
    r0 = model.baseline()
    return quantity_array(np.asarray(sol.y[0], dtype=np.float64), "dimensionless") * r0
