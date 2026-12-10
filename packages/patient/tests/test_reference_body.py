"""Reference adult body: the physiology bundle's internal consistency and the volume/flow mapping.

Covers: REQ-031, REQ-004, REQ-040

Expected values are typed in here from the source tables (Schlender 2016 Tables 2/3, ICRU-46
densities via Hurtado 2012, ICRP 89 blood distribution via Wayson 2018), independently of the
generated bundle. If a record changes, these tests fail on purpose: a data change must be a
reviewed evidence change.
"""

import math
from pathlib import Path

import pytest

from vp_evidence.drafts import load_bundle
from vp_patient.coefficients import DraftBundleSource
from vp_patient.equations import OutsideValidityError
from vp_patient.reference_body import ReferenceBody, reference_body
from vp_units import Dimension
from vp_units import quantity as q

BUNDLE = load_bundle(
    Path(__file__).resolve().parents[3] / "kb" / "drafts" / "physiology_adult_reference.json"
)
SRC = DraftBundleSource(BUNDLE)
KEYS = [r.key for r in BUNDLE.records]
AGES = (30, 40, 50, 60, 70, 80, 90, 100)
SEXES = ("female", "male")
MASSES = [
    "blood_pools",
    "adipose",
    "bone",
    "brain",
    "gonads",
    "heart",
    "kidney",
    "liver",
    "lung",
    "muscle",
    "pancreas",
    "skin",
    "spleen",
    "gi",
]
FLOWS = [
    "adipose",
    "brain",
    "gonads",
    "heart",
    "kidney",
    "splanchnic",
    "liver_arterial",
    "muscle",
    "bone",
    "skin",
]


def body(sex: str, years: float) -> ReferenceBody:
    return reference_body(SRC, KEYS, sex, q(years, "year", Dimension.TIME))  # type: ignore[arg-type]


def val(key: str, unit: str) -> float:
    return float(BUNDLE.record(key).quantity().to(unit).magnitude)


# --- the bundle itself -----------------------------------------------------------------------


@pytest.mark.parametrize("sex", SEXES)
@pytest.mark.parametrize("age", AGES)
def test_every_bin_has_every_record(sex: str, age: int) -> None:
    p = f"ref_{sex}_{age}y."
    need = {f"{p}mass_{m}" for m in MASSES} | {f"{p}flow_{f}" for f in FLOWS}
    need |= {f"{p}body_weight", f"{p}height", f"{p}cardiac_index"}
    assert need <= set(KEYS)


@pytest.mark.parametrize("sex", SEXES)
@pytest.mark.parametrize("age", AGES)
def test_masses_add_up_to_body_weight(sex: str, age: int) -> None:
    """Σ organ masses (which include organ blood) + blood pools = body weight, within 1%."""
    p = f"ref_{sex}_{age}y."
    total = sum(val(f"{p}mass_{m}", "kg") for m in MASSES)
    assert total / val(f"{p}body_weight", "kg") == pytest.approx(1.0, abs=0.01)


@pytest.mark.parametrize("sex", SEXES)
@pytest.mark.parametrize("age", AGES)
def test_flows_add_up_to_cardiac_output(sex: str, age: int) -> None:
    """Σ organ flows = cardiac index · BSA (Mosteller, typed in here), within 2%.

    Also confirms the cardiac index unit (L/min/m²; the source header prints 'L/m2').
    """
    p = f"ref_{sex}_{age}y."
    bsa = math.sqrt(val(f"{p}height", "cm") * val(f"{p}body_weight", "kg") / 3600)
    co = val(f"{p}cardiac_index", "L/min/m**2") * bsa
    total = sum(val(f"{p}flow_{f}", "L/min") for f in FLOWS)
    assert total / co == pytest.approx(1.0, abs=0.02)


# --- the mapping -----------------------------------------------------------------------------


def tissue(b: ReferenceBody, name: str) -> tuple[float, float | None]:
    t = next(t for t in b.tissues if t.name == name)
    flow = None if t.blood_flow is None else float(t.blood_flow.to("L/h").magnitude)
    return float(t.volume.to("L").magnitude), flow


