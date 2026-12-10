"""AUC by trapezoidal rules vs exact integrals (Riemann-type sums). Arbitrary magnitudes.

Covers: REQ-060
"""

import itertools

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vp_pk.nca import AucMethod, NegativeBeyondNoiseError, auc, cmax_tmax, zero_solver_noise
from vp_units import quantity, quantity_array


def mono(c0: float, k: float, end: float, n: int):  # type: ignore[no-untyped-def]
    t = np.linspace(0, end, n)
    return quantity_array(t, "h"), quantity_array(c0 * np.exp(-k * t), "mg/L")


def exact_mono(c0: float, k: float, end: float) -> float:
    return c0 / k * -np.expm1(-k * end)


@settings(deadline=None)
@given(c0=st.floats(0.01, 100), k=st.floats(0.01, 2), end=st.floats(1, 72))
def test_log_down_exact_for_monoexponential(c0: float, k: float, end: float) -> None:
    t, c = mono(c0, k, end, 7)
    got = auc(t, c, AucMethod.LINEAR_UP_LOG_DOWN).to("mg*h/L").magnitude
    assert got == pytest.approx(exact_mono(c0, k, end), rel=1e-9)


def test_linear_trapezoid_is_second_order() -> None:
    """Halving the step cuts the error ~4x (second order); a left Riemann sum only ~2x."""
    c0, k, end = 10.0, 0.3, 24.0
    exact = exact_mono(c0, k, end)
    errs, left_errs = [], []
    for n in (25, 49, 97, 193):
        t, c = mono(c0, k, end, n)
        errs.append(abs(auc(t, c, AucMethod.LINEAR).magnitude - exact))
        tt, cc = t.magnitude, c.magnitude
        left_errs.append(abs(float(np.sum(cc[:-1] * np.diff(tt))) - exact))
    ratios = [a / b for a, b in itertools.pairwise(errs)]
    left_ratios = [a / b for a, b in itertools.pairwise(left_errs)]
    assert all(3.9 < r < 4.1 for r in ratios), ratios
    assert all(1.9 < r < 2.1 for r in left_ratios), left_ratios


def test_linear_trapezoid_overestimates_convex_decline() -> None:
    t, c = mono(10, 0.5, 24, 9)
    assert auc(t, c, AucMethod.LINEAR).magnitude > exact_mono(10, 0.5, 24)


def test_rising_segment_uses_linear_rule() -> None:
    t = quantity_array(np.array([0.0, 1.0, 2.0]), "h")
    c = quantity_array(np.array([0.0, 4.0, 2.0]), "mg/L")
    a = auc(t, c, AucMethod.LINEAR_UP_LOG_DOWN).magnitude
    assert a == pytest.approx(2.0 + 2.0 / np.log(2.0))


def test_units_and_validation() -> None:
    t = quantity_array(np.array([0.0, 60.0, 120.0]), "min")
    c = quantity_array(np.array([1.0, 1.0, 1.0]), "µg/mL")
    assert auc(t, c, AucMethod.LINEAR).to("mg*h/L").magnitude == pytest.approx(2.0)
    with pytest.raises(ValueError, match="strictly increasing"):
        auc(
            quantity_array(np.array([0.0, 0.0]), "h"),
            quantity_array(np.array([1.0, 1.0]), "mg/L"),
            AucMethod.LINEAR,
        )
    with pytest.raises(ValueError, match="negative"):
        auc(
            quantity_array(np.array([0.0, 1.0]), "h"),
            quantity_array(np.array([1.0, -1.0]), "mg/L"),
            AucMethod.LINEAR,
        )


def test_cmax_tmax_first_occurrence() -> None:
    t = quantity_array(np.array([0.0, 1.0, 2.0, 3.0]), "h")
    c = quantity_array(np.array([0.0, 5.0, 5.0, 1.0]), "mg/L")
    cmax, tmax = cmax_tmax(t, c)
    assert cmax.magnitude == 5.0
    assert tmax.magnitude == 1.0


def test_zero_solver_noise_reports_changes() -> None:
    c = quantity_array(np.array([1.0, -1e-14, 0.5, -2e-15]), "mg/L")
    cleaned, n = zero_solver_noise(c, quantity(1e-12, "mg/L"))
    assert n == 2
    assert cleaned.magnitude.tolist() == [1.0, 0.0, 0.5, 0.0]


def test_zero_solver_noise_refuses_real_negatives() -> None:
    c = quantity_array(np.array([1.0, -1e-3]), "mg/L")
    with pytest.raises(NegativeBeyondNoiseError):
        zero_solver_noise(c, quantity(1e-12, "mg/L"))


def test_zero_solver_noise_floor_units_and_sign() -> None:
    c = quantity_array(np.array([1.0, -5e-13]), "mg/L")
    _, n = zero_solver_noise(c, quantity(1e-6, "ng/mL"))  # 1e-9 mg/L
    assert n == 1
    with pytest.raises(ValueError, match=">= 0"):
        zero_solver_noise(c, quantity(-1, "mg/L"))
