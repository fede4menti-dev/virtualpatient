"""GMFE and fold-error tests (SPEC §1 formula). Arbitrary values.

Covers: REQ-060
"""

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from vp_units import quantity, quantity_array
from vp_validation import fold_errors, fraction_within_fold, gmfe


def arr(xs: list[float], unit: str = "mg*h/L"):  # type: ignore[no-untyped-def]
    return quantity_array(np.array(xs), unit)


def test_perfect_prediction_gmfe_one() -> None:
    assert gmfe(arr([1, 2, 3]), arr([1, 2, 3])).magnitude == pytest.approx(1)


def test_gmfe_symmetric_in_direction() -> None:
    # 2x over and 2x under both count as a factor of 2
    assert gmfe(arr([2, 0.5]), arr([1, 1])).magnitude == pytest.approx(2)


def test_gmfe_worked_example() -> None:
    # fold errors 2 and 1 -> mean |log10| = log10(2)/2 -> GMFE = sqrt(2)
    assert gmfe(arr([2, 1]), arr([1, 1])).magnitude == pytest.approx(np.sqrt(2))


def test_units_converted_before_comparison() -> None:
    assert gmfe(arr([1000], "µg*h/L"), arr([1])).magnitude == pytest.approx(1)


def test_fold_errors_and_fraction() -> None:
    fe = fold_errors(arr([2, 1, 3]), arr([1, 1, 1])).magnitude
    assert fe.tolist() == [2, 1, 3]
    two = quantity(2, "dimensionless")
    assert fraction_within_fold(arr([2, 1, 3]), arr([1, 1, 1]), two).magnitude == pytest.approx(
        2 / 3
    )


@pytest.mark.parametrize("bad", [[0.0], [-1.0]])
def test_non_positive_rejected(bad: list[float]) -> None:
    with pytest.raises(ValueError, match="positive"):
        gmfe(arr(bad), arr([1.0]))


@given(st.lists(st.floats(0.01, 100), min_size=1, max_size=20), st.floats(0.01, 100))
def test_gmfe_at_least_one_and_scale_invariant(xs: list[float], s: float) -> None:
    obs = arr([1.0] * len(xs))
    g = gmfe(arr(xs), obs).magnitude
    assert g >= 1 - 1e-12
    assert gmfe(arr([x * s for x in xs]), arr([s] * len(xs))).magnitude == pytest.approx(g)
