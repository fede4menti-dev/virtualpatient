"""Applicability-domain verdicts (SPEC rule 3, DES-020).

Out-of-domain use never clamps: it produces a verdict the caller must handle.
Product-owner decision Q5: anything not explicitly classified is BLOCKED.
"""

from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator


class DomainStatus(StrEnum):
    IN = "in_domain"
    EXTRAPOLATED = "extrapolated_not_validated"
    BLOCKED = "blocked"


class DomainVerdict(BaseModel):
    """Result of checking an input context against a model's validated domain."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    status: DomainStatus
    reasons: tuple[str, ...] = ()

    @model_validator(mode="after")
    def _reasons_match_status(self) -> Self:
        if self.status is DomainStatus.IN and self.reasons:
            raise ValueError("an in-domain verdict must not carry extrapolation reasons")
        if self.status is not DomainStatus.IN and not self.reasons:
            raise ValueError(f"a {self.status.value} verdict must state at least one reason")
        if any(not r.strip() for r in self.reasons):
            raise ValueError("reasons must be non-empty strings")
        return self

    @classmethod
    def inside(cls) -> "DomainVerdict":
        return cls(status=DomainStatus.IN)

    @classmethod
    def combine(cls, *verdicts: "DomainVerdict") -> "DomainVerdict":
        """Worst status wins; reasons from all non-IN verdicts are kept, in order, deduplicated."""
        if not verdicts:
            raise ValueError("combine() needs at least one verdict")
        order = [DomainStatus.IN, DomainStatus.EXTRAPOLATED, DomainStatus.BLOCKED]
        status = max((v.status for v in verdicts), key=order.index)
        reasons = tuple(dict.fromkeys(r for v in verdicts for r in v.reasons))
        return cls(status=status, reasons=reasons)
