"""What the model already commits to about an oral dose, before any absorption parameter.

Covers: REQ-060, REQ-003

Oral bioavailability factorises as F = f_abs * F_gut * F_hep, and the last term is fixed the
moment clearance is, because it is the same well-stirred model the intravenous route uses:

    F_hep = Q_H / (Q_H + fu_b * CL_int)

So the observed oral bioavailability constrains the clearance, without any new data and
without an absorption model. These check that constraint and record which way it points.
See docs/VALIDATION.md section 2.6.
"""

import pathlib

import pytest

from vp_drug.small_molecule import load_drug_model
from vp_evidence.drafts import load_bundle
from vp_patient.coefficients import DraftBundleSource
from vp_patient.reference_body import reference_body
from vp_pk.clearance import hepatic_availability, unbound_fraction_in_blood
from vp_pk.pbpk import physiology_from_reference
from vp_units import Dimension, quantity

from .test_clinician import CLIENT, URL, request

KB = pathlib.Path(__file__).resolve().parents[3] / "kb" / "drafts"

# Heizmann 1983, read from the original pages: 0.46 +/- 0.11 at 10 mg, 0.48 +/- 0.12 at 20 mg.
# The lower of the two is used, which is the kindest figure for the model.
OBSERVED_F = 0.46  # literal-ok: Heizmann 1983 Table 4, oral bioavailability
REFERENCE_GFR_L_PER_H = 6.0  # literal-ok: mid-range adult GFR, only to build a body
PERCENTILES = ("predicted_p05", "predicted_p50", "predicted_p95")


@pytest.fixture(scope="module")
def pieces() -> tuple:
    """Q_H and fu_b for the reference woman, from the same path the engine uses."""
    phys_bundle = load_bundle(KB / "physiology_adult_reference.json")
    body = reference_body(
        DraftBundleSource(phys_bundle),
        [r.key for r in phys_bundle.records],
        "female",
        quantity(30.0, "year", Dimension.TIME),
    )
    phys = physiology_from_reference(
        body, quantity(REFERENCE_GFR_L_PER_H, "L/h", Dimension.VOLUMETRIC_FLOW)
    )
    drug = load_drug_model(load_bundle(KB / "drug_midazolam.json"), "midazolam")
    fu_b = unbound_fraction_in_blood(drug.fu, drug.blood_plasma_ratio)
    bp = float(drug.blood_plasma_ratio.to("dimensionless").magnitude)
    return phys.hepatic_blood_flow().to("L/h"), fu_b, bp


def _f_hep(q_h, fu_b, bp: float, plasma_cl: float) -> float:
    """Hepatic availability at the clearance the engine reports.

    Renal elimination is left out: for midazolam fu * GFR is a fraction of a litre an hour
    against a hepatic clearance of tens, so including it would move nothing and would need a
    second assumption about secretion.
    """
    q = q_h.magnitude
    f = float(fu_b.magnitude)
    cl_h = plasma_cl / bp
    if cl_h >= q:
        raise AssertionError(
            f"blood clearance {cl_h:.1f} L/h is at or above liver blood flow {q:.1f} L/h, "
            "which the well-stirred model cannot represent at all"
        )
    cl_int = cl_h * q / (f * (q - cl_h))
    return float(
        hepatic_availability(
            q_h, fu_b, quantity(cl_int, "L/h", Dimension.VOLUMETRIC_FLOW)
        ).magnitude
    )


@pytest.fixture(scope="module")
def gut_terms(pieces: tuple) -> dict[str, float]:
    """The gut term each clearance percentile would need to reproduce the observed F."""
    q_h, fu_b, bp = pieces
    check = CLIENT.post(URL, json=request(sex="female")).json()["clearance_check"]
    return {p: OBSERVED_F / _f_hep(q_h, fu_b, bp, check[p]) for p in PERCENTILES}


def test_liver_blood_flow_is_what_the_physiology_bundle_says(pieces: tuple) -> None:
    """Guards the arithmetic below: every figure in section 2.6 rests on this one."""
    q_h, _, _ = pieces
    assert q_h.magnitude == pytest.approx(97.34, abs=0.01)


def test_a_higher_clearance_always_leaves_less_for_the_gut(gut_terms: dict) -> None:
    """The constraint tightens monotonically, which is why the top of the range is the test."""
    low, mid, high = (gut_terms[p] for p in PERCENTILES)
    assert low < mid < high


def test_the_top_of_the_clearance_range_demands_an_impossible_gut(gut_terms: dict) -> None:
    """The finding of section 2.6, kept honest.

    At its 95th percentile clearance the model needs the gut to pass more than the whole dose
    to reproduce an oral bioavailability that was actually measured. That is not a large
    error, it is a contradiction, and no intravenous arm could have found it: an AUC after a
    dose into a vein sees only the product of the model's terms, never the split.

    If this ever fails, the clearance has come down and the model has got better. That is the
    moment to rewrite docs/VALIDATION.md section 2.6, not to delete this test.
    """
    assert gut_terms["predicted_p95"] > 1.0, (
        "the model no longer contradicts the observed oral bioavailability at p95. Good news: "
        "rewrite VALIDATION.md 2.6 to say what changed rather than removing this check."
    )


def test_even_the_median_leaves_a_gut_term_the_literature_would_have_to_stretch_to(
    gut_terms: dict,
) -> None:
    """A softer version of the same point, for the clearance the screen actually shows.

    No sourced gut availability is asserted here, because none has been read into the
    knowledge base yet. What is asserted is the shape of the problem: the median already
    needs the gut to pass about three quarters of the dose, well above the half or so that
    midazolam's reputation as a heavily gut-extracted CYP3A4 substrate would suggest.
    """
    assert gut_terms["predicted_p50"] > 0.7


def test_the_low_end_is_the_only_part_of_the_range_that_is_comfortable(
    gut_terms: dict,
) -> None:
    """Which is the same direction the intravenous fold errors point (section 2.5)."""
    assert gut_terms["predicted_p05"] < 0.7
