"""A refused request reads as a sentence in the screen's units, never as a library dump.

The expert screens used to show the reader pydantic's own apparatus, Python repr and a
pydantic.dev URL included, and quoted fractions for boxes labelled in percent: "fu must be
within (0, 1], got 1.5" after the reader typed 150 (docs/FAULT_LIST.md F-058, F-059).

Covers: REQ-105
"""

import pytest

from vp_api import messages
from vp_api.messages import plain

PYDANTIC_DUMP = (
    "1 validation error for Perpetration\n"
    "Value error, Ki must be greater than zero "
    "[type=value_error, input_value={'enzyme': 'CYP3A', 'ki': 0.0}, input_type=dict]\n"
    "For further information visit https://errors.pydantic.dev/2.14/v/value_error"
)


def test_nothing_of_the_library_reaches_the_reader() -> None:
    said = plain(PYDANTIC_DUMP)
    assert said == "Ki must be greater than zero"
    for leak in ("pydantic", "type=value_error", "input_value", "input_type", "validation error"):
        assert leak not in said


def test_a_fraction_is_restated_in_the_percent_the_screen_shows() -> None:
    said = plain(
        "simulation failed: 1 validation error for DrugDisposition Value error, "
        "fu must be within (0, 1], got 1.5 [type=value_error]"
    )
    assert said == (
        "simulation failed: Fraction unbound in plasma must be above 0% and at most 100%; "
        "you entered 150%"
    )
    assert "1.5" not in said


@pytest.mark.parametrize(
    "already_plain",
    [
        "the time between doses must be positive",
        "eGFR 12 mL/min/1.73m^2 is outside the range this equation covers",
        "give the infusion duration with the infusion route only",
    ],
)
def test_a_sentence_that_is_already_plain_is_left_alone(already_plain: str) -> None:
    assert plain(already_plain) == already_plain


def test_an_unrecognised_message_is_passed_through_not_guessed_at() -> None:
    """A mangled sentence the reader can act on beats a tidy one that hides the cause."""
    assert plain("solver did not converge after 500 steps") == (
        "solver did not converge after 500 steps"
    )


def test_a_refusal_names_the_field_it_is_about() -> None:
    """Three missing fields read as three named fields, not "Field required" three times.

    Covers: REQ-105
    """
    assert messages.named({"loc": ["body", "creatinine"], "msg": "Field required"}) == (
        "Creatinine is needed."
    )
    assert messages.named(
        {"loc": ["body", "tdm", "levels", 1, "time"], "msg": "Field required"}
    ) == ("Tdm, levels, item 2, time is needed.")
    said = messages.named(
        {"loc": ["body", "dose"], "msg": "Input should be greater than 0 [type=greater_than]"}
    )
    assert said.startswith("Dose: ")
    assert "type=" not in said
    # No field path: the sentence stands on its own rather than gaining a stray colon.
    assert messages.named({"loc": ["body"], "msg": "Field required"}) == "Field required"


def test_field_path_drops_the_body_and_counts_from_one() -> None:
    """Covers: REQ-105"""
    assert messages.field_path(["body", "number_of_doses"]) == "number of doses"
    assert messages.field_path(["body", "levels", 0, "value"]) == "levels, item 1, value"
    assert messages.field_path(["body"]) == ""
