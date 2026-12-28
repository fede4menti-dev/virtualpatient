"""Derived physiology equations: textbook values, units, domain rules, properties.

Expected values are computed here independently, with the published coefficients typed in
from the sources (SPEC §14: tests first, independent check). If a coefficient record changes,
these tests fail on purpose: a coefficient change must be a reviewed evidence change.

Covers: REQ-031, REQ-004
"""

import math
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vp_core import DomainStatus, Grade
from vp_evidence.drafts import load_bundle
from vp_patient.coefficients import DraftBundleSource, MissingCoefficientError
from vp_patient.equations import (
    OutsideValidityError,
    bmi,
    bsa_mosteller,
    creatinine_clearance_cockcroft_gault,
    egfr_as_printed_wei_2022,
    egfr_ckd_epi_2021_cr,
    ffm_janmahasatian,
    qtc_fridericia,
)
from vp_units import Dimension
from vp_units import quantity as q

BUNDLE = Path(__file__).resolve().parents[3] / "kb" / "drafts" / "patient_equations.json"
SRC = DraftBundleSource(load_bundle(BUNDLE))


def ckd_epi_reference(scr_mg_dl: float, age_y: float, female: bool) -> float:
    """Inker 2021 Table 2, eGFRcr(AS), typed in independently."""
    k, a1 = (0.7, -0.241) if female else (0.9, -0.302)
    r = scr_mg_dl / k
    e = 142 * min(r, 1) ** a1 * max(r, 1) ** -1.200 * 0.9938**age_y
    return e * 1.012 if female else e


# ---- textbook values ------------------------------------------------------------------


def test_bsa_mosteller_value() -> None:
    d = bsa_mosteller(q(170, "cm"), q(70, "kg"), SRC)
    assert d.value.to("m**2").magnitude == pytest.approx(math.sqrt(170 * 70 / 3600), rel=1e-12)


def test_ffm_janmahasatian_values() -> None:
    bmi_v = 70 / 1.7**2
    male = ffm_janmahasatian(q(170, "cm"), q(70, "kg"), q(40, "year"), "male", SRC)
    female = ffm_janmahasatian(q(170, "cm"), q(70, "kg"), q(40, "year"), "female", SRC)
    assert male.value.to("kg").magnitude == pytest.approx(9270 * 70 / (6680 + 216 * bmi_v))
    assert female.value.to("kg").magnitude == pytest.approx(9270 * 70 / (8780 + 244 * bmi_v))


@pytest.mark.parametrize(
    ("scr", "age", "sex"),
    [(1.0, 50, "male"), (0.6, 60, "female"), (0.7, 30, "female"), (2.5, 75, "male")],
)
def test_egfr_matches_published_formula(scr: float, age: float, sex: str) -> None:
    d = egfr_ckd_epi_2021_cr(q(scr, "mg/dL"), q(age, "year"), sex, SRC, acute_care=False)  # type: ignore[arg-type]
    assert d.value.to("mL/min").magnitude == pytest.approx(
        ckd_epi_reference(scr, age, sex == "female"), rel=1e-12
    )
    assert d.reference_bsa is not None
    assert d.reference_bsa.to("m**2").magnitude == pytest.approx(1.73)


def test_egfr_worked_example() -> None:
    """50-year-old man, Scr 1.0 mg/dL: 142 · (1/0.9)^-1.2 · 0.9938^50 = 91.69 mL/min/1.73 m²."""
    d = egfr_ckd_epi_2021_cr(q(1.0, "mg/dL"), q(50, "year"), "male", SRC, acute_care=False)
    assert d.value.to("mL/min").magnitude == pytest.approx(91.69, abs=0.01)


def test_qtc_fridericia_value() -> None:
    d = qtc_fridericia(q(400, "ms"), q(0.8, "s"), SRC)
    assert d.value.to("ms").magnitude == pytest.approx(400 / 0.8 ** (1 / 3), rel=1e-12)


