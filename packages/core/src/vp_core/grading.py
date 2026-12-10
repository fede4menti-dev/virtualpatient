"""Rule-based confidence grade ceiling (SPEC §9, W-13). Rules, not judgement at run time.

The grade of an output is the worst of these ceilings:

| Condition                                          | Best grade possible |
|----------------------------------------------------|---------------------|
| No validated model for this drug/route/population  | D                   |
| Domain rule table result (Q5)                      | as the table says   |
| Any parameter resolved to an unverified record     | C                   |
| Everything verified, validated, in domain          | A                   |

Later phases add further ceilings (for example Monte Carlo coverage); each is a named rule
with its own reason code so the UI can say exactly why a grade is what it is.
"""

from collections.abc import Sequence

from pydantic import BaseModel, ConfigDict

from vp_core.domain import DomainStatus, DomainVerdict
from vp_core.grade import Grade, GradeReason


class GradeCeiling(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    grade: Grade
    reasons: tuple[GradeReason, ...]
    blocked: bool
    """True when the domain verdict is BLOCKED: the result must not be shown as a prediction."""


def grade_ceiling(
    *,
    model_validated: bool,
    domain: tuple[DomainVerdict, Grade],
    parameters_verified: Sequence[bool],
) -> GradeCeiling:
    """Worst-of ceiling from the rules above. ``domain`` is ``DomainRuleTable.evaluate(...)``."""
    if not parameters_verified:
        raise ValueError("a prediction with no resolved parameters cannot be graded")
    grades = [Grade.A]
    reasons: list[GradeReason] = []
    if not model_validated:
        grades.append(Grade.D)
        reasons.append(
            GradeReason(code="MODEL_NOT_VALIDATED", message="no validated model for this use")
        )
    verdict, domain_grade = domain
    if verdict.status is not DomainStatus.IN:
        grades.append(domain_grade)
        reasons += [
            GradeReason(code="OUTSIDE_VALIDATED_DOMAIN", message=r) for r in verdict.reasons
        ]
    unverified = sum(1 for v in parameters_verified if not v)
    if unverified:
        grades.append(Grade.C)
        reasons.append(
            GradeReason(
                code="UNVERIFIED_PARAMETERS",
                message=f"{unverified} of {len(parameters_verified)} parameters not yet verified",
            )
        )
    return GradeCeiling(
        grade=Grade.worst(*grades),
        reasons=tuple(reasons),
        blocked=verdict.status is DomainStatus.BLOCKED,
    )
