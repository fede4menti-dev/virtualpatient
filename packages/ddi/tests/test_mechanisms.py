"""DDI mechanisms against closed forms, limits and properties.

All constants here are arbitrary test values, not drug parameters.

Covers: REQ-042
"""

import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vp_audit import SolverMethod, SolverSettings
from vp_ddi.mechanisms import (
    TdiParameters,
    enzyme_time_course,
    inactivation_rate,
    induction_fold,
    reversible_fraction,
    static_auc_ratio,
    tdi_fraction,
)
from vp_units import Dimension, quantity_array
from vp_units import quantity as q

TIGHT = SolverSettings(method=SolverMethod.LSODA, rtol=1e-10, atol=1e-12, solver_units="h")


def mag(x: object) -> float:
    return float(x.to("").magnitude)  # type: ignore[attr-defined]


def um(v: float) -> object:
    return q(v, "umol/L")


ONE = q(1, "dimensionless")


# ---- reversible ---------------------------------------------------------------------------


def test_reversible_closed_form() -> None:
    assert mag(reversible_fraction(um(2), um(1))) == pytest.approx(1 / 3)
    assert mag(reversible_fraction(um(0), um(1))) == 1


def test_reversible_units_cancel_but_must_match_kind() -> None:
    a = reversible_fraction(q(2000, "nmol/L"), um(1))
    assert mag(a) == pytest.approx(1 / 3)
    with pytest.raises(ValueError, match="molecular weight"):
        reversible_fraction(q(1, "mg/L"), um(1))


def test_bad_inputs_rejected() -> None:
    with pytest.raises(ValueError, match="negative"):
        reversible_fraction(um(-1), um(1))
    with pytest.raises(ValueError, match="greater than zero"):
        reversible_fraction(um(1), um(0))
    with pytest.raises(ValueError, match="concentrations"):
        reversible_fraction(q(1, "mg"), um(1))


def test_aucr_classic_hepatic_reversible_case() -> None:
    """fm = 1, Fg = 1 (no gut effect): AUCR = 1 + [I]/Ki, the textbook result."""
    a = reversible_fraction(um(3), um(1))
    r = static_auc_ratio(fm=ONE, fg=ONE, hepatic=a, gut=ONE)
    assert mag(r) == pytest.approx(4)


def test_aucr_partial_fm() -> None:
    """AUCR = 1 / (fm/(1+I/Ki) + 1 - fm)."""
    a = reversible_fraction(um(3), um(1))
    r = static_auc_ratio(fm=q(0.5, "dimensionless"), fg=ONE, hepatic=a, gut=ONE)
    assert mag(r) == pytest.approx(1 / (0.5 / 4 + 0.5))


def test_aucr_gut_term() -> None:
    """Gut only: AUCR = 1 / (A_g (1 - Fg) + Fg)."""
    a = reversible_fraction(um(1), um(1))
    r = static_auc_ratio(fm=q(0, "dimensionless"), fg=q(0.5, "dimensionless"), hepatic=ONE, gut=a)
    assert mag(r) == pytest.approx(1 / (0.5 * 0.5 + 0.5))


def test_no_interaction_gives_one() -> None:
    r = static_auc_ratio(
        fm=q(0.9, "dimensionless"), fg=q(0.6, "dimensionless"), hepatic=ONE, gut=ONE
    )
    assert mag(r) == pytest.approx(1)


@pytest.mark.parametrize("bad", [-0.1, 1.1])
def test_fractions_out_of_range_rejected(bad: float) -> None:
    with pytest.raises(ValueError, match="fraction"):
        static_auc_ratio(fm=q(bad, "dimensionless"), fg=ONE, hepatic=ONE, gut=ONE)


def test_fg_zero_rejected() -> None:
    with pytest.raises(ValueError, match="Fg"):
        static_auc_ratio(fm=ONE, fg=q(0, "dimensionless"), hepatic=ONE, gut=ONE)


# ---- time-dependent inhibition -------------------------------------------------------------


def test_inactivation_rate_half_max_at_ki() -> None:
    lam = inactivation_rate(um(5), q(0.1, "1/min"), um(5))
    assert lam.to("1/min").magnitude == pytest.approx(0.05)


def test_tdi_steady_state_closed_form() -> None:
    b = tdi_fraction(um(5), q(0.1, "1/min"), um(5), q(0.0005, "1/min"))
    assert mag(b) == pytest.approx(0.0005 / (0.0005 + 0.05))


