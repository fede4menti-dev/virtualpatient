"""PD model library against exact solutions (SPEC §8.4, §14 tests first).

Arbitrary constants, not clinical: what is checked is the mathematics.

Covers: REQ-044, REQ-010, REQ-011
"""

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vp_audit import SolverMethod, SolverSettings
from vp_pd import (
    ConcentrationProfile,
    IndirectKind,
    IndirectResponse,
    effect_site,
    indirect_response,
    sigmoid_emax,
)
from vp_units import quantity, quantity_array

TIGHT = SolverSettings(method=SolverMethod.LSODA, rtol=1e-10, atol=1e-12, solver_units="r/R0")


def q(v: float, u: str):  # type: ignore[no-untyped-def]
    return quantity(v, u)


def conc(values: list[float] | np.ndarray) -> object:
    return quantity_array(np.asarray(values, dtype=float), "mg/L")


def hours(values: list[float] | np.ndarray) -> object:
    return quantity_array(np.asarray(values, dtype=float), "h")


def profile(t: np.ndarray, c: np.ndarray) -> ConcentrationProfile:
    return ConcentrationProfile(times=hours(t), concentration=conc(c))


# --- Sigmoid Emax ------------------------------------------------------------------------


def emax_at(c: list[float], n: float = 1.0, emax: float = 40.0) -> np.ndarray:
    e = sigmoid_emax(
        conc(c),
        e0=q(10, "mmol/L"),
        emax=q(emax, "mmol/L"),
        ec50=q(2, "mg/L"),
        hill=q(n, "dimensionless"),
    )
    return np.asarray(e.to("mmol/L").magnitude)


def test_emax_reference_points() -> None:
    e = emax_at([0.0, 2.0, 1e12])
    assert e[0] == pytest.approx(10)
    assert e[1] == pytest.approx(30)  # half of Emax at EC50
    assert e[2] == pytest.approx(50, rel=1e-9)


@pytest.mark.parametrize("n", [0.5, 1.0, 3.0])
def test_emax_matches_textbook_form(n: float) -> None:
    c = np.array([0.1, 1.0, 3.0, 20.0])
    want = 10 + 40 * c**n / (2**n + c**n)
    assert emax_at(list(c), n) == pytest.approx(want, rel=1e-12)


def test_emax_can_fall_with_concentration() -> None:
    e = emax_at([0.0, 2.0], emax=-8)
    assert e == pytest.approx([10, 6])


@settings(max_examples=60, deadline=None)
@given(
    st.lists(st.floats(0, 1e6), min_size=2, max_size=10).map(sorted),
    st.floats(0.2, 6),
)
def test_emax_is_monotone_and_bounded(c: list[float], n: float) -> None:
    e = emax_at(c, n)
    assert np.all(np.diff(e) >= -1e-9)
    assert np.all((e >= 10 - 1e-9) & (e <= 50 + 1e-9))


@pytest.mark.parametrize(
    ("kwargs", "fragment"),
    [
        ({"ec50": q(0, "mg/L")}, "EC50"),
        ({"ec50": q(2, "umol/L")}, "molar"),
        ({"hill": q(0, "dimensionless")}, "Hill"),
        ({"emax": q(1, "mg/L")}, "same kind"),
    ],
)
def test_emax_refusals(kwargs: dict[str, object], fragment: str) -> None:
    base: dict[str, object] = {
        "e0": q(10, "mmol/L"),
        "emax": q(40, "mmol/L"),
        "ec50": q(2, "mg/L"),
        "hill": q(1, "dimensionless"),
    }
    base.update(kwargs)
    with pytest.raises(ValueError, match=fragment):
        sigmoid_emax(conc([1.0]), **base)  # type: ignore[arg-type]


def test_emax_refuses_negative_concentration() -> None:
    with pytest.raises(ValueError, match="negative"):
        emax_at([-1.0])


# --- Effect compartment ------------------------------------------------------------------


