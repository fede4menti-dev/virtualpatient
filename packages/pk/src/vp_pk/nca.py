"""Non-compartmental analysis: AUC by trapezoidal rules (a Riemann-type sum), Cmax, tmax.

The trapezoidal rule approximates the integral of C(t) by summing trapezoids between
samples. For smooth C its error shrinks with the square of the sampling interval (second
order), against first order for a left or right Riemann sum.

* Linear trapezoid: each interval contributes (C1 + C2)/2 · Δt.
* Linear-up / log-down: on declining intervals with both concentrations > 0, use
  (C1 - C2) · Δt / ln(C1 / C2), which is exact for mono-exponential decline. This is the
  convention commonly recommended for PK exposure; the exact guidance reference is to be
  confirmed in P0-16 (docs/MODEL_ASSUMPTIONS.md A-0007).
"""

from dataclasses import dataclass
from enum import StrEnum

import numpy as np
import pint

from vp_units import Dimension, check_quantity_array, quantity, quantity_array
from vp_units.registry import check_quantity

MIN_SAMPLES = 2  # literal-ok: an area needs at least two samples


class AucMethod(StrEnum):
    LINEAR = "linear_trapezoidal"
    LINEAR_UP_LOG_DOWN = "linear_up_log_down"


def _arrays(t: pint.Quantity, c: pint.Quantity) -> tuple[np.ndarray, np.ndarray]:
    tt = check_quantity_array(t, Dimension.TIME).to("h").magnitude
    cc = check_quantity_array(c, Dimension.MASS_CONCENTRATION).to("mg/L").magnitude
    if tt.shape != cc.shape or tt.size < MIN_SAMPLES:
        raise ValueError("need at least two samples, with matching time and concentration")
    if np.any(np.diff(tt) <= 0):
        raise ValueError("sample times must be strictly increasing")
    if np.any(cc < 0):
        raise ValueError("concentrations must be >= 0 (negative values are not clamped)")
    return tt, cc


def auc(t: pint.Quantity, c: pint.Quantity, method: AucMethod) -> pint.Quantity:
    """Area under the curve from the first to the last sample, in mg·h/L."""
    tt, cc = _arrays(t, c)
    dt = np.diff(tt)
    c1, c2 = cc[:-1], cc[1:]
    lin = (c1 + c2) * dt / 2  # literal-ok: trapezoid average of two ends
    if method is AucMethod.LINEAR:
        parts = lin
    else:
        down = (c2 < c1) & (c2 > 0)
        ratio = np.where(down, c1 / np.where(down, c2, 1.0), 1.0)
        log_part = np.where(down, (c1 - c2) * dt / np.where(down, np.log(ratio), 1.0), 0.0)
        parts = np.where(down, log_part, lin)
    return quantity(float(parts.sum()), "mg*h/L")


def cmax_tmax(t: pint.Quantity, c: pint.Quantity) -> tuple[pint.Quantity, pint.Quantity]:
    """Highest observed concentration and the first time it occurs."""
    tt, cc = _arrays(t, c)
    i = int(np.argmax(cc))
    return quantity(float(cc[i]), "mg/L"), quantity(float(tt[i]), "h")


class NegativeBeyondNoiseError(ValueError):
    """A concentration is more negative than the stated numerical noise floor."""


def zero_solver_noise(c: pint.Quantity, noise_floor: pint.Quantity) -> tuple[pint.Quantity, int]:
    """Set values in [-noise_floor, 0) to zero and say how many were changed.

    ODE solvers produce tiny negative amounts (about -1e-14 mg/L seen) in elimination tails.
    The caller must state the floor explicitly, normally derived from the run's
    ``numerical_error_estimate``; there is no default. Anything more negative than the floor
    is a real error and raises. Returns (cleaned concentrations, number changed) so the change
    is reported, never hidden (SPEC §14: no silent clamping).
    """
    cc = check_quantity_array(c, Dimension.MASS_CONCENTRATION).to("mg/L").magnitude
    floor = check_quantity(noise_floor, Dimension.MASS_CONCENTRATION).to("mg/L").magnitude
    if not floor >= 0:
        raise ValueError("noise_floor must be >= 0")
    if np.any(cc < -floor):
        worst = float(cc.min())
        raise NegativeBeyondNoiseError(
            f"concentration {worst} mg/L is below -noise_floor ({-floor} mg/L)"
        )
    noisy = cc < 0
    cleaned = np.where(noisy, 0.0, cc)
    return quantity_array(cleaned, "mg/L", Dimension.MASS_CONCENTRATION), int(noisy.sum())


MIN_TERMINAL_POINTS = 3  # literal-ok: a slope through two points has no residual to judge it by


@dataclass(frozen=True)
class TerminalPhase:
    """The log-linear tail of a concentration-time curve."""

    lambda_z: pint.Quantity
    """Terminal elimination rate constant, per hour: the slope of ln C against t, negated."""
    r_squared: float  # units-ok: a coefficient of determination is a pure ratio
    """Coefficient of determination of that straight line, on the log scale."""
    n_points: int
    """How many of the last samples the line was fitted through."""
    first_time: pint.Quantity
    """The time of the earliest sample in the window."""


