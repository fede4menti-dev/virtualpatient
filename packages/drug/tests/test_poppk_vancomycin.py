"""The shipped vancomycin population model: every number as Wei et al. (2022) print it.

Unlike ``test_population.py``, this reads the real knowledge-base bundle, so a change to a
record that the paper does not support fails here. The expected values are taken from the
paper and written out by hand, not read from the bundle, so a wrong record cannot agree with
itself.

Covers: REQ-101
"""

import math
from pathlib import Path

import pytest

from vp_drug.poppk_specs import BLOCKED, POPPK_SPECS, VANCOMYCIN
from vp_drug.population import (
    Covariate,
    OutsidePopulationError,
    PatientCovariates,
    PatientFact,
    load_population_model,
)
from vp_drug.small_molecule import DrugModelError
from vp_evidence.drafts import load_bundle
from vp_units import quantity as q

BUNDLE = Path(__file__).resolve().parents[3] / "kb" / "drafts" / "poppk_vancomycin.json"

# Wei X, Zhang J, Zhao Y, Mei S. Front Pharmacol 2022;13:1005791, Equation 5 and Table 3.
CL_TYPICAL_L_PER_H = 7.98
EGFR_REFERENCE_ML_PER_MIN = 115.2
EGFR_EXPONENT = 0.8
WEIGHT_REFERENCE_KG = 70.0
WEIGHT_EXPONENT = 0.3
MANNITOL_COEFFICIENT = 0.13
VOLUME_L = 60.2
IIV_CL_FRACTION = 0.2145
RELATIVE = 1e-9


@pytest.fixture(scope="module")
def model():
    return load_population_model(load_bundle(BUNDLE), VANCOMYCIN)


def covariates(
    *,
    weight_kg: float = WEIGHT_REFERENCE_KG,
    egfr: float = EGFR_REFERENCE_ML_PER_MIN,
    age_years: float = 50.0,
    mannitol: bool = False,
) -> PatientCovariates:
    return PatientCovariates(
        weight=q(weight_kg, "kg"),
        # Not used by this model; the dataclass asks for it, and a measured value is given.
        creatinine_clearance=q(100, "mL/min"),
        age=q(age_years, "years"),
        estimated_gfr=q(egfr, "mL/min"),
        facts={PatientFact.MANNITOL_CO_ADMINISTERED: mannitol},
    )


def test_a_reference_patient_gets_the_papers_typical_values(model) -> None:
    """Covers: REQ-101"""
    p = model.parameters(covariates())
    assert p.clearance.to("L/h").magnitude == pytest.approx(CL_TYPICAL_L_PER_H, rel=RELATIVE)
    assert p.central_volume.to("L").magnitude == pytest.approx(VOLUME_L, rel=RELATIVE)
    # One compartment: the paper fits no peripheral compartment.
    assert p.peripheral_volume is None
    assert p.intercompartmental_clearance is None


def test_mannitol_multiplies_clearance_by_e_to_the_coefficient(model) -> None:
    """Covers: REQ-101"""
    without = model.parameters(covariates(mannitol=False)).clearance.to("L/h").magnitude
    with_it = model.parameters(covariates(mannitol=True)).clearance.to("L/h").magnitude
    assert with_it / without == pytest.approx(math.exp(MANNITOL_COEFFICIENT), rel=RELATIVE)


def test_not_saying_whether_mannitol_was_given_is_refused(model) -> None:
    """Covers: REQ-101"""
    silent = PatientCovariates(
        weight=q(70, "kg"),
        creatinine_clearance=q(100, "mL/min"),
        age=q(50, "years"),
        estimated_gfr=q(115.2, "mL/min"),
    )
    with pytest.raises(DrugModelError, match="mannitol"):
        model.parameters(silent)