def test_step_input_is_exact() -> None:
    t = np.linspace(0, 10, 11)
    ce = effect_site(
        profile(t, np.full_like(t, 4.0)), ke0=q(0.7, "1/h"), initial=q(0, "mg/L"), grid=hours(t)
    )
    assert ce.to("mg/L").magnitude == pytest.approx(4 * (1 - np.exp(-0.7 * t)), rel=1e-12)


def test_linear_ramp_is_exact() -> None:
    # Cp = b t from Ce(0) = 0: Ce = b (t - (1 - e^-kt) / k).
    b, k = 1.5, 0.3
    knots = np.array([0.0, 20.0])
    grid = np.linspace(0, 20, 41)
    ce = effect_site(
        profile(knots, b * knots), ke0=q(k, "1/h"), initial=q(0, "mg/L"), grid=hours(grid)
    )
    want = b * (grid - (1 - np.exp(-k * grid)) / k)
    assert ce.to("mg/L").magnitude == pytest.approx(want, rel=1e-12, abs=1e-14)


def test_tiny_steps_stay_accurate() -> None:
    # x = ke0 · Δ far below 1e-4 uses the series; the direct form would lose digits.
    b, k = 2.0, 1e-3
    grid = np.linspace(0, 1e-2, 101)
    ce = effect_site(
        profile(grid, b * grid), ke0=q(k, "1/h"), initial=q(0, "mg/L"), grid=hours(grid)
    )
    want = b * (grid - (-np.expm1(-k * grid)) / k)
    assert ce.to("mg/L").magnitude == pytest.approx(want, rel=1e-9, abs=1e-18)


def test_exponential_plasma_converges_at_second_order() -> None:
    # Cp = C0 e^-kt: Ce = C0 ke0 (e^-kt - e^-ke0 t) / (ke0 - k).
    c0, k, ke0 = 10.0, 0.2, 1.1

    def err(n: int) -> float:
        t = np.linspace(0, 12, n)
        ce = effect_site(
            profile(t, c0 * np.exp(-k * t)), ke0=q(ke0, "1/h"), initial=q(0, "mg/L"), grid=hours(t)
        )
        want = c0 * ke0 * (np.exp(-k * t) - np.exp(-ke0 * t)) / (ke0 - k)
        return float(np.max(np.abs(ce.to("mg/L").magnitude - want)))

    e1, e2 = err(201), err(401)
    assert e2 < e1 / 3.5
    assert e2 < 1e-4


def test_output_grid_need_not_match_profile_points() -> None:
    t = np.linspace(0, 10, 11)
    full = effect_site(
        profile(t, np.full_like(t, 3.0)), ke0=q(0.5, "1/h"), initial=q(1, "mg/L"), grid=hours(t)
    )
    some = effect_site(
        profile(t, np.full_like(t, 3.0)),
        ke0=q(0.5, "1/h"),
        initial=q(1, "mg/L"),
        grid=hours([0, 2.5, 7.25]),
    )
    want = 3 + (1 - 3) * np.exp(-0.5 * np.array([0, 2.5, 7.25]))
    assert some.to("mg/L").magnitude == pytest.approx(want, rel=1e-12)
    assert full.to("mg/L").magnitude[-1] == pytest.approx(3 - 2 * np.exp(-5), rel=1e-12)


def test_effect_site_refuses_what_it_cannot_cover() -> None:
    t = np.linspace(0, 10, 11)
    p = profile(t, np.ones_like(t))
    with pytest.raises(ValueError, match="does not cover"):
        effect_site(p, ke0=q(1, "1/h"), initial=q(0, "mg/L"), grid=hours([0, 11]))
    with pytest.raises(ValueError, match="ke0"):
        effect_site(p, ke0=q(0, "1/h"), initial=q(0, "mg/L"), grid=hours([0, 1]))
    with pytest.raises(ValueError, match="initial"):
        effect_site(p, ke0=q(1, "1/h"), initial=q(-1, "mg/L"), grid=hours([0, 1]))


# --- Indirect response -------------------------------------------------------------------

KIN, KOUT, C50, MAX = 6.0, 0.5, 2.0, 0.8


def model(kind: IndirectKind, max_effect: float = MAX) -> IndirectResponse:
    return IndirectResponse(
        kind=kind,
        kin=q(KIN, "mmol/L/h"),
        kout=q(KOUT, "1/h"),
        max_effect=q(max_effect, "dimensionless"),
        c50=q(C50, "mg/L"),
    )