def test_bmi_definition() -> None:
    assert bmi(q(1.7, "m"), q(70, "kg")).magnitude == pytest.approx(70 / 1.7**2)


# ---- units ----------------------------------------------------------------------------


def test_uk_creatinine_units_give_the_same_egfr() -> None:
    """UK labs report umol/L; the source's own factor (88.4) converts it, never a guess."""
    mg = egfr_ckd_epi_2021_cr(q(1.1, "mg/dL"), q(62, "year"), "female", SRC, acute_care=False)
    um = egfr_ckd_epi_2021_cr(
        q(1.1 * 88.4, "umol/L"), q(62, "year"), "female", SRC, acute_care=False
    )
    assert um.value.magnitude == pytest.approx(mg.value.magnitude, rel=1e-12)
    conv = SRC.get("ckd_epi_2021_cr.creatinine_conversion", Dimension.AMOUNT_PER_MASS)
    assert conv.ref in um.records
    assert conv.ref not in mg.records


def test_input_units_do_not_change_results() -> None:
    a = bsa_mosteller(q(170, "cm"), q(70, "kg"), SRC)
    b = bsa_mosteller(q(1.7, "m"), q(70000, "g"), SRC)
    assert a.value.to("m**2").magnitude == pytest.approx(b.value.to("m**2").magnitude, rel=1e-12)
    c = qtc_fridericia(q(0.4, "s"), q(800, "ms"), SRC)
    d = qtc_fridericia(q(400, "ms"), q(0.8, "s"), SRC)
    assert c.value.to("ms").magnitude == pytest.approx(d.value.to("ms").magnitude, rel=1e-12)


def test_wrong_dimension_is_rejected() -> None:
    with pytest.raises(Exception, match=r"(?i)dimension"):
        bsa_mosteller(q(70, "kg"), q(170, "cm"), SRC)
    with pytest.raises(Exception, match=r"(?i)dimension"):
        egfr_ckd_epi_2021_cr(q(1, "mg"), q(50, "year"), "male", SRC, acute_care=False)


@pytest.mark.parametrize("bad", [0, -1])
def test_non_positive_inputs_are_rejected(bad: float) -> None:
    with pytest.raises(ValueError, match="greater than zero"):
        bsa_mosteller(q(bad, "cm"), q(70, "kg"), SRC)
    with pytest.raises(ValueError, match="greater than zero"):
        egfr_ckd_epi_2021_cr(q(bad, "mg/dL"), q(50, "year"), "male", SRC, acute_care=False)


# ---- applicability domain (Q5) and grades ----------------------------------------------


def test_egfr_blocked_below_18() -> None:
    with pytest.raises(OutsideValidityError, match="AGE_BELOW_VALIDATED_RANGE") as e:
        egfr_ckd_epi_2021_cr(q(0.5, "mg/dL"), q(17, "year"), "male", SRC, acute_care=False)
    assert e.value.verdict.status is DomainStatus.BLOCKED


def test_egfr_at_exactly_18_is_allowed() -> None:
    d = egfr_ckd_epi_2021_cr(q(0.5, "mg/dL"), q(18, "year"), "male", SRC, acute_care=False)
    assert d.verdict.status is DomainStatus.IN


def test_egfr_blocked_in_acute_care() -> None:
    with pytest.raises(OutsideValidityError, match="ACUTE_CARE_SETTING"):
        egfr_ckd_epi_2021_cr(q(1, "mg/dL"), q(50, "year"), "male", SRC, acute_care=True)