def terminal_phase(
    t: pint.Quantity,
    c: pint.Quantity,
    min_points: int = MIN_TERMINAL_POINTS,
) -> TerminalPhase:
    """Fit ln C = intercept - lambda_z * t through the tail and say how well it fits.

    The window is chosen the way non-compartmental analysis conventionally chooses it: try
    every window that ends at the last sample above zero and holds at least ``min_points``,
    fit each, and keep the one with the highest *adjusted* r-squared. Adjusted, because plain
    r-squared can only improve as points are dropped, so it would always pick the shortest
    window allowed (docs/MODEL_ASSUMPTIONS.md A-0049).

    Validity: the tail must actually decline. A curve still rising at its last sample, or one
    with fewer than ``min_points`` usable samples, raises rather than returning a guess, and
    no window is silently widened to make a fit possible (SPEC 14).

    Returns the slope as a positive rate; the elimination half-life is ln 2 / lambda_z.
    """
    tt, cc = _arrays(t, c)
    if min_points < MIN_TERMINAL_POINTS:
        raise ValueError(f"a terminal slope needs at least {MIN_TERMINAL_POINTS} points")
    usable = np.flatnonzero(cc > 0)
    if usable.size < min_points:
        raise ValueError(
            f"a terminal slope needs at least {min_points} samples above zero, got {usable.size}"
        )
    last = int(usable[-1])
    best: tuple[float, float, float, int] | None = None
    for start in usable[usable <= last - (min_points - 1)]:
        x, y = tt[start : last + 1], np.log(cc[start : last + 1])
        n = x.size
        if n < min_points or not np.all(cc[start : last + 1] > 0):
            continue
        slope, intercept = np.polyfit(x, y, 1)
        if slope >= 0:
            continue
        resid = y - (slope * x + intercept)
        ss_res = float(np.sum(resid**2))  # literal-ok: the square in a sum of squares
        ss_tot = float(np.sum((y - y.mean()) ** 2))  # literal-ok: the square in a sum of squares
        if ss_tot <= 0:
            continue
        r2 = 1.0 - ss_res / ss_tot
        dof_resid = n - 2  # literal-ok: a straight line costs two degrees of freedom
        adjusted = 1.0 - (1.0 - r2) * (n - 1) / dof_resid
        if best is None or adjusted > best[0]:
            best = (adjusted, -float(slope), r2, int(start))
    if best is None:
        raise ValueError(
            "no terminal phase: the curve does not decline log-linearly over any window of "
            f"{min_points} or more samples ending at its last measurable point"
        )
    _, lambda_z, r2, start_idx = best
    return TerminalPhase(
        lambda_z=quantity(lambda_z, "1/h"),
        r_squared=r2,
        n_points=last - start_idx + 1,
        first_time=quantity(float(tt[start_idx]), "h"),
    )


@dataclass(frozen=True)
class AucToInfinity:
    """An area carried past the last sample, and how much of it was carried."""

    auc_last: pint.Quantity
    """Area between the first and last samples, by the trapezoidal rule asked for."""
    auc_inf: pint.Quantity
    """That area plus the extrapolated tail."""
    extrapolated_fraction: float  # units-ok: a share of an area is a pure ratio
    """The share of ``auc_inf`` that came from the tail rather than from samples."""
    terminal: TerminalPhase
    """The fit the tail was built from, so a caller can judge it."""


def auc_inf(t: pint.Quantity, c: pint.Quantity, method: AucMethod) -> AucToInfinity:
    """Area under the curve extrapolated to infinity, in mg*h/L.

    AUC(0-inf) = AUC(0-tlast) + C(tlast) / lambda_z, the standard non-compartmental
    extrapolation: past the last sample the curve is taken to be the single exponential the
    tail already follows, whose remaining area is its height over its rate constant.

    Observed AUC in the literature is almost always AUC(0-inf), so this is the quantity to
    compare a prediction against; AUC(0-tlast) answers a different question and the two are
    not interchangeable.

    Validity: everything ``terminal_phase`` requires, and the answer is only as good as the
    share of it that was extrapolated. ``extrapolated_fraction`` is returned rather than
    checked, because what counts as too much is the caller's decision, not this function's;
    for a simulated curve the honest move is to lengthen the horizon until it is small.
    """
    area_last = auc(t, c, method)
    tp = terminal_phase(t, c)
    _, cc = _arrays(t, c)
    c_last = float(cc[np.flatnonzero(cc > 0)[-1]])
    tail = quantity(c_last, "mg/L") / tp.lambda_z
    total = area_last + tail.to("mg*h/L")
    return AucToInfinity(
        auc_last=area_last,
        auc_inf=total,
        extrapolated_fraction=float(tail.to("mg*h/L").magnitude / total.magnitude),
        terminal=tp,
    )
