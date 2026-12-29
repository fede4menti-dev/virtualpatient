"""The saved report states an out-of-range input, as the screen does (F-205).

Covers: REQ-003, REQ-031
"""

import re
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from vp_api.app import create_app
from vp_api.ranges import WORDING, RangeOut, outside_notes
from vp_api.settings import Settings

DRAFTS = Path(__file__).resolve().parents[3] / "kb" / "drafts"
CLIENT = TestClient(
    create_app(
        Settings(
            oidc_issuer="i",
            oidc_audience="a",
            oidc_jwks_url="http://x/jwks",
            demo_mode=True,
            draft_bundle=str(DRAFTS / "patient_equations.json"),
            physiology_bundle=str(DRAFTS / "physiology_adult_reference.json"),
            drug_bundle=str(DRAFTS / "drug_midazolam.json"),
            reference_bundle=str(DRAFTS / "reference_intervals.json"),
        ),
        resolve_key=lambda _t: None,  # type: ignore[arg-type,return-value]
    )
)


def _report(creatinine: float) -> str:
    body: dict[str, Any] = {
        "sex": "female",
        "age": {"value": 50, "unit": "year"},
        "creatinine": {"value": creatinine, "unit": "umol/L"},
        "exclusions": [],
        "confirmed_none": True,
        "drug": "midazolam",
        "route": "iv_bolus",
        "dose": {"value": 2, "unit": "mg"},
        "number_of_doses": 1,
    }
    r = CLIENT.post("/api/v1/demo/clinician/report", json=body)
    assert r.status_code == 200, r.text
    return r.text


def test_the_saved_report_says_a_creatinine_is_far_outside_the_usual_range() -> None:
    """The whole point of F-205: the file, read away from the form, says it too."""
    page = _report(3000)
    assert "Serum creatinine: 3,000" in page
    assert WORDING["reference"] in page
    assert "49 to 90" in page


def test_the_saved_report_stays_quiet_about_an_ordinary_creatinine() -> None:
    assert WORDING["reference"] not in _report(80)


FIELD_TSX = Path(__file__).resolve().parents[3] / "apps/web/src/ui/Field.tsx"


def test_the_wording_is_the_same_on_the_screen_and_in_the_report() -> None:
    """Two copies of a sentence drift apart; this reads the screen's and compares.

    The report is built on the server and the box is drawn in the browser, so the words
    live twice. The vocabulary test in vp_evidence was written after exactly this kind of
    pair had quietly diverged (F-200), so the pair is held together by a test from the
    start this time.
    """
    text = FIELD_TSX.read_text(encoding="utf-8")
    block = text.split("const WORDING")[1].split("};")[0]
    on_screen = {
        kind: " ".join(sentence.split())
        for kind, sentence in re.findall(r'(\w+):\s*\n?\s*"([^"]+)"', block)
    }
    assert on_screen, "could not read the screen's wording out of Field.tsx"
    assert on_screen == {k: " ".join(v.split()) for k, v in WORDING.items()}


def _range(**kw: object) -> RangeOut:
    base = {
        "kind": "reference",
        "label": "Usual adult range",
        "low": 49.0,
        "high": 90.0,
        "unit": "umol/L",
        "qualifier": "women",
        "source": "A made-up source (2026)",
        "source_locator": "Table 1",
    }
    return RangeOut(**{**base, **kw})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("value", "expected"),
    [(80.0, 0), (3000.0, 1), (49.0, 0), (90.0, 0), (48.9, 1)],
)
def test_a_value_outside_the_usual_range_is_written_down(value: float, expected: int) -> None:
    assert len(outside_notes([_range()], value, "umol/L", qualifier="women")) == expected


def test_the_note_names_the_value_and_the_range_in_the_screens_words() -> None:
    (note,) = outside_notes([_range()], 3000.0, "umol/L", qualifier="women")
    assert "3,000" in note
    assert WORDING["reference"] in note
    assert "49 to 90 \u00b5mol/L (women)" in note


def test_a_bound_in_another_unit_is_not_judged() -> None:
    """SPEC \u00a714: no silent unit conversion. A bound in mg/dL says nothing about \u00b5mol/L."""
    other = _range(unit="mg/dL", low=0.5, high=1.1)
    assert outside_notes([other], 3000.0, "umol/L", qualifier="women") == []


def test_the_other_sexs_interval_is_left_alone() -> None:
    men = _range(qualifier="men", low=64.0, high=104.0)
    women = _range()
    notes = outside_notes([men, women], 95.0, "umol/L", qualifier="women")
    assert len(notes) == 1
    assert "49 to 90" in notes[0]


def test_nothing_to_compare_against_says_nothing() -> None:
    assert outside_notes([], 1.0, "mg") == []
    assert outside_notes([_range(low=None, high=None)], 1.0, "umol/L") == []
