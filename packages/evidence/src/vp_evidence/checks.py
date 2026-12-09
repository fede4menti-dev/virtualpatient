"""Automatic knowledge-base checks (P0-10, ARCHITECTURE §4.4).

These flag problems for a human; they never change or discard a record.

* Unit/dimension: the stored unit must parse in the project registry and match the declared
  dimension.
* Plausibility: a value outside a plausibility range is flagged. The ranges are themselves
  sourced KB records (entity_type ``plausibility_range``), passed in by the caller.
* Conflict (decision Q4, 2026-12-09): two records for the same parameter and population
  conflict when their confidence intervals do not overlap. When a record reports no interval,
  a fold-difference rule is needed; that threshold is still an open decision, so the check
  raises rather than guess.
"""

from enum import StrEnum

import pint
from pydantic import BaseModel, ConfigDict, Field, model_validator

from vp_core import PendingDecision
from vp_units import Dimension, UnitsError, quantity
from vp_units.registry import check_quantity

NO_CI_FOLD_THRESHOLD = PendingDecision(
    "Q4", "fold-difference threshold for conflict detection when a source reports no CI"
)


class CheckSeverity(StrEnum):
    ERROR = "error"
    WARNING = "warning"


class CheckFinding(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")
    severity: CheckSeverity
    message: str = Field(min_length=1)


def check_unit(unit: str, dimension: Dimension) -> list[CheckFinding]:
    """The unit must parse and have the declared dimension."""
    try:
        quantity(1, unit, dimension)
    except UnitsError as e:
        return [CheckFinding(code="UNIT_INVALID", severity=CheckSeverity.ERROR, message=str(e))]
    return []


class Interval(BaseModel):
    """A reported confidence interval (or range) for a value."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    low: pint.Quantity
    high: pint.Quantity

    @model_validator(mode="after")
    def _ordered(self) -> "Interval":
        lo, hi = check_quantity(self.low), check_quantity(self.high)
        if lo.dimensionality != hi.dimensionality:
            raise ValueError("interval bounds must have the same dimension")
        if lo.to(hi.units).magnitude > hi.magnitude:
            raise ValueError("interval low must be <= high")
        return self


def check_plausibility(value: pint.Quantity, plausible: Interval) -> list[CheckFinding]:
    """Flag a value outside a (sourced) plausibility range. Boundaries count as inside."""
    v = check_quantity(value)
    if v.dimensionality != plausible.low.dimensionality:
        return [
            CheckFinding(
                code="PLAUSIBILITY_DIMENSION_MISMATCH",
                severity=CheckSeverity.ERROR,
                message=f"value {v} cannot be compared with range in {plausible.low.units}",
            )
        ]
    lo = plausible.low.to(v.units).magnitude
    hi = plausible.high.to(v.units).magnitude
    if lo <= v.magnitude <= hi:
        return []
    return [
        CheckFinding(
            code="OUTSIDE_PLAUSIBLE_RANGE",
            severity=CheckSeverity.WARNING,
            message=f"{v} is outside the plausible range {plausible.low} to {plausible.high}",
        )
    ]


def intervals_conflict(a: Interval | None, b: Interval | None) -> bool:
    """Q4 rule: conflict when both intervals are reported and do not overlap.

    Raises PlaceholderUsedError if either interval is missing, until the fold threshold for
    that case is decided.
    """
    if a is None or b is None:
        NO_CI_FOLD_THRESHOLD.require()
    if a.low.dimensionality != b.low.dimensionality:
        raise ValueError("cannot compare intervals of different dimensions")
    unit = a.low.units
    a_lo, a_hi = a.low.to(unit).magnitude, a.high.to(unit).magnitude
    b_lo, b_hi = b.low.to(unit).magnitude, b.high.to(unit).magnitude
    return bool(a_hi < b_lo or b_hi < a_lo)
