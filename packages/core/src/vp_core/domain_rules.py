"""Applicability-domain rule tables (Q5, confirmed by the product owner 2026-12-10).

How a gap between a patient/regimen and a model's validated domain is treated:

* The classification of each known gap (EXTRAPOLATED or BLOCKED, plus the best grade still
  allowed) is drafted with judgement at design time, written down with its rationale, and
  then frozen in a versioned table. At simulation time the table is applied mechanically:
  the same inputs always give the same verdict, and there is no AI call.
* Any gap the table does not list is BLOCKED ("if in doubt, count it as blocked").
* Each table has a content hash that goes into the reproducibility snapshot.

Gap codes are UPPER_SNAKE identifiers produced by the domain checks of each model, for
example ``AGE_BELOW_VALIDATED_RANGE``.
"""

from collections.abc import Iterable
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from vp_core.canonical import canonical_hash
from vp_core.domain import DomainStatus, DomainVerdict
from vp_core.grade import Grade

UNLISTED_GAP_REASON = "not classified in the domain rule table (Q5: if in doubt, blocked)"


class DomainRule(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    gap: str = Field(pattern=r"^[A-Z][A-Z0-9_]*$")
    status: DomainStatus
    best_grade: Grade
    """The best confidence grade still possible when this gap is present."""
    rationale: str = Field(min_length=1)
    """Why this classification: the reasoning a reviewer can audit."""

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.status is DomainStatus.IN:
            raise ValueError("a rule describes a gap; IN is not a gap status")
        if self.status is DomainStatus.BLOCKED and self.best_grade is not Grade.D:
            raise ValueError("a BLOCKED gap must cap the grade at D")
        if self.status is DomainStatus.EXTRAPOLATED and self.best_grade is Grade.A:
            raise ValueError("an extrapolation can never keep grade A (SPEC §9)")
        return self


class DomainRuleTable(BaseModel):
    """The frozen gap classification for one model version."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    model_id: str = Field(min_length=1)
    version: str = Field(min_length=1)
    rules: tuple[DomainRule, ...]

    @model_validator(mode="after")
    def _unique(self) -> Self:
        gaps = [r.gap for r in self.rules]
        if len(gaps) != len(set(gaps)):
            raise ValueError("each gap code may appear only once in a table")
        return self

    @property
    def hash(self) -> str:
        return canonical_hash(self.model_dump(mode="json"))

    def evaluate(self, gaps: Iterable[str]) -> tuple[DomainVerdict, Grade]:
        """Apply the table. Returns the verdict and the best grade still possible.

        No gaps: in domain, best grade A. Unlisted gap: BLOCKED, grade D.
        """
        by_gap = {r.gap: r for r in self.rules}
        verdicts = [DomainVerdict.inside()]
        grades = [Grade.A]
        for gap in dict.fromkeys(gaps):
            rule = by_gap.get(gap)
            if rule is None:
                verdicts.append(
                    DomainVerdict(
                        status=DomainStatus.BLOCKED, reasons=(f"{UNLISTED_GAP_REASON} [{gap}]",)
                    )
                )
                grades.append(Grade.D)
            else:
                verdicts.append(
                    DomainVerdict(status=rule.status, reasons=(f"{rule.rationale} [{gap}]",))
                )
                grades.append(rule.best_grade)
        return DomainVerdict.combine(*verdicts), Grade.worst(*grades)
