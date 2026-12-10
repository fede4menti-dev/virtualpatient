"""Tests for automatic KB checks (P0-10). Values are arbitrary.

Covers: REQ-023
"""

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from vp_core import PlaceholderUsedError
from vp_evidence import Interval, check_plausibility, check_unit, intervals_conflict
from vp_units import Dimension, quantity


def iv(lo: float, hi: float, unit: str = "L/h") -> Interval:
    return Interval(low=quantity(lo, unit), high=quantity(hi, unit))


def test_unit_check() -> None:
    assert check_unit("mL/min", Dimension.VOLUMETRIC_FLOW) == []
    assert check_unit("mg", Dimension.VOLUMETRIC_FLOW)[0].code == "UNIT_INVALID"
    assert check_unit("furlongs", Dimension.MASS)[0].code == "UNIT_INVALID"


def test_plausibility() -> None:
    rng = iv(1, 10)
    assert check_plausibility(quantity(5, "L/h"), rng) == []
    assert check_plausibility(quantity(10, "L/h"), rng) == []  # boundary inside
    assert check_plausibility(quantity(500, "mL/min"), rng)[0].code == "OUTSIDE_PLAUSIBLE_RANGE"
    assert check_plausibility(quantity(5, "mg"), rng)[0].code == "PLAUSIBILITY_DIMENSION_MISMATCH"


def test_interval_must_be_ordered_and_same_dimension() -> None:
    with pytest.raises(ValidationError):
        iv(5, 1)
    with pytest.raises(ValidationError):
        Interval(low=quantity(1, "L/h"), high=quantity(2, "mg"))


def test_conflict_uses_units() -> None:
    assert not intervals_conflict(iv(1, 2), iv(1.5, 3))
    assert intervals_conflict(iv(1, 2), iv(3, 4))
    # 1-2 L/h vs 20-30 mL/min (= 1.2-1.8 L/h): overlap
    assert not intervals_conflict(iv(1, 2), iv(20, 30, "mL/min"))


def test_missing_interval_is_pending_decision() -> None:
    with pytest.raises(PlaceholderUsedError, match="Q4"):
        intervals_conflict(iv(1, 2), None)


pos = st.floats(min_value=0, max_value=1e6, allow_nan=False)


@given(a=st.tuples(pos, pos), b=st.tuples(pos, pos))
def test_conflict_symmetric(a: tuple[float, float], b: tuple[float, float]) -> None:
    ia, ib = iv(*sorted(a)), iv(*sorted(b))
    assert intervals_conflict(ia, ib) == intervals_conflict(ib, ia)
