"""How old a value is, said in a unit the reader can picture (docs/FAULT_LIST.md F-157).

Covers: REQ-070
"""

from datetime import date

from vp_ingest.checks import UNITS, WHAT_IT_IS, normalise, staleness
from vp_ingest.model import Candidate, FieldName, SourceLocation


def _candidate(seen: date) -> Candidate:
    return Candidate(
        id="c1",
        name="creatinine",
        value="80",
        unit="umol/L",
        observed_on=seen,
        source=SourceLocation(
            document="labs.csv",
            locator="row 2",
            excerpt="creatinine,80,umol/L",
        ),
        extraction="structured",
        confidence=1.0,
    )


def test_a_very_old_value_is_aged_in_years_not_in_days() -> None:
    """Past two years the age is said in years, with the days kept beside it.

    Covers: REQ-070
    docs/FAULT_LIST.md F-157: "2,912,108 days old" told the reader nothing, and a reference
    date in the future produced exactly that.
    """
    out = staleness(_candidate(date(2000, 1, 1)), date(2020, 1, 1), 30)
    said = [i.message for i in out.issues if i.code == "STALE"]
    assert said, out.issues
    assert "20.0 years" in said[0], said[0]
    assert "7,305 days" in said[0], said[0]


def test_inside_two_years_the_age_stays_in_days() -> None:
    """Covers: REQ-070"""
    out = staleness(_candidate(date(2019, 1, 1)), date(2020, 1, 1), 30)
    said = [i.message for i in out.issues if i.code == "STALE"]
    assert said, out.issues
    assert "365 days old" in said[0], said[0]


def test_a_value_inside_the_threshold_is_not_flagged() -> None:
    """Covers: REQ-070"""
    out = staleness(_candidate(date(2019, 12, 20)), date(2020, 1, 1), 30)
    assert [i.code for i in out.issues] == []


def test_a_wrong_unit_is_refused_in_words_a_reviewer_can_act_on() -> None:
    """Covers: REQ-031

    The refusal read "unit 'cm' is not a [substance] / [length] ** 3", which is pint's own
    notation for a dimension: right for checking and wrong for the person reading the import
    review (docs/FAULT_LIST.md F-235).
    """
    _v, _u, issues = normalise(FieldName.CREATININE, "70", "cm")
    said = issues[0].message
    assert issues[0].code == "WRONG_DIMENSION"
    assert "serum creatinine" in said
    assert "µmol/L" in said
    assert "[" not in said, f"pint's dimension notation reached the reviewer: {said}"


def test_the_unit_named_in_that_refusal_is_the_one_the_app_actually_takes() -> None:
    """Covers: REQ-003

    WHAT_IT_IS spells the unit for a person and UNITS holds the engine's ASCII, because
    vp_ingest and vp_reporting are the same layer and cannot share a formatter. Two spellings
    of one unit drift apart unless something compares them.
    """
    same = {"µmol/L": "umol/L", "kg": "kg", "cm": "cm"}
    for name, (_what, shown) in WHAT_IT_IS.items():
        _dim, target = UNITS[name]
        assert same[shown] == target, f"{name}: the screen says {shown}, the engine wants {target}"
