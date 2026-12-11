"""Time-varying scaling of elimination (SPEC §8.3 dynamic DDI, §4.4 time-varying state).

A :class:`ClearanceModulation` multiplies every elimination term leaving a compartment by a
dimensionless factor f(t) >= 0 given on a time grid and linearly interpolated between grid
points. With f = 1 throughout the model is unchanged. The engine applies it as

    dA/dt = (K_fixed + Σ_c f_c(t) · K_c) · A + r(t)

where K_c holds the elimination terms out of compartment c. Mass balance still holds exactly:
what f removes is booked to the eliminated state, as for any other elimination.

The factor is computed elsewhere (vp_ddi from enzyme turnover, later disease progression);
the engine only checks that it is a well-formed, non-negative, dimensionless time course.
Linear interpolation is exact for a piecewise-linear f and second-order accurate otherwise;
callers resolve fast changes with a denser grid (tested in vp_ddi).
"""

from typing import Self

import numpy as np
import pint
from numpy.typing import NDArray
from pydantic import BaseModel, ConfigDict, model_validator

from vp_units import Dimension, check_quantity_array

MIN_POINTS = 2  # literal-ok: linear interpolation needs two grid points


class ClearanceModulation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    times: pint.Quantity
    """Grid, 1-D TIME, strictly increasing, starting at 0."""
    factors: dict[str, pint.Quantity]
    """Compartment name -> dimensionless factor at each grid time (>= 0)."""

    @model_validator(mode="after")
    def _check(self) -> Self:
        t = np.asarray(check_quantity_array(self.times, Dimension.TIME).to("h").magnitude)
        if t.ndim != 1 or t.size < MIN_POINTS:
            raise ValueError("modulation grid needs at least two times")
        if t[0] != 0 or np.any(np.diff(t) <= 0):
            raise ValueError("modulation grid must start at 0 and be strictly increasing")
        if not self.factors:
            raise ValueError("modulation needs at least one compartment")
        for name, f in self.factors.items():
            v = np.asarray(
                check_quantity_array(f, Dimension.DIMENSIONLESS).to("dimensionless").magnitude
            )
            if v.shape != t.shape:
                raise ValueError(f"factor for {name!r} must have one value per grid time")
            if not np.all(np.isfinite(v)) or np.any(v < 0):
                raise ValueError(f"factor for {name!r} must be finite and >= 0")
        return self

    def grid_hours(self) -> NDArray[np.float64]:  # units-ok: engine-internal hours
        return np.asarray(self.times.to("h").magnitude, dtype=np.float64)

    def factor_values(self, name: str) -> NDArray[np.float64]:  # units-ok: dimensionless
        return np.asarray(self.factors[name].to("dimensionless").magnitude, dtype=np.float64)
