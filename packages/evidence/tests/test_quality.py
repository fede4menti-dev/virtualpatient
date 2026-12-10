from vp_evidence.quality import QualityGrade, Score


def test_worst_axis_wins() -> None:
    g = QualityGrade(
        study_design=Score.STRONG, population_match=Score.LIMITED, extraction_precision=Score.GOOD
    )
    assert g.overall is Score.LIMITED
    assert g.code == "Q3 (D1-P3-E2)"