@pytest.mark.parametrize(
    ("height_cm", "weight_kg", "age_y", "gap"),
    [
        (170, 70, 17, "AGE_BELOW_VALIDATED_RANGE"),
        (170, 70, 83, "AGE_ABOVE_VALIDATED_RANGE"),
        (170, 40, 40, "WEIGHT_BELOW_VALIDATED_RANGE"),
        (200, 220, 40, "WEIGHT_ABOVE_VALIDATED_RANGE"),
        (190, 60, 40, "BMI_BELOW_VALIDATED_RANGE"),
        (150, 160, 40, "BMI_ABOVE_VALIDATED_RANGE"),
    ],
)
def test_ffm_blocked_outside_development_data(
    height_cm: float, weight_kg: float, age_y: float, gap: str
) -> None:
    with pytest.raises(OutsideValidityError, match=gap):
        ffm_janmahasatian(q(height_cm, "cm"), q(weight_kg, "kg"), q(age_y, "year"), "male", SRC)


def test_range_not_stated_is_extrapolated_grade_c() -> None:
    d = bsa_mosteller(q(170, "cm"), q(70, "kg"), SRC)
    assert d.verdict.status is DomainStatus.EXTRAPOLATED
    assert d.ceiling.grade is Grade.C
    assert "RANGE_NOT_STATED_IN_SOURCE" in d.verdict.reasons[0]


def test_draft_coefficients_cap_grade_at_c() -> None:
    d = egfr_ckd_epi_2021_cr(q(1, "mg/dL"), q(50, "year"), "male", SRC, acute_care=False)
    assert d.verdict.status is DomainStatus.IN
    assert d.ceiling.grade is Grade.C
    assert [r.code for r in d.ceiling.reasons] == ["UNVERIFIED_PARAMETERS"]


def test_every_record_used_is_listed() -> None:
    d = egfr_ckd_epi_2021_cr(q(0.6, "mg/dL"), q(60, "year"), "female", SRC, acute_care=False)
    keys = [
        "intercept",
        "kappa_female",
        "a1_female",
        "a2",
        "age_base",
        "female_factor",
        "reference_bsa",
        "validity_age_min",
    ]
    bundle = load_bundle(BUNDLE)
    expected = {bundle.record(f"ckd_epi_2021_cr.{k}").ref for k in keys}
    assert set(d.records) == expected


def test_missing_coefficient_never_defaults() -> None:
    class Empty:
        def get(self, key: str, dimension: object) -> object:
            raise MissingCoefficientError(key)

    with pytest.raises(MissingCoefficientError):
        bsa_mosteller(q(170, "cm"), q(70, "kg"), Empty())  # type: ignore[arg-type]


# ---- properties -------------------------------------------------------------------------

scr_mg_dl = st.floats(min_value=0.2, max_value=15)
ages = st.floats(min_value=18, max_value=100)


@settings(max_examples=200, deadline=None)
@given(scr=scr_mg_dl, age=ages, female=st.booleans())
def test_egfr_falls_as_creatinine_rises(scr: float, age: float, female: bool) -> None:
    sex = "female" if female else "male"
    lo = egfr_ckd_epi_2021_cr(q(scr, "mg/dL"), q(age, "year"), sex, SRC, acute_care=False)
    hi = egfr_ckd_epi_2021_cr(q(scr * 1.01, "mg/dL"), q(age, "year"), sex, SRC, acute_care=False)
    assert hi.value < lo.value


@settings(max_examples=200, deadline=None)
@given(scr=scr_mg_dl, age=st.floats(min_value=18, max_value=99), female=st.booleans())
def test_egfr_falls_with_age(scr: float, age: float, female: bool) -> None:
    sex = "female" if female else "male"
    a = egfr_ckd_epi_2021_cr(q(scr, "mg/dL"), q(age, "year"), sex, SRC, acute_care=False)
    b = egfr_ckd_epi_2021_cr(q(scr, "mg/dL"), q(age + 1, "year"), sex, SRC, acute_care=False)
    assert b.value < a.value


