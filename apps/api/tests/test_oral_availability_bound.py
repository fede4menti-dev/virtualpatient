"""What the model already commits to about an oral dose, before any absorption parameter.

Covers: REQ-060, REQ-003

Oral bioavailability factorises as F = f_abs * F_gut * F_hep, and the last term is fixed the
moment clearance is, because it is the same well-stirred model the intravenous route uses:

    F_hep = Q_H / (Q_H + fu_b * CL_int)

So the model predicts an oral bioavailability as soon as f_abs and F_gut are supplied, with
nothing fitted to any oral measurement. These tests hold that prediction against every
absolute bioavailability measured in healthy adults that could be verified.

An earlier version of this file asserted that the model CONTRADICTED the observed
bioavailability. That was wrong: it crossed the model's p95 clearance with the literature's
highest F, two independent tails, and called the impossible product a finding. See M-62 in
WORKLOG.md and docs/VALIDATION.md section 2.6.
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

# Paine 1996 (PMID 8689807): extracted fraction of the absorbed dose 0.43 +/- 0.18, measured by
# mass balance across the splanchnic bed with the liver physically absent. The only gut-wall
# figure in the literature that is not a residual of somebody else's hepatic model.
F_GUT = 0.57  # literal-ok: Paine 1996, 1 - 0.43 extracted
# Gorski 1998 (PMID 9728893): urinary 1'-hydroxymidazolam did not differ between the oral and
# intravenous routes given simultaneously, so the oral dose reached the gut wall entire.
F_ABS = 1.0  # literal-ok: Gorski 1998, complete absorption into the gut wall

# Every absolute bioavailability measured in healthy adults that was verified against its
# primary record. See docs/VALIDATION.md section 2.6 for the full table with citations.
OBSERVED_F = (0.209, 0.234, 0.28, 0.31, 0.33, 0.343, 0.36, 0.46)
REFERENCE_GFR_L_PER_H = 6.0  # literal-ok: mid-range adult GFR, only to build a body
PERCENTILES = ("predicted_p05", "predicted_p50", "predicted_p95")


@pytest.fixture(scope="module")
def pieces() -> tuple:
    """Q_H, fu_b and B:P for the reference woman, from the same path the engine uses."""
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

    Renal elimination is left out. Smith 1981 recovered 0.011% to 0.028% of a midazolam dose
    unchanged in urine, so including it would move nothing and would need a second assumption
    about tubular secretion.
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
def predicted_f(pieces: tuple) -> dict[str, float]:
    """F = f_abs * F_gut * F_hep at each clearance percentile. Nothing here is fitted."""
    q_h, fu_b, bp = pieces
    check = CLIENT.post(URL, json=request(sex="female")).json()["clearance_check"]
    return {p: F_ABS * F_GUT * _f_hep(q_h, fu_b, bp, check[p]) for p in PERCENTILES}


def _median(values: tuple[float, ...]) -> float:
    s = sorted(values)
    mid = len(s) // 2
    if len(s) % 2:
        return s[mid]
    return (s[mid - 1] + s[mid]) / 2


def test_liver_blood_flow_is_what_the_physiology_bundle_says(pieces: tuple) -> None:
    """Guards the arithmetic below: every figure in section 2.6 rests on this one."""
    q_h, _, _ = pieces
    assert q_h.magnitude == pytest.approx(97.34, abs=0.01)


def test_a_higher_clearance_predicts_a_lower_bioavailability(predicted_f: dict) -> None:
    """The direction the factorisation demands, which is worth pinning before the values."""
    low, mid, high = (predicted_f[p] for p in PERCENTILES)
    assert low > mid > high


def test_the_central_prediction_lands_on_the_literature_median(predicted_f: dict) -> None:
    """Eight studies, median 0.320; the model says 0.338, with no oral datum fitted.

    Held to 15%, which is loose enough to survive a reasonable change to the reference body
    and tight enough that swapping the gut term for a fitted one would break it.
    """
    observed = _median(OBSERVED_F)
    predicted = predicted_f["predicted_p50"]
    assert predicted == pytest.approx(observed, rel=0.15), (
        f"predicted median F {predicted:.3f} against observed {observed:.3f}"
    )


def test_the_predicted_spread_covers_the_observed_spread(predicted_f: dict) -> None:
    """Not a formality: a model can hit a median and still have a useless uncertainty band."""
    assert predicted_f["predicted_p95"] <= min(OBSERVED_F) + 0.02
    assert predicted_f["predicted_p05"] >= max(OBSERVED_F) - 0.03


def test_every_predicted_bioavailability_is_physically_possible(predicted_f: dict) -> None:
    """Availability is a fraction. The engine cannot clamp, so this must hold by construction.

    It does hold by construction, because each of the three factors is at most 1. The test is
    here because the earlier wrong version of this file turned on a value above 1, and a
    regression that reintroduced one should fail loudly rather than be written up as a finding.
    """
    for name, value in predicted_f.items():
        assert 0.0 < value <= 1.0, f"{name} gave F = {value}, which is not a fraction"


def test_the_model_disagrees_with_the_highest_reported_bioavailability(
    predicted_f: dict,
) -> None:
    """Kvitne 2023 reports CL 31 L/h and F 0.46 in the same 33 subjects.

    Those are paired, and together they need F_gut = 0.775, above every measured gut
    availability including Paine's liver-free 0.57. The model follows Paine, so it predicts
    lower. That disagreement is a finding to report, not a defect to tune away, and this test
    exists so that nobody closes the gap by moving the gut term.
    """
    fold = 0.46 / predicted_f["predicted_p50"]
    assert fold > 1.2, (
        "the model now agrees with Kvitne's bioavailability. If the gut term was changed to "
        "achieve that, revert it: section 2.6 explains why that hides the clearance error."
    )
    assert fold < 2.0, "the disagreement with Kvitne has grown past 2-fold; re-read 2.6"
