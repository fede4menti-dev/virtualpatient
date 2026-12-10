"""``Estimate``: the only type an engine may return as a result (SPEC rule 2, DES-030).

There is deliberately no way to build an Estimate from a single number without bounds,
a grade, a domain verdict and provenance.
"""

from enum import StrEnum
from typing import Annotated, Self

import pint
from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, model_validator

from vp_core.domain import DomainStatus, DomainVerdict
from vp_core.grade import Grade, GradeReason
from vp_core.provenance import Provenance
from vp_units.registry import check_quantity


def _ser(q: pint.Quantity) -> dict[str, object]:
    return {"value": float(q.magnitude), "unit": str(q.units)}


AnyQuantity = Annotated[pint.Quantity, PlainSerializer(_ser)]


class BoundsKind(StrEnum):
    UNCERTAINTY_INTERVAL = "p05_p95"
    """5th to 95th percentile from Monte Carlo over population variability and uncertainty."""

    MEASURED_EXACT = "measured_no_model_uncertainty"
    """Labelled exception to SPEC rule 2 (Q8, decided 2026-12-10): a value measured, or
    derived from measurements by an exact formula (e.g. BMI), with no model uncertainty.
    The UI must label it "measured" rather than show it as a prediction."""


class Estimate(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    quantity_name: str = Field(min_length=1)
    median: AnyQuantity
    p05: AnyQuantity
    p95: AnyQuantity
    bounds_kind: BoundsKind
    grade: Grade
    grade_reasons: tuple[GradeReason, ...] = Field(min_length=1)
    domain: DomainVerdict
    provenance: Provenance

    @model_validator(mode="after")
    def _invariants(self) -> Self:
        med = check_quantity(self.median)
        lo = check_quantity(self.p05)
        hi = check_quantity(self.p95)
        if not (lo.dimensionality == med.dimensionality == hi.dimensionality):
            raise ValueError("median, p05 and p95 must have the same dimension")
        lo_m, med_m, hi_m = (q.to(med.units).magnitude for q in (lo, med, hi))
        if not lo_m <= med_m <= hi_m:
            raise ValueError(f"require p05 <= median <= p95, got {lo_m}, {med_m}, {hi_m}")
        degenerate = lo_m == hi_m
        if self.bounds_kind is BoundsKind.UNCERTAINTY_INTERVAL and degenerate:
            raise ValueError(
                "a zero-width uncertainty interval is not allowed; use MEASURED_EXACT only for "
                "measured values"
            )
        if self.bounds_kind is BoundsKind.MEASURED_EXACT and not degenerate:
            raise ValueError("MEASURED_EXACT requires p05 == median == p95")
        if self.domain.status is DomainStatus.BLOCKED:
            raise ValueError("a BLOCKED result cannot be an Estimate; return a Blocked outcome")
        if self.domain.status is DomainStatus.EXTRAPOLATED and self.grade is Grade.A:
            raise ValueError("grade A requires the input to be inside the validated domain")
        return self


class Blocked(BaseModel):
    """Returned instead of an Estimate when a result must not be shown."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    quantity_name: str = Field(min_length=1)
    domain: DomainVerdict
    explanation: str = Field(min_length=1)

    @model_validator(mode="after")
    def _must_be_blocked(self) -> Self:
        if self.domain.status is not DomainStatus.BLOCKED:
            raise ValueError("Blocked requires a BLOCKED domain verdict")
        return self


Outcome = Estimate | Blocked