@pytest.mark.parametrize(("sex", "kappa"), [("female", 0.7), ("male", 0.9)])
def test_egfr_is_continuous_at_the_hinge(sex: str, kappa: float) -> None:
    """min/max switch at Scr = κ; both branches must meet there (no jump)."""
    below = egfr_ckd_epi_2021_cr(
        q(kappa * (1 - 1e-9), "mg/dL"), q(40, "year"), sex, SRC, acute_care=False
    )  # type: ignore[arg-type]
    above = egfr_ckd_epi_2021_cr(
        q(kappa * (1 + 1e-9), "mg/dL"), q(40, "year"), sex, SRC, acute_care=False
    )  # type: ignore[arg-type]
    assert below.value.magnitude == pytest.approx(above.value.magnitude, rel=1e-6)


@settings(max_examples=200, deadline=None)
@given(h=st.floats(min_value=50, max_value=230), w=st.floats(min_value=2, max_value=300))
def test_bsa_increases_with_height_and_weight(h: float, w: float) -> None:
    base = bsa_mosteller(q(h, "cm"), q(w, "kg"), SRC).value
    assert bsa_mosteller(q(h * 1.01, "cm"), q(w, "kg"), SRC).value > base
    assert bsa_mosteller(q(h, "cm"), q(w * 1.01, "kg"), SRC).value > base


@settings(max_examples=200, deadline=None)
@given(
    h=st.floats(min_value=150, max_value=200),
    bmi_v=st.floats(min_value=17.2, max_value=69.8),
    female=st.booleans(),
)
def test_ffm_is_less_than_total_weight(h: float, bmi_v: float, female: bool) -> None:
    w = bmi_v * (h / 100) ** 2
    if not 40.8 <= w <= 216.4:
        return
    sex = "female" if female else "male"
    d = ffm_janmahasatian(q(h, "cm"), q(w, "kg"), q(40, "year"), sex, SRC)
    assert 0 < d.value.to("kg").magnitude < w


@settings(max_examples=200, deadline=None)
@given(qt=st.floats(min_value=200, max_value=700), rr=st.floats(min_value=0.3, max_value=2.0))
def test_qtc_equals_qt_at_60_bpm_and_moves_the_right_way(qt: float, rr: float) -> None:
    at_1s = qtc_fridericia(q(qt, "ms"), q(1, "s"), SRC).value.to("ms").magnitude
    assert at_1s == pytest.approx(qt, rel=1e-12)
    d = qtc_fridericia(q(qt, "ms"), q(rr, "s"), SRC).value.to("ms").magnitude
    assert (d > qt) == (rr < 1) or rr == 1


def test_cockcroft_gault_matches_the_label_arithmetic() -> None:
    """CLcr = (140 - 60) x 70 / (72 x 1) = 77.8 mL/min for a man; 0.85 of that for a woman.

    Covers: REQ-101
    """
    man = creatinine_clearance_cockcroft_gault(
        q(1.0, "mg/dL"), q(60, "year"), q(70, "kg"), "male", SRC
    )
    assert man.value.to("mL/min").magnitude == pytest.approx((140 - 60) * 70 / (72 * 1.0))
    woman = creatinine_clearance_cockcroft_gault(
        q(1.0, "mg/dL"), q(60, "year"), q(70, "kg"), "female", SRC
    )
    assert woman.value.to("mL/min").magnitude == pytest.approx(
        man.value.to("mL/min").magnitude * 0.85
    )


def test_cockcroft_gault_converts_micromoles_with_the_recorded_factor() -> None:
    """88.4 umol/L is 1 mg/dL, so both forms must give the same answer.

    Covers: REQ-101
    """
    si = creatinine_clearance_cockcroft_gault(
        q(88.4, "umol/L"), q(60, "year"), q(70, "kg"), "male", SRC
    )
    conventional = creatinine_clearance_cockcroft_gault(
        q(1.0, "mg/dL"), q(60, "year"), q(70, "kg"), "male", SRC
    )
    assert si.value.to("mL/min").magnitude == pytest.approx(
        conventional.value.to("mL/min").magnitude
    )


