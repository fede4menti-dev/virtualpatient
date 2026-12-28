"""A typed number no measurement could produce is refused in words, not with a 500.

Serum creatinine 0 and a sub-picogram dose reached the engine, whose plain ValueError
became ``Internal Server Error``: no field named, no range given, and the result already
on screen was thrown away for a typo in an unrelated box (docs/FAULT_LIST.md F-041).

Covers: REQ-104
"""

import json
from typing import Any

import pytest

from .test_clinician import CLIENT, URL, q, request


def post(**over: Any) -> Any:
    return CLIENT.post(URL, json=request(**over))


@pytest.mark.parametrize(
    ("over", "must_say"),
    [
        ({"creatinine": q(0, "umol/L")}, "Serum creatinine 0 µmol/L"),
        ({"creatinine": q(999999, "umol/L")}, "1,000,000 µmol/L"),
        ({"dose": q(1e-9, "mg")}, "smaller than anything that can be measured"),
        ({"dose": q(500, "g")}, "larger than any single dose"),
    ],
)
def test_refused_as_a_typing_mistake(over: dict[str, Any], must_say: str) -> None:
    r = post(**over)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert must_say in detail, detail
    assert "typing mistake" in detail
    # Never the developer's words.
    for leak in ("Traceback", "ValueError", "pydantic", "Internal Server Error"):
        assert leak not in detail


def test_the_range_is_quoted_so_the_reader_can_correct_it() -> None:
    detail = post(creatinine=q(0, "umol/L")).json()["detail"]
    assert "1 to 5,000 µmol/L" in detail


def test_a_measurable_extreme_still_runs() -> None:
    """The check refuses typing mistakes, not sick patients: 500 µmol/L is a real value."""
    r = post(creatinine=q(500, "umol/L"))
    assert r.status_code in (200, 422), r.text
    if r.status_code == 422:
        # Refused for the model's validity domain, which is a different, sourced reason.
        assert "BLOCKED" in r.json()["detail"]


@pytest.mark.parametrize("field", ["age", "creatinine", "dose", "interval"])
@pytest.mark.parametrize("token", ["NaN", "Infinity", "-Infinity"])
def test_a_non_finite_number_is_refused_by_field(field: str, token: str) -> None:
    """NaN and the infinities are refused at the wire, with the field named.

    Python's JSON reader accepts those three tokens, so one could pass the plausibility
    bounds (NaN compares false against everything) and reach the engine as a bare 500 with
    no field named (docs/FAULT_LIST.md F-114).
    """
    unit = {"age": "year", "creatinine": "umol/L", "dose": "mg", "interval": "h"}[field]
    body = request(number_of_doses=2, interval=q(8, "h"))
    body[field] = {"value": token, "unit": unit}
    # The token has to go on the wire unquoted, which json.dumps will not do for a string.
    raw = json.dumps(body).replace(f'"{token}"', token)
    r = CLIENT.post(URL, content=raw, headers={"content-type": "application/json"})
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    said = detail if isinstance(detail, str) else json.dumps(detail)
    assert "not a measurable value" in said or field in said, said


def test_a_name_too_long_to_be_a_name_is_refused_without_echoing_it() -> None:
    """A 50 MB drug name was accepted and echoed back whole in the refusal.

    The screen hands that message straight to an alert, so the reader's own 50 MB of input
    came back at them (docs/FAULT_LIST.md F-118).
    """
    huge = "m" * 50_000
    r = post(drug=huge)
    assert r.status_code == 422, r.status_code
    said = json.dumps(r.json())
    assert len(said) < 2_000, len(said)
    assert "m" * 500 not in said


def test_a_body_larger_than_the_server_reads_is_refused_before_parsing() -> None:
    """Over the cap the answer is 413 and nothing is read.

    Covers: REQ-104
    """
    body = json.dumps(request())
    padding = "x" * 15_000_000
    r = CLIENT.post(
        URL,
        content=body[:-1] + f',"note":"{padding}"}}',
        headers={"content-type": "application/json"},
    )
    assert r.status_code == 413, r.status_code
    assert "larger than this server accepts" in r.json()["detail"]
    assert len(r.content) < 1_000, len(r.content)


def test_the_printed_formula_uses_the_same_typography_as_the_units_beside_it() -> None:
    """The GFR formula is read beside "mL/min/1.73 m²", so it is written the same way.

    Covers: REQ-100
    docs/FAULT_LIST.md F-136: it printed "GFR = eGFR x BSA / 1.73 m2", with an ASCII letter
    for multiply and a plain 2 for the square, one line under the superscript form.
    """
    r = CLIENT.post(URL, json=request())
    assert r.status_code == 200, r.text
    formula = r.json()["kidney"]["formula"]
    assert "×" in formula
    assert "1.73 m²" in formula
    assert " x " not in formula
    assert "m2" not in formula