def closed_form(kind: IndirectKind, c: float, t: np.ndarray) -> np.ndarray:
    """Exact R(t) at constant C from baseline R0 = kin / kout."""
    f = MAX * c / (C50 + c)
    r0 = KIN / KOUT
    if kind is IndirectKind.INHIBIT_PRODUCTION:
        k, rss = KOUT, KIN * (1 - f) / KOUT
    elif kind is IndirectKind.INHIBIT_LOSS:
        k = KOUT * (1 - f)
        rss = KIN / k
    elif kind is IndirectKind.STIMULATE_PRODUCTION:
        k, rss = KOUT, KIN * (1 + f) / KOUT
    else:
        k = KOUT * (1 + f)
        rss = KIN / k
    return rss + (r0 - rss) * np.exp(-k * t)


@pytest.mark.parametrize("kind", list(IndirectKind))
def test_constant_concentration_matches_closed_form(kind: IndirectKind) -> None:
    t = np.linspace(0, 30, 61)
    r = indirect_response(model(kind), profile(t, np.full_like(t, 3.0)), hours(t), TIGHT)
    assert r.to("mmol/L").magnitude == pytest.approx(closed_form(kind, 3.0, t), rel=1e-7)


@pytest.mark.parametrize("kind", list(IndirectKind))
def test_no_drug_stays_at_baseline(kind: IndirectKind) -> None:
    t = np.linspace(0, 30, 31)
    r = indirect_response(model(kind), profile(t, np.zeros_like(t)), hours(t), TIGHT)
    assert r.to("mmol/L").magnitude == pytest.approx(np.full_like(t, KIN / KOUT), rel=1e-9)


def test_directions_of_the_four_models() -> None:
    t = np.linspace(0, 30, 31)
    p = profile(t, np.full_like(t, 3.0))
    end = {
        k: float(indirect_response(model(k), p, hours(t), TIGHT).to("mmol/L").magnitude[-1])
        for k in IndirectKind
    }
    r0 = KIN / KOUT
    assert end[IndirectKind.INHIBIT_PRODUCTION] < r0
    assert end[IndirectKind.INHIBIT_LOSS] > r0
    assert end[IndirectKind.STIMULATE_PRODUCTION] > r0
    assert end[IndirectKind.STIMULATE_LOSS] < r0


def test_response_lags_a_drug_pulse_and_returns() -> None:
    # Delay: the response peaks after the concentration does and goes back to baseline.
    t = np.linspace(0, 60, 601)
    c = 8 * np.exp(-0.4 * t) * (1 - np.exp(-3 * t))
    r = indirect_response(model(IndirectKind.STIMULATE_PRODUCTION), profile(t, c), hours(t), TIGHT)
    v = r.to("mmol/L").magnitude
    assert t[np.argmax(v)] > t[np.argmax(c)]
    assert v[-1] == pytest.approx(KIN / KOUT, rel=1e-3)


@pytest.mark.parametrize(
    ("kind", "max_effect", "fragment"),
    [
        (IndirectKind.INHIBIT_PRODUCTION, 1.2, "Imax"),
        (IndirectKind.INHIBIT_LOSS, 0.0, "Imax"),
        (IndirectKind.STIMULATE_LOSS, 0.0, "Smax"),
    ],
)
def test_indirect_refusals(kind: IndirectKind, max_effect: float, fragment: str) -> None:
    with pytest.raises(ValueError, match=fragment):
        model(kind, max_effect)


def test_profile_refusals() -> None:
    with pytest.raises(ValueError, match="negative"):
        profile(np.array([0.0, 1.0]), np.array([1.0, -1.0]))
    with pytest.raises(ValueError, match="increasing"):
        profile(np.array([0.0, 0.0]), np.array([1.0, 1.0]))
    with pytest.raises(ValueError, match="molar"):
        ConcentrationProfile(
            times=hours([0, 1]), concentration=quantity_array(np.array([1.0, 1.0]), "umol/L")
        )
