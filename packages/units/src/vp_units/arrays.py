"""Unit-checked 1-D arrays (time courses), DES-001.

A time course crosses module boundaries as a pint Quantity wrapping a 1-D float64 array,
never as a bare ndarray. Checks mirror the scalar ones: registry, dimension, finite values.
"""

import numpy as np
import pint

from vp_units.dimensions import Dimension
from vp_units.errors import DimensionError, NonFiniteQuantityError
from vp_units.registry import Quantity, _parse_units


def check_quantity_array(
    q: object, dimension: Dimension | None = None, *, ndim: int = 1
) -> pint.Quantity:
    """Validate a finite float array quantity of our registry with ``dimension``.

    ``ndim`` is 1 for a time course (default) and 2 for a sample-by-time matrix (Monte Carlo).
    """
    if not isinstance(q, Quantity):
        raise DimensionError(f"expected a vp_units Quantity array, got {type(q).__name__}")
    mag = q.magnitude
    if not isinstance(mag, np.ndarray) or mag.ndim != ndim:
        raise DimensionError(f"expected a {ndim}-D numpy array magnitude")
    if mag.dtype.kind != "f":
        raise DimensionError(f"expected a float array, got dtype {mag.dtype}")
    if not np.all(np.isfinite(mag)):
        raise NonFiniteQuantityError("array contains NaN or infinite values")
    if dimension is not None:
        ok = q.dimensionless if dimension is Dimension.DIMENSIONLESS else q.check(dimension.value)
        if not ok:
            raise DimensionError(
                f"expected dimension {dimension.name} ({dimension.value}), got {q.dimensionality}"
            )
    return q


# units-ok: constructor that attaches units to raw solver output
def quantity_array(
    values: "np.ndarray", unit: str, dimension: Dimension | None = None, *, ndim: int = 1
) -> pint.Quantity:
    """Build a checked array quantity. A copy is taken so callers cannot mutate it later."""
    arr = np.array(values, dtype=np.float64, copy=True)
    arr.setflags(write=False)
    return check_quantity_array(Quantity(arr, _parse_units(unit)), dimension, ndim=ndim)
