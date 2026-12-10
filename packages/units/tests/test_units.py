"""Tests for vp_units (P0-05, DES-001).

The numbers here are arbitrary test magnitudes, not physiological values.

Covers: REQ-010
"""

import math

import numpy as np
import pint
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import BaseModel, ValidationError

import vp_units as u
from vp_units.registry import check_quantity

finite = st.floats(allow_nan=False, allow_infinity=False, min_value=-1e12, max_value=1e12)
positive = st.floats(min_value=1e-9, max_value=1e9, allow_nan=False, allow_infinity=False)


class Dose(BaseModel):
    amount: u.Mass
    conc: u.MassConcentration


# ---- construction ----


def test_quantity_checks_dimension() -> None:
    q = u.quantity(5, "mg", u.Dimension.MASS)
    assert q.to("g").magnitude == pytest.approx(0.005)
    with pytest.raises(u.DimensionError):
        u.quantity(5, "mL", u.Dimension.MASS)


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_non_finite_rejected(bad: float) -> None:
    with pytest.raises(u.NonFiniteQuantityError):
        u.quantity(bad, "mg")


@pytest.mark.parametrize("bad", [True, "5", None, [1.0]])
def test_non_numeric_value_rejected(bad: object) -> None:
    with pytest.raises(u.DimensionError):
        u.quantity(bad, "mg")  # type: ignore[arg-type]


@pytest.mark.parametrize("bad", ["", "  ", "furlong", "mg/", "mL/min/(1.73 m**2)", "mcg", "U"])
def test_bad_unit_strings_rejected(bad: str) -> None:
    with pytest.raises(u.UnitParseError):
        u.quantity(1, bad)


def test_foreign_registry_rejected() -> None:
    other = pint.UnitRegistry()
    with pytest.raises(u.DimensionError):
        check_quantity(other.Quantity(1, "mg"), u.Dimension.MASS)


@pytest.mark.parametrize(
    ("unit", "dim"),
    [
        ("mg/L", u.Dimension.MASS_CONCENTRATION),
        ("µg/mL", u.Dimension.MASS_CONCENTRATION),
        ("ug/mL", u.Dimension.MASS_CONCENTRATION),
        ("nmol/L", u.Dimension.MOLAR_CONCENTRATION),
        ("mL/min", u.Dimension.VOLUMETRIC_FLOW),
        ("L/h", u.Dimension.VOLUMETRIC_FLOW),
        ("1/h", u.Dimension.RATE),
        ("g/mol", u.Dimension.MOLECULAR_WEIGHT),
        ("mg/h", u.Dimension.MASS_RATE),
        ("%", u.Dimension.DIMENSIONLESS),
        ("IU", u.Dimension.BIOLOGICAL_ACTIVITY),
        ("yr", u.Dimension.TIME),
        ("m**2", u.Dimension.AREA),
    ],
)
def test_common_clinical_units_parse_to_right_dimension(unit: str, dim: u.Dimension) -> None:
    u.quantity(1, unit, dim)


def test_iu_not_convertible_to_mass() -> None:
    with pytest.raises(pint.errors.DimensionalityError):
        u.quantity(1, "IU").to("mg")


def test_exact_time_conversions() -> None:
    assert u.quantity(1, "h").to("min").magnitude == 60
    assert u.quantity(1, "d").to("h").magnitude == 24
    assert u.quantity(1, "L/h").to("mL/min").magnitude == pytest.approx(1000 / 60)


def test_registry_fingerprint_stable() -> None:
    assert u.registry_fingerprint() == u.registry_fingerprint()
    assert len(u.registry_fingerprint()) == 64


# ---- pydantic ----


def test_pydantic_accepts_value_unit_objects() -> None:
    d = Dose.model_validate(
        {"amount": {"value": 5, "unit": "mg"}, "conc": {"value": 2, "unit": "mg/L"}}
    )
    assert d.amount.to("mg").magnitude == 5


