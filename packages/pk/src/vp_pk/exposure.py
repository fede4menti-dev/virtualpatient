"""Exposure measures over a chosen window: AUC, time above a threshold, peak and trough.

The doctor screen reports what a drug did over one dosing interval or one day, and the
published targets a clinician checks are stated that way: an area under the curve over 24
hours, the fraction of a dosing interval spent above the minimum inhibitory concentration,
the concentration just before the next dose.

Every measure here is computed from the simulated curve by the same rule a person reading a
graph would use, with the window edges interpolated rather than rounded to the nearest
sample. AUC is the trapezoidal rule, a Riemann-type sum over the output grid (see
:mod:`vp_pk.nca`), so it inherits that grid's density: a sparse grid underestimates a sharp
peak. The caller chooses the grid; these functions never resample behind its back.

Validity: concentrations must be finite and the times strictly increasing. Nothing here
knows about doses or regimens, only about a curve.
"""

import numpy as np
import pint
from numpy.typing import NDArray

from vp_pk.nca import AucMethod, auc
from vp_units import Dimension, check_quantity_array, quantity, quantity_array
from vp_units.registry import check_quantity

Vec = NDArray[np.float64]

MIN_SAMPLES = 2  # literal-ok: two points are the fewest a window can be read from


def _grid(t: pint.Quantity, c: pint.Quantity) -> tuple[Vec, Vec]:
    tt: Vec = np.asarray(
        check_quantity_array(t, Dimension.TIME).to("h").magnitude, dtype=np.float64
    )
    cc: Vec = np.asarray(
        check_quantity_array(c, Dimension.MASS_CONCENTRATION).to("mg/L").magnitude,
        dtype=np.float64,
    )
    if tt.shape != cc.shape:
        raise ValueError(f"times and concentrations differ in length: {tt.shape} vs {cc.shape}")
    if tt.size < MIN_SAMPLES:
        raise ValueError("at least two samples are needed")
    if not np.all(np.diff(tt) > 0):
        raise ValueError("times must be strictly increasing")
    if not np.all(np.isfinite(cc)):
        raise ValueError("concentrations must be finite")
    return tt, cc


def _window(tt: Vec, start: pint.Quantity, end: pint.Quantity) -> tuple[float, float]:
    a = float(check_quantity(start, Dimension.TIME).to("h").magnitude)
    b = float(check_quantity(end, Dimension.TIME).to("h").magnitude)
    if not b > a:
        raise ValueError(f"the window must end after it starts, got {start} to {end}")
    if a < tt[0] or b > tt[-1]:
        raise ValueError(
            f"the window {a:g} to {b:g} h is not inside the simulated {tt[0]:g} to "
            f"{tt[-1]:g} h; simulate the whole window rather than cutting it short"
        )
    return a, b


def _slice(tt: Vec, cc: Vec, a: float, b: float) -> tuple[Vec, Vec]:
    """The curve restricted to [a, b], with both edges interpolated onto the grid."""
    inside = (tt > a) & (tt < b)
    t_cut = np.concatenate(([a], tt[inside], [b]))
    c_cut = np.concatenate(
        ([float(np.interp(a, tt, cc))], cc[inside], [float(np.interp(b, tt, cc))])
    )
    return t_cut, c_cut


def auc_between(
    t: pint.Quantity,
    c: pint.Quantity,
    *,
    start: pint.Quantity,
    end: pint.Quantity,
    method: AucMethod = AucMethod.LINEAR,
) -> pint.Quantity:
    """Area under the concentration-time curve between ``start`` and ``end``, in mg*h/L."""
    tt, cc = _grid(t, c)
    a, b = _window(tt, start, end)
    t_cut, c_cut = _slice(tt, cc, a, b)
    return auc(quantity_array(t_cut, "h"), quantity_array(c_cut, "mg/L"), method)


def fraction_above(
    t: pint.Quantity,
    c: pint.Quantity,
    *,
    threshold: pint.Quantity,
    start: pint.Quantity,
    end: pint.Quantity,
) -> pint.Quantity:
    """Fraction of the window spent above ``threshold``, as a dimensionless 0 to 1.

    The curve is read as straight lines between output times, so each crossing is placed by
    linear interpolation: for a segment from (t1, c1) to (t2, c2) crossing the threshold T,
    the crossing time is

        t_cross = t1 + (t2 - t1) * (T - c1) / (c2 - c1)

    This is the measure behind the beta-lactam target "fraction of the dosing interval with
    the free concentration above the MIC". It is exact for a piecewise-linear curve and
    slightly off for a curving one, by less than the distance between output times.
    """
    tt, cc = _grid(t, c)
    a, b = _window(tt, start, end)
    limit = float(check_quantity(threshold, Dimension.MASS_CONCENTRATION).to("mg/L").magnitude)
    t_cut, c_cut = _slice(tt, cc, a, b)
    above = c_cut > limit
    total = 0.0
    for i in range(t_cut.size - 1):
        t1, t2, c1, c2 = t_cut[i], t_cut[i + 1], c_cut[i], c_cut[i + 1]
        if above[i] and above[i + 1]:
            total += t2 - t1
        elif above[i] != above[i + 1] and c2 != c1:
            cross = t1 + (t2 - t1) * (limit - c1) / (c2 - c1)
            total += (cross - t1) if above[i] else (t2 - cross)
    return quantity(total / (b - a), "dimensionless", Dimension.DIMENSIONLESS)


def concentration_at(t: pint.Quantity, c: pint.Quantity, when: pint.Quantity) -> pint.Quantity:
    """The concentration at one time, interpolated between the two output times around it."""
    tt, cc = _grid(t, c)
    at = float(check_quantity(when, Dimension.TIME).to("h").magnitude)
    if at < tt[0] or at > tt[-1]:
        raise ValueError(f"{when} is outside the simulated {tt[0]:g} to {tt[-1]:g} h")
    return quantity(float(np.interp(at, tt, cc)), "mg/L", Dimension.MASS_CONCENTRATION)


def highest_between(
    t: pint.Quantity, c: pint.Quantity, *, start: pint.Quantity, end: pint.Quantity
) -> tuple[pint.Quantity, pint.Quantity]:
    """Highest concentration in the window and when it happens, both interpolated at the edges."""
    tt, cc = _grid(t, c)
    a, b = _window(tt, start, end)
    t_cut, c_cut = _slice(tt, cc, a, b)
    i = int(np.argmax(c_cut))
    return (
        quantity(float(c_cut[i]), "mg/L", Dimension.MASS_CONCENTRATION),
        quantity(float(t_cut[i]), "h", Dimension.TIME),
    )