def test_each_covariate_scales_as_the_paper_prints_it(model) -> None:
    """Covers: REQ-101"""
    doubled_egfr = model.parameters(covariates(egfr=2 * EGFR_REFERENCE_ML_PER_MIN)).clearance.to(
        "L/h"
    )
    assert doubled_egfr.magnitude == pytest.approx(
        CL_TYPICAL_L_PER_H * 2**EGFR_EXPONENT, rel=RELATIVE
    )
    # Not twice the reference weight: 140 kg is past the heaviest patient in the study and the
    # model refuses to extrapolate. 105 kg is one and a half times it, and inside.
    heavier = model.parameters(covariates(weight_kg=1.5 * WEIGHT_REFERENCE_KG)).clearance.to("L/h")
    assert heavier.magnitude == pytest.approx(
        CL_TYPICAL_L_PER_H * 1.5**WEIGHT_EXPONENT, rel=RELATIVE
    )


@pytest.mark.parametrize(
    ("outside", "word"),
    [
        ({"age_years": 17}, "age"),
        ({"age_years": 90}, "age"),
        ({"weight_kg": 37.4}, "body weight"),
        ({"weight_kg": 131}, "body weight"),
        ({"egfr": 3.5}, "glomerular filtration"),
        ({"egfr": 245}, "glomerular filtration"),
    ],
)
def test_a_patient_outside_the_study_population_is_refused(model, outside, word) -> None:
    """Covers: REQ-101"""
    with pytest.raises(OutsidePopulationError, match=word):
        model.parameters(covariates(**outside))


def test_the_edges_of_the_study_population_are_inside_it(model) -> None:
    """Covers: REQ-101"""
    for edge in ({"age_years": 18}, {"age_years": 89}, {"weight_kg": 37.5}, {"weight_kg": 130}):
        assert model.parameters(covariates(**edge)).clearance.to("L/h").magnitude > 0


def test_between_subject_variability_is_the_papers_final_model(model) -> None:
    """Covers: REQ-101"""
    cv = model.variability("clearance")
    assert cv is not None
    assert cv.to("dimensionless").magnitude == pytest.approx(IIV_CL_FRACTION, rel=RELATIVE)


def test_the_published_target_is_carried_but_not_applied(model) -> None:
    """Covers: REQ-101"""
    (target,) = model.targets
    assert target.metric == "auc_24"
    assert target.low is not None
    assert target.high is not None
    assert target.low.value.to("mg*h/L").magnitude == pytest.approx(400)
    assert target.high.value.to("mg*h/L").magnitude == pytest.approx(600)
    # The target is not this paper's own measurement, and the record says so.
    assert "Rybak" in (target.low.note or "")


def test_every_value_names_where_it_came_from(model) -> None:
    """Covers: REQ-101"""
    assert model.values
    for v in model.values:
        assert "Wei" in v.source or "vancomycin" in v.source
        assert v.source_locator.strip()
        # A draft record is never verified by loading it.
        assert v.verified is False


def test_oral_and_bolus_are_blocked_with_a_reason(model) -> None:
    """Covers: REQ-101"""
    assert VANCOMYCIN.routes == ("iv_infusion",)
    for route in ("oral", "iv_bolus", "intraventricular"):
        assert len(VANCOMYCIN.blocked_routes[route]) > 40


def test_the_drugs_left_out_each_say_why() -> None:
    """Covers: REQ-101"""
    assert BLOCKED
    for drug, reason in BLOCKED.items():
        assert len(reason) > 40, drug
    assert set(POPPK_SPECS) == {"vancomycin"}


def test_the_volume_record_says_it_was_fixed_from_another_study(model) -> None:
    """Covers: REQ-101"""
    (volume,) = [v for v in model.central_volume.values if v.key.endswith("v1_typical")]
    note = volume.note or ""
    assert "FIXED" in note
    assert "Jing" in note


def test_the_covariates_this_model_needs_are_the_ones_it_scales_by() -> None:
    """Covers: REQ-101"""
    used = {t.covariate for t in VANCOMYCIN.clearance.terms}
    assert used == {Covariate.ESTIMATED_GFR, Covariate.WEIGHT}
    assert VANCOMYCIN.central_volume.terms == ()
