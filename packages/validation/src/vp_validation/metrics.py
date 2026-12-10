"""Prediction-accuracy metrics (SPEC §1, §10).

fold_error_i = predicted_i / observed_i
GMFE = 10^( (1/n) · Σ |log10(fold_error_i)| )

GMFE is 1 for perfect predictions and grows with error regardless of direction; for example
GMFE = 2 means predictions are off by a factor of 2 on (geometric) average.
"""

import numpy as np
import pint

from vp_units import Dimension, check_quantity_array, quantity, quantity_array
from vp_units.registry import check_quantity


def _paired(
    predicted: pint.Quantity, observed: pint.Quantity
) -> tuple["np.ndarray", "np.ndarray"]:  # units-ok: private helper, magnitudes in matched units
    p = check_quantity_array(predicted)
    o = check_quantity_array(observed)
    if p.dimensionality != o.dimensionality:
        raise ValueError("predicted and observed must have the same dimension")
    pm = p.to(o.units).magnitude
    om = o.magnitude
    if pm.shape != om.shape or pm.size == 0:
        raise ValueError("need equally sized, non-empty predicted and observed arrays")
    if np.any(pm <= 0) or np.any(om <= 0):
        raise ValueError("fold errors need strictly positive predicted and observed values")
    return pm, om


def fold_errors(predicted: pint.Quantity, observed: pint.Quantity) -> pint.Quantity:
    pm, om = _paired(predicted, observed)
    return quantity_array(pm / om, "dimensionless", Dimension.DIMENSIONLESS)


def gmfe(predicted: pint.Quantity, observed: pint.Quantity) -> pint.Quantity:
    pm, om = _paired(predicted, observed)
    value = 10 ** float(np.mean(np.abs(np.log10(pm / om))))  # literal-ok: SPEC §1 formula
    return quantity(value, "dimensionless", Dimension.DIMENSIONLESS)


def fraction_within_fold(
    predicted: pint.Quantity, observed: pint.Quantity, fold: pint.Quantity
) -> pint.Quantity:
    """Share of predictions with 1/fold <= predicted/observed <= fold (e.g. fold = 2)."""
    f = check_quantity(fold, Dimension.DIMENSIONLESS).to("dimensionless").magnitude
    if f < 1:
        raise ValueError("fold must be >= 1")
    pm, om = _paired(predicted, observed)
    ratio = pm / om
    inside = (ratio >= 1 / f) & (ratio <= f)
    return quantity(float(np.mean(inside)), "dimensionless", Dimension.DIMENSIONLESS)
