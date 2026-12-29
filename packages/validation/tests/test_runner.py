"""Pairing predictions with observations, and the matrix error it exists to refuse.

Covers: REQ-060, REQ-062
"""

import pathlib

import pytest

from vp_units import Dimension, quantity
from vp_validation.observed import MIDAZOLAM_ARMS, Matrix, Measure, load_values
from vp_validation.runner import compare

BUNDLE = (
    pathlib.Path(__file__).resolve().parents[3] / "kb" / "drafts" / "observed_midazolam_pk.json"
)


def _auc(value: float) -> "quantity":
    return quantity(value, "microgram*hour/liter", Dimension.MASS_CONCENTRATION_TIME)


def _ratio(value: float) -> "quantity":
    return quantity(value, "dimensionless", Dimension.DIMENSIONLESS)


def _plasma_arms(n: int = 2) -> list:
    return [
        a
        for a in MIDAZOLAM_ARMS
        if a.matrix is Matrix.PLASMA and a.measure is Measure.AUC_INF and a.route.startswith("iv")
    ][:n]


def test_a_perfect_prediction_scores_one() -> None:
    arms = _plasma_arms(1)
    observed = {arms[0].arm_id: _auc(100.0)}
    c = compare({arms[0].arm_id: _auc(100.0)}, observed, arms)
    assert c.gmfe.to("dimensionless").magnitude == pytest.approx(1.0)
    assert c.pairs[0].fold == pytest.approx(1.0)
    assert c.accepted
    assert c.bias == "mixed", "a ratio of exactly one is neither low nor high"


def test_fold_is_symmetric_but_ratio_is_not() -> None:
    """Half and double are both 'out by 2'; only the ratio says which way."""
    arms = _plasma_arms(1)
    aid = arms[0].arm_id
    low = compare({aid: _auc(50.0)}, {aid: _auc(100.0)}, arms)
    high = compare({aid: _auc(200.0)}, {aid: _auc(100.0)}, arms)
    assert low.pairs[0].fold == pytest.approx(high.pairs[0].fold) == pytest.approx(2.0)
    assert low.pairs[0].ratio == pytest.approx(0.5)
    assert high.pairs[0].ratio == pytest.approx(2.0)
    assert low.bias == "low"
    assert high.bias == "high"


def test_gmfe_cannot_tell_a_bias_from_scatter_so_bias_is_reported_separately() -> None:
    """The reason Comparison carries `bias` at all, demonstrated.

    Two predictions 25% low score the same GMFE as one 25% low and one 25% high. For a drug
    whose exposure decides whether a dose is safe, those are not the same finding, so the
    screen is given the direction as well as the magnitude.
    """
    arms = _plasma_arms(2)
    a, b = arms[0].arm_id, arms[1].arm_id
    obs = {a: _auc(100.0), b: _auc(100.0)}
    biased = compare({a: _auc(80.0), b: _auc(80.0)}, obs, arms)
    scattered = compare({a: _auc(80.0), b: _auc(125.0)}, obs, arms)
    assert biased.gmfe.to("dimensionless").magnitude == pytest.approx(
        scattered.gmfe.to("dimensionless").magnitude, rel=1e-3
    )
    assert biased.bias == "low"
    assert scattered.bias == "mixed"


def test_a_whole_blood_observation_is_refused_without_a_conversion() -> None:
    arm = next(a for a in MIDAZOLAM_ARMS if a.matrix is Matrix.WHOLE_BLOOD)
    with pytest.raises(ValueError, match="whole blood"):
        compare({arm.arm_id: _auc(100.0)}, {arm.arm_id: _auc(100.0)}, [arm])


def test_the_conversion_moves_the_prediction_by_exactly_the_ratio() -> None:
    arm = next(a for a in MIDAZOLAM_ARMS if a.matrix is Matrix.WHOLE_BLOOD)
    plain = compare({arm.arm_id: _auc(100.0)}, {arm.arm_id: _auc(100.0)}, [arm], _ratio(1.0))
    converted = compare({arm.arm_id: _auc(100.0)}, {arm.arm_id: _auc(100.0)}, [arm], _ratio(0.8))
    assert plain.pairs[0].ratio == pytest.approx(1.0)
    assert converted.pairs[0].ratio == pytest.approx(0.8)


def test_a_missing_prediction_is_an_error_not_a_dropped_arm() -> None:
    """An arm quietly absent is how a validation set flatters itself."""
    arms = _plasma_arms(2)
    with pytest.raises(KeyError, match="no prediction"):
        compare({arms[0].arm_id: _auc(100.0)}, {a.arm_id: _auc(100.0) for a in arms}, arms)
    with pytest.raises(KeyError, match="no observed"):
        compare({a.arm_id: _auc(100.0) for a in arms}, {arms[0].arm_id: _auc(100.0)}, arms)


def test_nothing_to_compare_is_an_error() -> None:
    with pytest.raises(ValueError, match="no arms"):
        compare({}, {}, [])


def test_acceptance_follows_the_q10_threshold() -> None:
    """Nine of ten within 2-fold passes; eight of ten does not."""
    arms = [a for a in MIDAZOLAM_ARMS if a.matrix is Matrix.PLASMA and a.measure is Measure.AUC_INF]
    assert len(arms) >= 4, "this test needs a few plasma arms to split"
    obs = {a.arm_id: _auc(100.0) for a in arms}
    good = compare({a.arm_id: _auc(100.0) for a in arms}, obs, arms)
    assert good.accepted
    # One arm out by 3-fold drops the share below 90% once there are fewer than ten arms.
    pred = {a.arm_id: _auc(100.0) for a in arms}
    pred[arms[0].arm_id] = _auc(300.0)
    assert not compare(pred, obs, arms).accepted


def test_the_bands_spec_asks_for_are_all_reported() -> None:
    arms = _plasma_arms(1)
    aid = arms[0].arm_id
    c = compare({aid: _auc(130.0)}, {aid: _auc(100.0)}, arms)
    assert [b for b, _ in c.bands] == [1.25, 1.5, 2.0]
    within = dict(c.bands)
    assert within[1.25] == 0.0, "1.3-fold is outside the 1.25 band"
    assert within[1.5] == 1.0
    assert within[2.0] == 1.0


def test_worst_picks_the_furthest_out_either_way() -> None:
    arms = _plasma_arms(2)
    a, b = arms[0].arm_id, arms[1].arm_id
    c = compare({a: _auc(90.0), b: _auc(160.0)}, {a: _auc(100.0), b: _auc(100.0)}, arms)
    assert c.worst.arm.arm_id == b


def test_it_works_on_the_real_observed_values() -> None:
    """A smoke test over the actual knowledge base, not made-up numbers."""
    arms = _plasma_arms(2)
    observed = load_values(arms, BUNDLE)
    c = compare({a.arm_id: observed[a.arm_id] for a in arms}, observed, arms)
    assert c.gmfe.to("dimensionless").magnitude == pytest.approx(1.0)
    assert c.accepted
