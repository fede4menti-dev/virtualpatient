"""The report writes numbers and units exactly as the screen does.

Covers: REQ-103
"""

import json
from pathlib import Path

import pytest

from vp_reporting.display import number, quantity, sentence, span, unit

CASES = json.loads((Path(__file__).parent / "display_cases.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize(("value", "expected"), CASES["number"])
def test_numbers_read_as_the_screen_writes_them(value: float, expected: str) -> None:
    assert number(value) == expected


@pytest.mark.parametrize(("raw", "expected"), CASES["unit"])
def test_units_read_as_the_screen_writes_them(raw: str, expected: str) -> None:
    assert unit(raw) == expected


@pytest.mark.parametrize(("value", "raw", "expected"), CASES["quantity"])
def test_quantities_read_as_the_screen_writes_them(value: float, raw: str, expected: str) -> None:
    assert quantity(value, raw) == expected


def test_a_range_carries_its_unit() -> None:
    # A tester found "21 to 57.4" under a headline in micrograms per litre, with no unit.
    assert span(21.0, 57.4, "ug/L") == "21 to 57.4 mcg/L"


def test_micrograms_inside_a_sentence_are_rewritten() -> None:
    assert sentence("Ki 10 ug/L measured in vitro") == "Ki 10 mcg/L measured in vitro"


def test_a_value_that_is_not_a_number_says_so_rather_than_printing_nan() -> None:
    assert number(float("nan")) == "not available"
    assert number(float("inf")) == "not available"


def test_a_squared_unit_keeps_its_power() -> None:
    """pint writes "kg/m**2", and the "*" rule used to reach it first.

    Covers: REQ-099
    The patient screen printed "6800000.0 kg/m··2" (docs/FAULT_LIST.md F-117): two bugs in
    one string, the ordering here and the raw formatting at the call site.
    """
    assert unit("kg/m**2") == "kg/m²"
    assert unit("m**2") == "m²"
    assert unit("cm**3") == "cm³"
    # A genuine product still reads as one.
    assert unit("mg*h/L") == "mg·h/L"
    assert quantity(6_800_000, "kg/m**2") == "6,800,000 kg/m²"
    # No trailing zero, and a thousands separator (REQ-099).
    assert quantity(24.2, "kg/m**2") == "24.2 kg/m²"
