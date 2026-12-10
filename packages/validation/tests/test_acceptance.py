"""Validation acceptance and GMFE regression gate (Q10).

Covers: REQ-060, REQ-061
"""

from vp_validation.acceptance import RegressionCheck, passes


def test_threshold() -> None:
    assert passes(0.9)
    assert not passes(0.89)


def test_regression() -> None:
    assert not RegressionCheck("x", 1.5, 1.6).regressed
    assert RegressionCheck("x", 1.5, 1.7).regressed