@pytest.mark.parametrize("bad", [5, 5.0, "5 mg", {"value": 5}, {"value": 5, "unit": "mg", "x": 1}])
def test_pydantic_rejects_bare_or_malformed(bad: object) -> None:
    with pytest.raises(ValidationError):
        Dose.model_validate({"amount": bad, "conc": {"value": 1, "unit": "mg/L"}})


def test_pydantic_rejects_wrong_dimension() -> None:
    with pytest.raises(ValidationError):
        Dose.model_validate(
            {"amount": {"value": 5, "unit": "mL"}, "conc": {"value": 1, "unit": "mg/L"}}
        )


@given(value=finite, unit=st.sampled_from(["mg", "g", "kg", "µg", "ng"]))
def test_pydantic_round_trip(value: float, unit: str) -> None:
    d = Dose(amount=u.quantity(value, unit), conc=u.quantity(1, "mg/L"))
    back = Dose.model_validate_json(d.model_dump_json())
    assert back.amount.units == d.amount.units
    assert back.amount.magnitude == d.amount.magnitude


def test_json_schema_has_value_and_unit() -> None:
    schema = Dose.model_json_schema()
    amount = schema["properties"]["amount"]
    assert amount["required"] == ["value", "unit"]


# ---- conversions ----


@given(mass=positive, mw=positive)
def test_mass_amount_round_trip(mass: float, mw: float) -> None:
    m = u.quantity(mass, "mg")
    w = u.quantity(mw, "g/mol")
    back = u.amount_to_mass(u.mass_to_amount(m, w), w).to("mg").magnitude
    assert back == pytest.approx(mass, rel=1e-12)


@pytest.mark.parametrize("mw", [0.0, -1.0])
def test_non_positive_mw_rejected(mw: float) -> None:
    with pytest.raises(u.DimensionError):
        u.mass_to_amount(u.quantity(1, "mg"), u.quantity(mw, "g/mol"))


def test_conversion_requires_right_dimensions() -> None:
    with pytest.raises(u.DimensionError):
        u.mass_to_amount(u.quantity(1, "mL"), u.quantity(1, "g/mol"))
    with pytest.raises(u.DimensionError):
        u.mass_to_amount(u.quantity(1, "mg"), u.quantity(1, "g"))


# ---- arrays ----


def test_quantity_array_checks() -> None:
    a = u.quantity_array(np.array([0.0, 1.0, 2.0]), "mg/L", u.Dimension.MASS_CONCENTRATION)
    assert a.to("µg/mL").magnitude.tolist() == [0.0, 1.0, 2.0]
    with pytest.raises(ValueError, match="read-only"):
        a.magnitude[0] = 5.0
    with pytest.raises(u.NonFiniteQuantityError):
        u.quantity_array(np.array([1.0, np.nan]), "mg")
    with pytest.raises(u.DimensionError):
        u.quantity_array(np.array([1.0]), "mg", u.Dimension.VOLUME)
    with pytest.raises(u.DimensionError):
        u.quantity_array(np.zeros((2, 2)), "mg")


# ---- indexed values (W-4) ----


def test_indexed_to_absolute() -> None:
    # 90 mL/min per 1.73 m² in a patient with BSA 2.0 m²: 90 · 2.0 / 1.73
    x = u.IndexedQuantity(value=u.quantity(90, "mL/min"), reference_bsa=u.quantity(1.73, "m**2"))
    assert x.to_absolute(u.quantity(2.0, "m**2")).to("mL/min").magnitude == pytest.approx(
        90 * 2.0 / 1.73
    )
    assert "per" in x.describe()


def test_indexed_rejects_bad_bsa() -> None:
    with pytest.raises(ValidationError):
        u.IndexedQuantity(value=u.quantity(90, "mL/min"), reference_bsa=u.quantity(1.73, "kg"))
    with pytest.raises(ValidationError):
        u.IndexedQuantity(value=u.quantity(90, "mL/min"), reference_bsa=u.quantity(0, "m**2"))
    x = u.IndexedQuantity(value=u.quantity(90, "mL/min"), reference_bsa=u.quantity(1.73, "m**2"))
    with pytest.raises(u.DimensionError):
        x.to_absolute(u.quantity(70, "kg"))
