"""Q5 domain rule tables and the rule-based grade ceiling (W-13).

Covers: REQ-004, REQ-052
"""

import pytest
from pydantic import ValidationError

from vp_core import (
    UNLISTED_GAP_REASON,
    DomainRule,
    DomainRuleTable,
    DomainStatus,
    DomainVerdict,
    Grade,
    grade_ceiling,
)

TABLE = DomainRuleTable(
    model_id="test-model",
    version="1",
    rules=(
        DomainRule(
            gap="MILD_EXTRAPOLATION",
            status=DomainStatus.EXTRAPOLATED,
            best_grade=Grade.B,
            rationale="test rule",
        ),
        DomainRule(
            gap="SEVERE_GAP", status=DomainStatus.BLOCKED, best_grade=Grade.D, rationale="test rule"
        ),
    ),
)


def test_no_gaps_is_in_domain_grade_a() -> None:
    verdict, grade = TABLE.evaluate([])
    assert verdict.status is DomainStatus.IN
    assert grade is Grade.A


def test_listed_extrapolation() -> None:
    verdict, grade = TABLE.evaluate(["MILD_EXTRAPOLATION"])
    assert verdict.status is DomainStatus.EXTRAPOLATED
    assert grade is Grade.B


def test_unlisted_gap_is_blocked() -> None:
    """Q5: if in doubt, blocked."""
    verdict, grade = TABLE.evaluate(["SOMETHING_NOBODY_CLASSIFIED"])
    assert verdict.status is DomainStatus.BLOCKED
    assert grade is Grade.D
    assert UNLISTED_GAP_REASON in verdict.reasons[0]


def test_worst_gap_wins_and_is_deterministic() -> None:
    a = TABLE.evaluate(["MILD_EXTRAPOLATION", "SEVERE_GAP"])
    b = TABLE.evaluate(["SEVERE_GAP", "MILD_EXTRAPOLATION", "SEVERE_GAP"])
    assert a[0].status is DomainStatus.BLOCKED
    assert a[1] is Grade.D
    assert set(a[0].reasons) == set(b[0].reasons)


def test_table_hash_changes_with_content() -> None:
    other = TABLE.model_copy(update={"version": "2"})
    assert TABLE.hash != other.hash
    assert TABLE.hash == DomainRuleTable.model_validate(TABLE.model_dump()).hash


@pytest.mark.parametrize(
    ("status", "grade"),
    [
        (DomainStatus.BLOCKED, Grade.C),
        (DomainStatus.EXTRAPOLATED, Grade.A),
        (DomainStatus.IN, Grade.A),
    ],
)
def test_inconsistent_rules_rejected(status: DomainStatus, grade: Grade) -> None:
    with pytest.raises(ValidationError):
        DomainRule(gap="X", status=status, best_grade=grade, rationale="r")


def test_duplicate_gap_rejected() -> None:
    r = TABLE.rules[0]
    with pytest.raises(ValidationError):
        DomainRuleTable(model_id="m", version="1", rules=(r, r))


def test_grade_all_good_is_a() -> None:
    g = grade_ceiling(model_validated=True, domain=TABLE.evaluate([]), parameters_verified=[True])
    assert g.grade is Grade.A
    assert g.reasons == ()
    assert not g.blocked


def test_unverified_caps_at_c() -> None:
    g = grade_ceiling(
        model_validated=True, domain=TABLE.evaluate([]), parameters_verified=[True, False]
    )
    assert g.grade is Grade.C
    assert g.reasons[0].code == "UNVERIFIED_PARAMETERS"


def test_unvalidated_model_is_d_and_blocked_flag_follows_domain() -> None:
    g = grade_ceiling(model_validated=False, domain=TABLE.evaluate([]), parameters_verified=[True])
    assert g.grade is Grade.D
    assert not g.blocked
    g = grade_ceiling(
        model_validated=True, domain=TABLE.evaluate(["SEVERE_GAP"]), parameters_verified=[True]
    )
    assert g.blocked


def test_no_parameters_rejected() -> None:
    with pytest.raises(ValueError, match="no resolved parameters"):
        grade_ceiling(model_validated=True, domain=TABLE.evaluate([]), parameters_verified=[])


def test_domain_inside_unchanged() -> None:
    assert DomainVerdict.inside().status is DomainStatus.IN