def test_cockcroft_gault_refuses_an_age_the_equation_cannot_take() -> None:
    """At or above the age constant the equation gives zero or less, so it is refused.

    Covers: REQ-101
    """
    with pytest.raises(ValueError, match="gives nothing at or above that age"):
        creatinine_clearance_cockcroft_gault(
            q(1.0, "mg/dL"), q(140, "year"), q(70, "kg"), "male", SRC
        )


def test_cockcroft_gault_says_where_every_number_came_from() -> None:
    """Covers: REQ-101"""
    out = creatinine_clearance_cockcroft_gault(
        q(1.0, "mg/dL"), q(60, "year"), q(70, "kg"), "male", SRC
    )
    assert out.equation_id == "cockcroft_gault"
    assert "levetiracetam" in out.citation
    assert len(out.records) >= 2
    assert out.ceiling.grade is not None


def wei_reference(scr_mg_dl: float, age_y: float, female: bool) -> float:
    """Wei 2022 Equation 4, typed in independently from the paper."""
    if female:
        a = 0.7
        b = -0.329 if scr_mg_dl <= a else -1.209
    else:
        a = 0.9
        b = -0.411 if scr_mg_dl <= a else -1.210
    return 144 * (scr_mg_dl / a) ** b * 0.993**age_y


@pytest.mark.parametrize("scr", [0.4, 0.7, 0.71, 0.9, 0.91, 1.5, 4.0])
@pytest.mark.parametrize("age_y", [18, 52, 89])
@pytest.mark.parametrize("female", [True, False])
def test_the_printed_egfr_matches_the_equation_as_published(
    scr: float, age_y: float, female: bool
) -> None:
    """Every branch of the sex-and-threshold table, against the arithmetic typed in by hand.

    Covers: REQ-101
    """
    got = egfr_as_printed_wei_2022(
        q(scr, "mg/dL"), q(age_y, "year"), "female" if female else "male", SRC
    )
    assert got.value.to("mL/min").magnitude == pytest.approx(
        wei_reference(scr, age_y, female), rel=1e-9
    )


def test_the_printed_egfr_converts_micromoles_with_the_recorded_factor() -> None:
    """88.4 umol/L is 1 mg/dL, and the paper writes creatinine both ways.

    Covers: REQ-101
    """
    si = egfr_as_printed_wei_2022(q(88.4, "umol/L"), q(52, "year"), "male", SRC)
    conventional = egfr_as_printed_wei_2022(q(1.0, "mg/dL"), q(52, "year"), "male", SRC)
    assert si.value.to("mL/min").magnitude == pytest.approx(
        conventional.value.to("mL/min").magnitude, rel=1e-9
    )


def test_the_printed_egfr_is_not_the_2021_equation() -> None:
    """The two must differ, or reproducing the paper's own would be pointless.

    The vancomycin model's coefficients were fitted against the printed equation, so this
    app keeps both and never substitutes one for the other (A-0046).

    Covers: REQ-101
    """
    printed = egfr_as_printed_wei_2022(q(1.0, "mg/dL"), q(52, "year"), "male", SRC)
    modern = egfr_ckd_epi_2021_cr(q(1.0, "mg/dL"), q(52, "year"), "male", SRC, acute_care=False)
    assert printed.value.to("mL/min").magnitude != pytest.approx(
        modern.value.to("mL/min").magnitude, rel=1e-3
    )
    assert printed.equation_id == "egfr_as_printed_wei_2022"
    assert "Wei" in printed.citation


def test_the_printed_egfr_refuses_an_age_the_study_did_not_include() -> None:
    """The study took adults only, so a child is blocked rather than answered (Q5).

    Covers: REQ-101
    """
    got = egfr_as_printed_wei_2022(q(1.0, "mg/dL"), q(52, "year"), "male", SRC)
    assert got.verdict.status is DomainStatus.IN
    with pytest.raises(OutsideValidityError, match="AGE_BELOW_VALIDATED_RANGE"):
        egfr_as_printed_wei_2022(q(1.0, "mg/dL"), q(17, "year"), "male", SRC)