def test_enzyme_ode_matches_closed_form_for_constant_inhibitor() -> None:
    """Constant [I]: E/E0 = Ess + (1 - Ess) · exp(-(kdeg + λ) t)."""
    kdeg, kinact, ki = q(0.03, "1/h"), q(2.0, "1/h"), um(1)
    i_const = um(0.5)
    times = quantity_array(np.linspace(0, 200, 81), "h", Dimension.TIME)
    e = enzyme_time_course(
        times, lambda _t: i_const, TdiParameters(kinact=kinact, ki_inact=ki, kdeg=kdeg), TIGHT
    )
    lam = 2.0 * 0.5 / 1.5
    ess = 0.03 / (0.03 + lam)
    exact = ess + (1 - ess) * np.exp(-(0.03 + lam) * np.linspace(0, 200, 81))
    np.testing.assert_allclose(e.to("").magnitude, exact, rtol=1e-7, atol=1e-10)


def test_enzyme_recovers_after_inhibitor_stops() -> None:
    """[I] on for 24 h then off: recovery is exp(-kdeg · Δt) back toward 1."""
    kdeg = q(0.05, "1/h")

    def pulse(t: object) -> object:
        return um(1.0) if t.to("h").magnitude <= 24 else um(0.0)  # type: ignore[attr-defined]

    times = quantity_array(np.array([0.0, 24.0, 48.0, 96.0]), "h", Dimension.TIME)
    e = enzyme_time_course(
        times, pulse, TdiParameters(kinact=q(1, "1/h"), ki_inact=um(1), kdeg=kdeg), TIGHT
    ).magnitude
    for k, t in ((2, 48.0), (3, 96.0)):
        expected = 1 - (1 - e[1]) * math.exp(-0.05 * (t - 24))
        assert e[k] == pytest.approx(expected, rel=1e-5)


def test_enzyme_time_course_rejects_unsorted_times() -> None:
    with pytest.raises(ValueError, match="non-decreasing"):
        enzyme_time_course(
            quantity_array(np.array([1.0, 0.0]), "h", Dimension.TIME),
            lambda _t: um(1),
            TdiParameters(kinact=q(1, "1/h"), ki_inact=um(1), kdeg=q(0.1, "1/h")),
            TIGHT,
        )


# ---- induction --------------------------------------------------------------------------


def test_induction_closed_form_and_limits() -> None:
    c = induction_fold(um(1), q(9, "dimensionless"), um(1), q(1, "dimensionless"))
    assert mag(c) == pytest.approx(1 + 9 * 0.5)
    assert mag(induction_fold(um(0), q(9, "dimensionless"), um(1), q(1, "dimensionless"))) == 1
    big = induction_fold(um(1e9), q(9, "dimensionless"), um(1), q(1, "dimensionless"))
    assert mag(big) == pytest.approx(10, rel=1e-6)


def test_induction_lowers_auc() -> None:
    c = induction_fold(um(1), q(9, "dimensionless"), um(1), q(1, "dimensionless"))
    assert (
        mag(
            static_auc_ratio(
                fm=q(0.9, "dimensionless"), fg=q(0.5, "dimensionless"), hepatic=c, gut=c
            )
        )
        < 1
    )


# ---- properties -------------------------------------------------------------------------

conc = st.floats(min_value=0, max_value=1e4)
pos = st.floats(min_value=1e-3, max_value=1e4)
frac = st.floats(min_value=0, max_value=1)
frac_pos = st.floats(min_value=1e-3, max_value=1)


@settings(max_examples=300, deadline=None)
@given(i=conc, ki=pos, fm=frac, fg=frac_pos)
def test_inhibition_never_lowers_auc_and_is_bounded(
    i: float, ki: float, fm: float, fg: float
) -> None:
    a = reversible_fraction(um(i), um(ki))
    r = mag(
        static_auc_ratio(fm=q(fm, "dimensionless"), fg=q(fg, "dimensionless"), hepatic=a, gut=a)
    )
    assert r >= 1 - 1e-12
    # Upper bound when A -> 0: 1 / (Fg · (1 - fm)) (finite unless fm = 1)
    if fm < 1:
        assert r <= 1 / (fg * (1 - fm)) * (1 + 1e-9)


@settings(max_examples=300, deadline=None)
@given(i1=conc, i2=conc, ki=pos)
def test_more_inhibitor_more_inhibition(i1: float, i2: float, ki: float) -> None:
    lo, hi = sorted((i1, i2))
    assert mag(reversible_fraction(um(hi), um(ki))) <= mag(reversible_fraction(um(lo), um(ki)))


@settings(max_examples=300, deadline=None)
@given(i=conc, kinact=pos, ki=pos, kdeg=pos)
def test_tdi_fraction_in_unit_interval(i: float, kinact: float, ki: float, kdeg: float) -> None:
    b = mag(tdi_fraction(um(i), q(kinact, "1/h"), um(ki), q(kdeg, "1/h")))
    assert 0 < b <= 1
