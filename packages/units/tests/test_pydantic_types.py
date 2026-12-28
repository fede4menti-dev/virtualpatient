"""The pydantic wire types for quantities (SPEC §14, REQ-002)."""

import pytest
from pydantic import BaseModel, ValidationError

from vp_units.pydantic_types import Mass


def test_a_non_finite_magnitude_is_refused() -> None:
    """NaN and the infinities are not measurements, whatever unit they carry.

    Covers: REQ-002
    Python's JSON reader accepts the tokens NaN, Infinity and -Infinity, so one reached the
    engine through the wire types and came back as a bare 500 (docs/FAULT_LIST.md F-114).
    """

    class M(BaseModel):
        m: Mass

    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValidationError, match="not a measurable value"):
            M(m={"value": bad, "unit": "mg"})  # type: ignore[arg-type]

    # A finite value in the same shape still passes.
    assert M(m={"value": 2.5, "unit": "mg"}).m.magnitude == pytest.approx(2.5)  # type: ignore[arg-type]
