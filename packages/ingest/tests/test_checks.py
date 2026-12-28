"""How old a value is, said in a unit the reader can picture (docs/FAULT_LIST.md F-157)."""

from dataclasses import replace
from datetime import date

from vp_ingest.checks import staleness
from vp_ingest.model import Candidate, SourceLocation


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

    Covers: REQ-089
    docs/FAULT_LIST.md F-157: "2,912,108 days old" told the reader nothing, and a reference
    date in the future produced exactly that.
    """
    out = staleness(_candidate(date(2000, 1, 1)), date(2020, 1, 1), 30)
    said = [i.message for i in out.issues if i.code == "STALE"]
    assert said, out.issues
    assert "20.0 years" in said[0], said[0]
    assert "7,305 days" in said[0], said[0]


def test_inside_two_years_the_age_stays_in_days() -> None:
    """Covers: REQ-089"""
    out = staleness(_candidate(date(2019, 1, 1)), date(2020, 1, 1), 30)
    said = [i.message for i in out.issues if i.code == "STALE"]
    assert said, out.issues
    assert "365 days old" in said[0], said[0]


def test_a_value_inside_the_threshold_is_not_flagged() -> None:
    """Covers: REQ-089"""
    out = staleness(_candidate(date(2019, 12, 20)), date(2020, 1, 1), 30)
    assert [i.code for i in out.issues] == []
