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

from enum import StrEnum

import numpy as np
import pint

from vp_units import Dimension, check_quantity_array, quantity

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
