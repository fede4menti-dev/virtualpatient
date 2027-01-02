"""Draft bundles: every value traceable, checked, unverified, and stable.

Covers: REQ-001, REQ-024
"""

import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from vp_evidence.drafts import CheckBasis, DraftBundle, DraftRecord, load_bundle

BUNDLE = Path(__file__).resolve().parents[3] / "kb" / "drafts" / "patient_equations.json"


def raw() -> dict:  # type: ignore[type-arg]
    return json.loads(BUNDLE.read_text(encoding="utf-8"))


def test_bundle_loads_and_every_record_has_a_source_and_locator() -> None:
    b = load_bundle(BUNDLE)
    assert b.extraction_method == "assisted"
    for r in b.records:
        assert b.source(r.source)
        assert r.source_locator.strip()


def test_ids_and_hash_are_deterministic() -> None:
    a, b = load_bundle(BUNDLE), load_bundle(BUNDLE)
    assert a.hash == b.hash
    assert [r.record_id for r in a.records] == [r.record_id for r in b.records]
    assert len({r.record_id for r in a.records}) == len(a.records)


def test_ckd_epi_coefficients_were_read_in_the_primary_text() -> None:
    b = load_bundle(BUNDLE)
    for r in b.records:
        if r.entity_ref == "ckd_epi_2021_cr":
            assert r.check is CheckBasis.PRIMARY_TEXT, r.key


def test_secondary_check_needs_two_sources() -> None:
    d = raw()
    rec = next(r for r in d["records"] if r["check"] == "secondary_sources")
    rec["secondary"] = rec["secondary"][:1]
    with pytest.raises(ValidationError, match="two secondary sources"):
        DraftBundle.model_validate(d)


def test_value_outside_its_ci_is_rejected() -> None:
    d = raw()
    rec = next(r for r in d["records"] if "ci_low" in r)
    rec["value"] = str(float(rec["ci_high"]) + 1)
    with pytest.raises(ValidationError, match="confidence interval"):
        DraftBundle.model_validate(d)


def test_unit_must_match_dimension() -> None:
    d = raw()
    d["records"][0]["unit"] = "kg"
    with pytest.raises(ValidationError):
        DraftBundle.model_validate(d)


def test_unknown_source_is_rejected() -> None:
    d = raw()
    d["records"][0]["source"] = "nowhere"
    with pytest.raises(ValidationError, match="unknown source"):
        DraftBundle.model_validate(d)


def test_non_numeric_value_is_rejected() -> None:
    d = raw()
    d["records"][0]["value"] = "about 140"
    with pytest.raises(ValidationError, match="decimal"):
        DraftBundle.model_validate(d)


def test_a_unit_spelled_out_in_words_is_rejected() -> None:
    """Covers: REQ-003

    Two records carried pint's long form, "hour * microgram / liter". pint parses it to
    exactly the same quantity as "ug*h/L", so no value was wrong; what was wrong is that no
    screen's unit formatter shortens a spelled-out name, so the Evidence screen printed
    "hour * microgram / liter" in a column whose other rows read "mcg·h/L"
    (docs/FAULT_LIST.md F-232).
    """
    d = raw()
    d["records"][0]["unit"] = "hour * microgram / liter"
    with pytest.raises(ValidationError, match="whitespace"):
        DraftBundle.model_validate(d)


def test_a_spelled_out_unit_without_spaces_is_rejected_too() -> None:
    """Covers: REQ-003

    The whitespace rule alone would let a single long word through.
    """
    d = raw()
    d["records"][0]["unit"] = "liter"
    with pytest.raises(ValidationError, match="spells out liter"):
        DraftBundle.model_validate(d)


@pytest.mark.parametrize("unit_text", ["1/day", "L/day", "mL/min", "mg*h/L", "years"])
def test_units_that_are_already_short_are_left_alone(unit_text: str) -> None:
    """Covers: REQ-003

    "day", "week" and "year" ARE the short spelling: there is no shorter one in use, so a
    rule that refuses them refuses correct records. A first version of this check did exactly
    that, to eight records that had nothing wrong with them.
    """
    # The validator is asked directly, so a refusal for some other reason (the dimension
    # check, say) cannot be mistaken for this rule firing.
    assert DraftRecord._unit_is_written_the_way_the_app_writes_it(unit_text) == unit_text
