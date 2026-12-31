"""Midazolam drug model: every value comes from the bundle, mapped as documented.

Covers: REQ-001, REQ-040, REQ-062
"""

import json
from pathlib import Path

import pytest

from vp_drug.small_molecule import DRUG_SPECS, DrugModelError, load_drug_model
from vp_evidence.drafts import DraftBundle, load_bundle
from vp_units import quantity

ROOT = Path(__file__).resolve().parents[3]
BUNDLE_PATH = ROOT / "kb" / "drafts" / "drug_midazolam.json"
BUNDLE = load_bundle(BUNDLE_PATH)
MODEL = load_drug_model(BUNDLE, "midazolam")
TISSUES = (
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
)


def _value(key: str) -> float:
    return float(BUNDLE.record(key).value)


def _parts(gut: dict[str, float]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for tissue, parts in DRUG_SPECS["midazolam"].kp_map.items():
        out[tissue] = {p.body_part: quantity(gut.get(p.body_part, 2.0), "L") for p in parts}
    return out


def test_values_are_the_records_as_printed() -> None:
    assert MODEL.fu.to("").magnitude == pytest.approx(_value("midazolam.fu"))
    assert MODEL.blood_plasma_ratio.to("").magnitude == pytest.approx(
        _value("midazolam.blood_plasma_ratio")
    )
    assert MODEL.unbound_cl_int_per_liver_mass.to("L/min/kg").magnitude == pytest.approx(
        _value("midazolam.unbound_intrinsic_clearance_per_liver_mass")
    )
    for tissue, kp in MODEL.kp_source.items():
        assert kp.to("").magnitude == pytest.approx(_value(f"midazolam.kp_{tissue}"))


def test_values_typed_from_the_papers() -> None:
    # Björkman 2005, Methods and Table 3 (adult values); Kvitne 2023, Table 2, week 0.
    assert _value("midazolam.fu") == pytest.approx(0.024)
    assert _value("midazolam.blood_plasma_ratio") == pytest.approx(0.80)
    assert _value("midazolam.unbound_intrinsic_clearance_per_liver_mass") == pytest.approx(19.3)
    assert _value("midazolam.kp_adipose") == pytest.approx(2.8)
    assert _value("midazolam.kp_muscle") == pytest.approx(0.45)
    assert _value("midazolam.iv_clearance_mean_healthy") == pytest.approx(31)
    assert _value("midazolam.iv_clearance_sd_healthy") == pytest.approx(9.9)


def test_every_model_tissue_gets_a_kp() -> None:
    kp = MODEL.tissue_kp(_parts({}))
    assert set(kp) == set(TISSUES)
    assert kp["brain"].to("").magnitude == pytest.approx(_value("midazolam.kp_brain"))
    assert kp["bone"].to("").magnitude == pytest.approx(_value("midazolam.kp_carcass"))
    assert kp["gonads"].to("").magnitude == pytest.approx(_value("midazolam.kp_carcass"))


def test_gut_kp_is_volume_weighted() -> None:
    kp = MODEL.tissue_kp(_parts({"gi": 1.0, "pancreas": 0.1, "spleen": 0.15}))
    k_gi = _value("midazolam.kp_intestines")
    k_psp = _value("midazolam.kp_spleen_pancreas")
    expected = (1.0 * k_gi + 0.25 * k_psp) / 1.25
    assert kp["gut"].to("").magnitude == pytest.approx(expected)


def test_body_that_does_not_match_the_map_is_refused() -> None:
    parts = _parts({})
    del parts["gonads"]
    with pytest.raises(DrugModelError, match="do not match"):
        MODEL.tissue_kp(parts)
    parts = _parts({})
    parts["gut"] = {"gi": quantity(1, "L")}
    with pytest.raises(DrugModelError, match="parts of gut"):
        MODEL.tissue_kp(parts)


def test_whole_liver_intrinsic_clearance() -> None:
    cl = MODEL.whole_liver_cl_int(quantity(1.5, "kg"))
    assert cl.to("L/h").magnitude == pytest.approx(19.3 * 1.5 * 60)


def test_observed_clearance_cv() -> None:
    assert MODEL.observed_clearance_cv().to("").magnitude == pytest.approx(9.9 / 31)


def test_the_routes_offered_are_the_ones_with_sourced_values() -> None:
    """Oral opened once f_abs, F_gut and ka were on record; nothing else is offered.

    Infusion came in Phase 4 (A-0035) on the same sourced disposition. Oral came on three
    further records, each read from a primary text, so a route is offered when its values
    exist rather than when its mathematics does.
    """
    assert MODEL.routes == ("iv_bolus", "iv_infusion", "oral")
    assert MODEL.blocked_routes == {}
    assert MODEL.oral is not None, "the oral route is offered, so its values must be loaded"


def test_the_oral_values_are_fractions_and_a_rate() -> None:
    """A bioavailability above one, or a negative rate, is not a thing that exists."""
    oral = MODEL.oral
    assert oral is not None
    before_liver = oral.availability_before_the_liver().to("").magnitude
    assert 0.0 < before_liver <= 1.0, f"f_abs x F_gut came out {before_liver}"
    assert oral.absorption_rate.to("1/h").magnitude > 0


def test_every_value_carries_its_source_and_is_unverified() -> None:
    assert not MODEL.all_verified
    assert len(MODEL.records) == len(MODEL.values)
    for v in MODEL.values:
        assert v.source
        assert v.source_locator
        assert not v.verified


def test_missing_record_is_refused() -> None:
    raw = json.loads(BUNDLE_PATH.read_text())
    raw["records"] = [r for r in raw["records"] if r["key"] != "midazolam.kp_brain"]
    with pytest.raises(DrugModelError, match="kp_brain is missing"):
        load_drug_model(DraftBundle.model_validate(raw), "midazolam")


def test_unknown_drug_is_refused() -> None:
    with pytest.raises(DrugModelError, match="no drug model"):
        load_drug_model(BUNDLE, "unknownium")
