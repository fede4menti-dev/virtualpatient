"""Time-varying elimination (vp_pk.modulation) against closed-form solutions.

Arbitrary numbers, not clinical. One compartment, IV bolus D, clearance CL, volume V, and an
elimination factor f(t):  dA/dt = -f(t) · (CL/V) · A  =>  A(t) = D · exp(-(CL/V) · ∫0^t f).

Covers: REQ-042, REQ-033, REQ-012, REQ-011
"""

import numpy as np
import pytest

from vp_audit.sim_snapshot import SolverMethod, SolverSettings
from vp_pk import (
    Bolus,
    ClearanceModulation,
    Compartment,
    Elimination,
    Exchange,
    Infusion,
    LinearPKModel,
    Regimen,
    simulate,
    simulate_reference,
)
from vp_units import quantity, quantity_array

D, CL, V = 100.0, 5.0, 40.0
K = CL / V
TIGHT = SolverSettings(method=SolverMethod.LSODA, rtol=1e-10, atol=1e-12, solver_units="mg_L_h")
ONE = LinearPKModel(
    compartments=(Compartment(name="c", volume=quantity(V, "L")),),
    eliminations=(Elimination(compartment="c", clearance=quantity(CL, "L/h")),),
)
BOLUS = Regimen(doses=(Bolus(time=quantity(0, "h"), amount=quantity(D, "mg"), compartment="c"),))
T_OUT = np.linspace(0, 24, 49)


def mod(grid: "np.ndarray", f: "np.ndarray", name: str = "c") -> ClearanceModulation:
    return ClearanceModulation(
        times=quantity_array(grid, "h"), factors={name: quantity_array(f, "dimensionless")}
    )


def exact_integral(grid: "np.ndarray", f: "np.ndarray", t: float) -> float:
    """∫0^t of the piecewise-linear f: the trapezoid rule is exact on each linear piece."""
    pts = np.append(grid[grid < t], t)
    return float(np.trapezoid(np.interp(pts, grid, f), pts))


def amount(res: object, name: str = "c") -> "np.ndarray":
    return np.asarray(res.amounts[name].to("mg").magnitude)  # type: ignore[attr-defined]


def test_factor_one_changes_nothing() -> None:
    grid = np.linspace(0, 24, 5)
    ref = simulate_reference(ONE, BOLUS, quantity_array(T_OUT, "h"))
    got = simulate(ONE, BOLUS, quantity_array(T_OUT, "h"), TIGHT, modulation=mod(grid, np.ones(5)))
    np.testing.assert_allclose(amount(got), amount(ref), rtol=1e-8)


def test_piecewise_linear_factor_matches_the_exact_integral() -> None:
    """f = 1 until 5 h, falls linearly to 0.2 at 6 h, then stays: represented exactly."""
    grid = np.array([0, 5, 6, 24.0])
    f = np.array([1, 1, 0.2, 0.2])
    res = simulate(ONE, BOLUS, quantity_array(T_OUT, "h"), TIGHT, modulation=mod(grid, f))
    integral = np.array([exact_integral(grid, f, t) for t in T_OUT])
    np.testing.assert_allclose(amount(res), D * np.exp(-K * integral), rtol=1e-7)


def test_smooth_factor_on_a_dense_grid_matches_the_closed_form() -> None:
    """f(t) = 1 + c·exp(-k·t): ∫0^t f = t + c·(1 - exp(-k·t))/k (an inducer wearing off)."""
    c, k = 2.0, 0.3
    grid = np.linspace(0, 24, 4801)
    res = simulate(
        ONE,
        BOLUS,
        quantity_array(T_OUT, "h"),
        TIGHT,
        modulation=mod(grid, 1 + c * np.exp(-k * grid)),
    )
    exact = D * np.exp(-K * (T_OUT + c * (1 - np.exp(-k * T_OUT)) / k))
    np.testing.assert_allclose(amount(res), exact, rtol=1e-5)


def test_grid_refinement_converges_at_second_order() -> None:
    c, k = 2.0, 0.3
    exact = D * np.exp(-K * (T_OUT + c * (1 - np.exp(-k * T_OUT)) / k))
    errs = []
    for n in (121, 241):
        grid = np.linspace(0, 24, n)
        res = simulate(
            ONE,
            BOLUS,
            quantity_array(T_OUT, "h"),
            TIGHT,
            modulation=mod(grid, 1 + c * np.exp(-k * grid)),
        )
        errs.append(float(np.max(np.abs(amount(res) - exact) / exact)))
    assert errs[0] / errs[1] == pytest.approx(4, rel=0.15)


