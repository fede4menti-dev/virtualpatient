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
