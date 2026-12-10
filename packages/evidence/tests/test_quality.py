"""Evidence source quality grading (Q7).

Covers: REQ-023
"""

import pytest

from vp_evidence.quality import (
    Integrity,
    PublicationStatus,
    QualityGrade,
    Score,
    SourceExcludedError,
)


def grade(**kw: object) -> QualityGrade:
    base: dict[str, object] = {
        "study_design": Score.STRONG,
        "population_match": Score.STRONG,
        "extraction_precision": Score.STRONG,
        "corroboration": Score.STRONG,
        "independence": Score.STRONG,
        "integrity": Integrity(
            status=PublicationStatus.REGULATORY_REVIEW,
            conflict_of_interest_disclosed=True,
            checked_on="2026-12-10",
        ),
    }
    base.update(kw)
    return QualityGrade.model_validate(base)


def test_best_case() -> None:
    assert grade().code == "Q1 (D1-P1-E1-C1-I1-T1)"


def test_worst_axis_wins() -> None:
    assert grade(corroboration=Score.WEAK).overall is Score.WEAK


def test_retracted_is_excluded() -> None:
    g = grade(
        integrity=Integrity(
            status=PublicationStatus.RETRACTED,
            conflict_of_interest_disclosed=True,
            checked_on="2026-12-10",
        )
    )
    with pytest.raises(SourceExcludedError):
        _ = g.overall


def test_undisclosed_conflict_caps_trust() -> None:
    i = Integrity(
        status=PublicationStatus.REGULATORY_REVIEW,
        conflict_of_interest_disclosed=False,
        checked_on="2026-12-10",
    )
    assert i.score is Score.LIMITED


def test_preprint_and_concern() -> None:
    pre = Integrity(
        status=PublicationStatus.NOT_PEER_REVIEWED,
        conflict_of_interest_disclosed=True,
        checked_on="2026-12-10",
    )
    eoc = Integrity(
        status=PublicationStatus.EXPRESSION_OF_CONCERN,
        conflict_of_interest_disclosed=True,
        checked_on="2026-12-10",
    )
    assert pre.score is Score.LIMITED
    assert eoc.score is Score.WEAK