def test_male_30y_volumes_and_flows_from_source_tables() -> None:
    b = body("male", 30)
    # Schlender T2/T3 male 30 y; ICRU-46 densities (male) from Hurtado T2.
    assert tissue(b, "liver")[0] == pytest.approx(2357.8 / 1.06 / 1000, rel=1e-12)
    assert tissue(b, "lung")[0] == pytest.approx(val("ref_male_30y.mass_lung", "g") / 1.03 / 1000)
    gut = (
        val("ref_male_30y.mass_gi", "g") / 1.03
        + val("ref_male_30y.mass_pancreas", "g") / 1.03
        + val("ref_male_30y.mass_spleen", "g") / 1.06
    ) / 1000
    assert tissue(b, "gut")[0] == pytest.approx(gut, rel=1e-12)
    assert tissue(b, "gut")[1] == pytest.approx(1235.0 * 60 / 1000, rel=1e-12)
    assert tissue(b, "lung")[1] is None
    blood = val("ref_male_30y.mass_blood_pools", "g") / 1.06 / 1000
    assert b.arterial_volume.to("L").magnitude == pytest.approx(blood * 6 / 24, rel=1e-12)
    assert (b.arterial_volume + b.venous_volume).to("L").magnitude == pytest.approx(blood)


def test_drainage_topology() -> None:
    b = body("female", 55)
    drains = {t.name: t.drains_to for t in b.tissues}
    assert drains.pop("gut") == "liver"
    assert set(drains.values()) == {"venous"}
    names = [
        "lung",
        "liver",
        "gut",
        "kidney",
        "brain",
        "heart",
        "muscle",
        "adipose",
        "skin",
        "bone",
        "gonads",
    ]
    assert sorted(t.name for t in b.tissues) == sorted(names)


@pytest.mark.parametrize("sex", SEXES)
def test_linear_interpolation_between_bins(sex: str) -> None:
    lo, hi, mid = body(sex, 40), body(sex, 50), body(sex, 43)
    assert mid.interpolated_between == (40, 50)
    for name in ("liver", "muscle", "kidney"):
        v_lo, f_lo = tissue(lo, name)
        v_hi, f_hi = tissue(hi, name)
        v, f = tissue(mid, name)
        assert v == pytest.approx(v_lo + 0.3 * (v_hi - v_lo), rel=1e-12)
        assert f_lo is not None
        assert f_hi is not None
        assert f is not None
        assert f == pytest.approx(f_lo + 0.3 * (f_hi - f_lo), rel=1e-12)


def test_on_a_bin_uses_that_bin_only() -> None:
    b = body("male", 70)
    assert b.interpolated_between == (70, 70)
    assert b.body_weight.to("g").magnitude == pytest.approx(val("ref_male_70y.body_weight", "g"))


@pytest.mark.parametrize("years", [29.9, 18, 100.1, 120])
def test_outside_the_tabulated_ages_is_blocked(years: float) -> None:
    with pytest.raises(OutsideValidityError, match="BLOCKED"):
        body("female", years)


def test_unknown_sex_is_refused() -> None:
    with pytest.raises(OutsideValidityError, match="no reference physiology"):
        body("other", 40)


def test_provenance_and_verification() -> None:
    b = body("female", 65)
    assert not b.all_verified  # drafts are unverified by definition
    used = set(b.records)
    for key in (
        "ref_female_60y.mass_liver",
        "ref_female_70y.mass_liver",
        "density_female.gonads",
        "blood_distribution_female.large_arteries",
    ):
        assert BUNDLE.record(key).ref in used
    assert BUNDLE.record("ref_female_80y.mass_liver").ref not in used
    assert len(used) == len(b.records)


def test_wrong_dimension_for_age_is_refused() -> None:
    with pytest.raises(Exception, match="dimension"):
        reference_body(SRC, KEYS, "male", q(40, "kg", Dimension.MASS))