def test_zero_factor_stops_elimination_and_mass_is_conserved() -> None:
    model = LinearPKModel(
        compartments=(
            Compartment(name="c", volume=quantity(V, "L")),
            Compartment(name="p", volume=quantity(60, "L")),
        ),
        eliminations=(Elimination(compartment="c", clearance=quantity(CL, "L/h")),),
        exchanges=(Exchange(a="c", b="p", flow=quantity(8, "L/h")),),
    )
    reg = Regimen(
        doses=(
            Infusion(
                start=quantity(1, "h"),
                duration=quantity(3, "h"),
                amount=quantity(D, "mg"),
                compartment="c",
            ),
        )
    )
    grid = np.array([0, 24.0])
    res = simulate(model, reg, quantity_array(T_OUT, "h"), TIGHT, modulation=mod(grid, np.zeros(2)))
    assert np.max(res.eliminated.to("mg").magnitude) < 1e-9
    assert res.max_mass_balance_error.magnitude < 1e-6
    np.testing.assert_allclose(amount(res, "c")[-1] + amount(res, "p")[-1], D, rtol=1e-8)


def test_irregular_factor_keeps_mass_balance() -> None:
    rng = np.random.default_rng(3)
    grid = np.linspace(0, 24, 97)
    f = rng.uniform(0, 3, grid.size)
    res = simulate(ONE, BOLUS, quantity_array(T_OUT, "h"), TIGHT, modulation=mod(grid, f))
    assert res.max_mass_balance_error.magnitude < 1e-6
    total = amount(res) + res.eliminated.to("mg").magnitude
    np.testing.assert_allclose(total, D, rtol=1e-8)


@pytest.mark.parametrize(
    ("grid", "f", "name", "match"),
    [
        (np.array([0, 24.0]), np.array([1, 1.0]), "nowhere", "unknown compartments"),
        (np.array([0, 12.0]), np.array([1, 1.0]), "c", "never extrapolates"),
    ],
)
def test_bad_modulation_is_refused_at_run_time(
    grid: "np.ndarray", f: "np.ndarray", name: str, match: str
) -> None:
    with pytest.raises(ValueError, match=match):
        simulate(ONE, BOLUS, quantity_array(T_OUT, "h"), TIGHT, modulation=mod(grid, f, name))


def test_compartment_without_elimination_cannot_be_modulated() -> None:
    model = LinearPKModel(
        compartments=(
            Compartment(name="c", volume=quantity(V, "L")),
            Compartment(name="p", volume=quantity(60, "L")),
        ),
        eliminations=(Elimination(compartment="c", clearance=quantity(CL, "L/h")),),
        exchanges=(Exchange(a="c", b="p", flow=quantity(8, "L/h")),),
    )
    with pytest.raises(ValueError, match="no elimination to modulate"):
        simulate(
            model,
            BOLUS,
            quantity_array(T_OUT, "h"),
            TIGHT,
            modulation=mod(np.array([0, 24.0]), np.ones(2), "p"),
        )


@pytest.mark.parametrize(
    ("grid", "f", "match"),
    [
        (np.array([0.0]), np.array([1.0]), "at least two"),
        (np.array([1, 24.0]), np.array([1, 1.0]), "start at 0"),
        (np.array([0, 5, 5.0]), np.array([1, 1, 1.0]), "strictly increasing"),
        (np.array([0, 24.0]), np.array([1, -0.1]), ">= 0"),
        (np.array([0, 24.0]), np.array([1, np.nan]), "NaN"),
        (np.array([0, 24.0]), np.array([1.0]), "one value per grid time"),
    ],
)
def test_malformed_modulation_is_refused(grid: "np.ndarray", f: "np.ndarray", match: str) -> None:
    with pytest.raises(ValueError, match=match):
        mod(grid, f)


def test_factor_must_be_dimensionless() -> None:
    with pytest.raises(ValueError, match=r"DIMENSIONLESS|dimension"):
        ClearanceModulation(
            times=quantity_array(np.array([0, 24.0]), "h"),
            factors={"c": quantity_array(np.array([1, 1.0]), "L/h")},
        )
