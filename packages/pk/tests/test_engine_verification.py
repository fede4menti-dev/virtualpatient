"""Numerical verification of the PK engine (SPEC §10: solver vs analytical solutions).

Three independent answers are compared:
1. the production stiff ODE solver (vp_pk.simulate),
2. the exact matrix-exponential solution (vp_pk.simulate_reference),
3. textbook closed forms (vp_pk.analytical).

All parameter values are arbitrary numbers chosen to span a wide numerical range; they are
NOT physiological values and must never be used as such.

Covers: REQ-011, REQ-012, REQ-013
"""

import numpy as np
import pytest
import scipy.integrate
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from vp_audit import SolverMethod, SolverSettings
from vp_pk import (
    Bolus,
    Compartment,
    Depot,
    DepotDose,
    Elimination,
    Exchange,
    Flow,
    Infusion,
    LinearPKModel,
    MassBalanceError,
    Regimen,
    engine,
    simulate,
    simulate_reference,
)
from vp_pk import analytical as an
from vp_units import quantity, quantity_array

# rtol 1e-8 is tight but inside every method's working range. An earlier rtol 1e-10 pushed the
# self-check re-solve (tolerances / 10) below BDF's floor, which then failed loudly
# (VALIDATION.md N-6; failure handling pinned by test_solver_failure_raises_never_returns_partial).
TIGHT = SolverSettings(method=SolverMethod.BDF, rtol=1e-8, atol=1e-10, solver_units="mg_L_h")
HYP = settings(max_examples=60, deadline=None, suppress_health_check=[HealthCheck.too_slow])
HYP_RANDOM = settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])

vol = st.floats(1, 500)
cl = st.floats(0.01, 100)
ka = st.floats(0.05, 20)
dose = st.floats(0.1, 1000)
flow = st.floats(0.1, 100)


def q(v: float, u: str):  # type: ignore[no-untyped-def]
    return quantity(v, u)


def times(end: float = 72, n: int = 97):  # type: ignore[no-untyped-def]
    return quantity_array(np.linspace(0, end, n), "h")


def one_cpt(v: float, c: float, k_a: float | None = None) -> LinearPKModel:
    depots = (Depot(name="gut", target="central", ka=q(k_a, "1/h")),) if k_a else ()
    return LinearPKModel(
        compartments=(Compartment(name="central", volume=q(v, "L")),),
        eliminations=(Elimination(compartment="central", clearance=q(c, "L/h")),),
        depots=depots,
    )


def close(num, exact, scale: float, tol: float = 1e-6) -> None:  # type: ignore[no-untyped-def]
    """Max abs error relative to the natural concentration scale of the problem (dose / V).

    Measuring against the largest *sampled* value is wrong: a short infusion or fast
    absorption can peak between samples (found 2026-12-10, see VALIDATION.md N-1).
    """
    a = num.to("mg/L").magnitude
    b = exact.to("mg/L").magnitude
    assert float(np.max(np.abs(a - b))) / scale <= tol


# ---------------- engine vs closed forms ----------------


@HYP
@given(d=dose, v=vol, c=cl)
def test_iv_bolus_matches_closed_form(d: float, v: float, c: float) -> None:
    t = times()
    r = simulate(
        one_cpt(v, c),
        Regimen(doses=(Bolus(time=q(0, "h"), amount=q(d, "mg"), compartment="central"),)),
        t,
        TIGHT,
    )
    close(
        r.concentrations["central"],
        an.one_cpt_iv_bolus(q(d, "mg"), q(v, "L"), q(c, "L/h"), t),
        d / v,
    )


@HYP
@given(d=dose, v=vol, c=cl, dur=st.floats(0.1, 24))
def test_infusion_matches_closed_form(d: float, v: float, c: float, dur: float) -> None:
    t = times()
    reg = Regimen(
        doses=(
            Infusion(
                start=q(0, "h"), duration=q(dur, "h"), amount=q(d, "mg"), compartment="central"
            ),
        )
    )
    r = simulate(one_cpt(v, c), reg, t, TIGHT)
    exact = an.one_cpt_infusion(
        q(d, "mg"), duration=q(dur, "h"), volume=q(v, "L"), clearance=q(c, "L/h"), t=t
    )
    close(r.concentrations["central"], exact, d / v)


@HYP
@given(d=dose, v=vol, c=cl, a=ka, f=st.floats(0, 1))
def test_oral_matches_bateman(d: float, v: float, c: float, a: float, f: float) -> None:
    t = times()
    reg = Regimen(
        doses=(
            DepotDose(
                time=q(0, "h"),
                amount=q(d, "mg"),
                depot="gut",
                bioavailability=q(f, "dimensionless"),
            ),
        )
    )
    r = simulate(one_cpt(v, c, a), reg, t, TIGHT)
    exact = an.one_cpt_first_order_absorption(
        q(d, "mg"),
        bioavailability=q(f, "dimensionless"),
        ka=q(a, "1/h"),
        volume=q(v, "L"),
        clearance=q(c, "L/h"),
        t=t,
    )
    if f == 0:
        assert np.all(r.concentrations["central"].magnitude == 0)
    else:
        # Scale by the administered dose, not the absorbed fraction: the solver's accuracy
        # contract is absolute in mg (atol). With F ~ 1e-99 the absorbed amount is physically
        # zero and an F-relative check demanded precision far below atol (VALIDATION.md N-7).
        close(r.concentrations["central"], exact, d / v)


@HYP
@given(d=dose, v1=vol, v2=vol, c=cl, qq=flow)
def test_two_cpt_matches_closed_form(d: float, v1: float, v2: float, c: float, qq: float) -> None:
    t = times()
    model = LinearPKModel(
        compartments=(
            Compartment(name="central", volume=q(v1, "L")),
            Compartment(name="peripheral", volume=q(v2, "L")),
        ),
        eliminations=(Elimination(compartment="central", clearance=q(c, "L/h")),),
        exchanges=(Exchange(a="central", b="peripheral", flow=q(qq, "L/h")),),
    )
    reg = Regimen(doses=(Bolus(time=q(0, "h"), amount=q(d, "mg"), compartment="central"),))
    r = simulate(model, reg, t, TIGHT)
    exact = an.two_cpt_iv_bolus(
        q(d, "mg"), v1=q(v1, "L"), clearance=q(c, "L/h"), q=q(qq, "L/h"), v2=q(v2, "L"), t=t
    )
    close(r.concentrations["central"], exact, d / v1)


# ---------------- engine vs exact matrix exponential, random models and regimens -------------


@st.composite
def model_and_regimen(draw: st.DrawFn) -> tuple[LinearPKModel, Regimen]:
    n = draw(st.integers(1, 5))
    names = [f"c{i}" for i in range(n)]
    comps = tuple(Compartment(name=nm, volume=q(draw(vol), "L")) for nm in names)
    elim = tuple(
        Elimination(compartment=nm, clearance=q(draw(cl), "L/h"))
        for nm in names
        if draw(st.booleans())
    )
    exch = tuple(
        Exchange(a=names[i], b=names[j], flow=q(draw(flow), "L/h"))
        for i in range(n)
        for j in range(i + 1, n)
        if draw(st.booleans())
    )
    # Directional flows (PBPK blood flows and metabolism); target None = out of the body.
    flows = tuple(
        Flow(
            source=names[i],
            target=draw(st.sampled_from([None, *[nm for nm in names if nm != names[i]]])),
            clearance=q(draw(flow), "L/h"),
            partition=q(draw(st.floats(0.05, 50)), "dimensionless"),
        )
        for i in range(n)
        if draw(st.booleans())
    )
    depots = tuple(
        Depot(
            name=f"d{i}",
            target=draw(st.sampled_from(names)),
            ka=q(draw(ka), "1/h"),
            availability=q(draw(st.floats(0, 1)), "dimensionless"),
        )
        for i in range(draw(st.integers(0, 2)))
    )
    model = LinearPKModel(
        compartments=comps, eliminations=elim, exchanges=exch, flows=flows, depots=depots
    )
    doses: list[Bolus | Infusion | DepotDose] = []
    for _ in range(draw(st.integers(1, 6))):
        t0 = q(draw(st.floats(0, 48)), "h")
        amt = q(draw(dose), "mg")
        kind = draw(
            st.sampled_from(["bolus", "infusion", "depot"] if depots else ["bolus", "infusion"])
        )
        if kind == "bolus":
            doses.append(Bolus(time=t0, amount=amt, compartment=draw(st.sampled_from(names))))
        elif kind == "infusion":
            doses.append(
                Infusion(
                    start=t0,
                    duration=q(draw(st.floats(0.05, 24)), "h"),
                    amount=amt,
                    compartment=draw(st.sampled_from(names)),
                )
            )
        else:
            doses.append(
                DepotDose(
                    time=t0,
                    amount=amt,
                    depot=draw(st.sampled_from([d.name for d in depots])),
                    bioavailability=q(draw(st.floats(0, 1)), "dimensionless"),
                )
            )
    return model, Regimen(doses=tuple(doses))


@pytest.mark.parametrize("method", list(SolverMethod))
@HYP_RANDOM
@given(mr=model_and_regimen())
def test_random_models_match_exact_and_conserve_mass(
    method: SolverMethod, mr: tuple[LinearPKModel, Regimen]
) -> None:
    model, reg = mr
    s = SolverSettings(method=method, rtol=1e-8, atol=1e-10, solver_units="mg_L_h")
    t = times(96, 193)
    num = simulate(model, reg, t, s)  # raises MassBalanceError if mass is not conserved
    ref = simulate_reference(model, reg, t)
    for name in model.compartment_names:
        a = num.amounts[name].to("mg").magnitude
        b = ref.amounts[name].to("mg").magnitude
        scale = max(float(ref.dosed.to("mg").magnitude.max()), 1e-300)
        assert float(np.max(np.abs(a - b))) / scale <= 1e-6, name


# ---------------- edge cases ----------------


def test_zero_dose() -> None:
    r = simulate(
        one_cpt(10, 1),
        Regimen(doses=(Bolus(time=q(0, "h"), amount=q(0, "mg"), compartment="central"),)),
        times(),
        TIGHT,
    )
    assert np.all(r.concentrations["central"].magnitude == 0)


def test_no_elimination_conserves_amount() -> None:
    model = LinearPKModel(compartments=(Compartment(name="central", volume=q(10, "L")),))
    r = simulate(
        model,
        Regimen(doses=(Bolus(time=q(0, "h"), amount=q(100, "mg"), compartment="central"),)),
        times(),
        TIGHT,
    )
    assert np.allclose(r.amounts["central"].to("mg").magnitude, 100, rtol=1e-12)


def test_output_at_dose_time_includes_the_dose() -> None:
    t = quantity_array(np.array([0.0, 5.0, 5.0, 10.0]), "h")
    reg = Regimen(doses=(Bolus(time=q(5, "h"), amount=q(100, "mg"), compartment="central"),))
    r = simulate(one_cpt(10, 1), reg, t, TIGHT)
    c = r.concentrations["central"].to("mg/L").magnitude
    assert c[0] == 0
    assert c[1] == pytest.approx(10)
    assert c[2] == pytest.approx(10)


def test_two_boluses_same_time_add() -> None:
    b = Bolus(time=q(0, "h"), amount=q(50, "mg"), compartment="central")
    r = simulate(one_cpt(10, 1), Regimen(doses=(b, b)), times(1, 2), TIGHT)
    assert r.concentrations["central"].to("mg/L").magnitude[0] == pytest.approx(10)


def test_dose_after_horizon_ignored_and_not_counted() -> None:
    reg = Regimen(doses=(Bolus(time=q(100, "h"), amount=q(50, "mg"), compartment="central"),))
    r = simulate(one_cpt(10, 1), reg, times(24, 5), TIGHT)
    assert np.all(r.dosed.magnitude == 0)


def test_unit_conversion_at_boundary() -> None:
    """Same physics expressed in different units gives the same answer."""
    a = simulate(
        one_cpt(10, 1),
        Regimen(doses=(Bolus(time=q(0, "h"), amount=q(100, "mg"), compartment="central"),)),
        times(),
        TIGHT,
    )
    model = LinearPKModel(
        compartments=(Compartment(name="central", volume=q(10000, "mL")),),
        eliminations=(Elimination(compartment="central", clearance=q(1000 / 60, "mL/min")),),
    )
    b = simulate(
        model,
        Regimen(doses=(Bolus(time=q(0, "min"), amount=q(0.1, "g"), compartment="central"),)),
        quantity_array(np.linspace(0, 72 * 60, 97), "min"),
        TIGHT,
    )
    assert np.allclose(
        a.concentrations["central"].magnitude,
        b.concentrations["central"].to("mg/L").magnitude,
        rtol=1e-8,
    )


def test_wrong_solver_units_rejected() -> None:
    s = SolverSettings(method=SolverMethod.BDF, rtol=1e-8, atol=1e-10, solver_units="other")
    with pytest.raises(ValueError, match="solver_units"):
        simulate(
            one_cpt(10, 1),
            Regimen(doses=(Bolus(time=q(0, "h"), amount=q(1, "mg"), compartment="central"),)),
            times(),
            s,
        )


def test_loose_tolerance_is_reported_not_hidden() -> None:
    """A badly configured solver must be visible in the result.

    The original version of this test expected MassBalanceError. That premise was wrong:
    stiff solvers conserve total mass even when the curve is inaccurate (VALIDATION.md N-5),
    so the engine now reports a numerical error estimate instead. We check both that the
    estimate is large and that it is genuinely an error against the exact solution.
    """
    loose = SolverSettings(method=SolverMethod.RADAU, rtol=1e-1, atol=1e-1, solver_units="mg_L_h")
    model = LinearPKModel(
        compartments=(
            Compartment(name="a", volume=q(1, "L")),
            Compartment(name="b", volume=q(500, "L")),
        ),
        eliminations=(Elimination(compartment="a", clearance=q(50, "L/h")),),
        exchanges=(Exchange(a="a", b="b", flow=q(100, "L/h")),),
    )
    reg = Regimen(doses=(Bolus(time=q(0, "h"), amount=q(1, "mg"), compartment="a"),))
    r = simulate(model, reg, times(), loose)
    ref = simulate_reference(model, reg, times())
    # True error over ALL compartments: the large error sits in "b". The first version
    # looked at "a" only and was never actually run green (VALIDATION.md N-9).
    true_err = max(
        float(np.max(np.abs(r.amounts[n].magnitude - ref.amounts[n].magnitude))) for n in "ab"
    )
    assert r.numerical_error_estimate is not None
    est = float(r.numerical_error_estimate.magnitude)
    assert true_err > 1e-4
    assert true_err / 2 <= est <= true_err * 2


def test_tight_tolerance_reports_small_error() -> None:
    reg = Regimen(doses=(Bolus(time=q(0, "h"), amount=q(100, "mg"), compartment="central"),))
    r = simulate(one_cpt(10, 1), reg, times(), TIGHT)
    assert r.numerical_error_estimate is not None
    # Below the 1e-6 accuracy the verification tests demand (TIGHT is rtol 1e-8).
    assert r.numerical_error_estimate.magnitude < 1e-6


def test_mass_balance_error_type_exists() -> None:
    assert issubclass(MassBalanceError, ArithmeticError)


def test_solver_failure_raises_never_returns_partial(monkeypatch: pytest.MonkeyPatch) -> None:
    """If the ODE solver reports failure, the engine must raise, never return a partial curve.

    The first version provoked a real failure (BDF at rtol 1e-11). That proved CPU-dependent:
    it failed locally but succeeded on some CI runners (VALIDATION.md N-13), so the failure is
    now forced deterministically.
    """
    real = scipy.integrate.solve_ivp

    def failing(*args: object, **kwargs: object) -> object:
        sol = real(*args, **kwargs)  # type: ignore[arg-type]
        sol.success = False
        sol.message = "forced failure for test"
        return sol

    monkeypatch.setattr(engine, "solve_ivp", failing)
    reg = Regimen(doses=(Bolus(time=q(0, "h"), amount=q(1, "mg"), compartment="central"),))
    with pytest.raises(ArithmeticError, match=r"ODE solver failed.*forced failure"):
        simulate(one_cpt(10, 1), reg, times(24, 25), TIGHT)


def test_error_estimate_tracks_true_error() -> None:
    """The refinement estimate is approximate: it slightly under-reads the true error
    (observed ratio about 0.85). Check it is within a factor of 2 either way."""
    model = LinearPKModel(
        compartments=(
            Compartment(name="a", volume=q(5, "L")),
            Compartment(name="b", volume=q(50, "L")),
        ),
        eliminations=(Elimination(compartment="a", clearance=q(3, "L/h")),),
        exchanges=(Exchange(a="a", b="b", flow=q(10, "L/h")),),
    )
    reg = Regimen(doses=(Bolus(time=q(0, "h"), amount=q(100, "mg"), compartment="a"),))
    s = SolverSettings(method=SolverMethod.BDF, rtol=1e-6, atol=1e-9, solver_units="mg_L_h")
    r = simulate(model, reg, times(), s)
    ref = simulate_reference(model, reg, times())
    true_err = (
        max(float(np.max(np.abs(r.amounts[n].magnitude - ref.amounts[n].magnitude))) for n in "ab")
        / 100
    )
    assert r.numerical_error_estimate is not None
    est = float(r.numerical_error_estimate.magnitude)
    assert true_err / 2 <= est <= true_err * 2


@pytest.mark.parametrize("method", list(SolverMethod))
@pytest.mark.parametrize("t_dose", [5e-324, 1e-310, 1e-200, 1e-15])
def test_sub_resolution_segment_never_hangs_or_nans(method: SolverMethod, t_dose: float) -> None:
    """LSODA looped forever and Radau returned NaN on segments narrower than ~1e-200 h
    (found by the random-model property test; VALIDATION.md N-8)."""
    s = SolverSettings(method=method, rtol=1e-8, atol=1e-10, solver_units="mg_L_h")
    reg = Regimen(doses=(Bolus(time=q(t_dose, "h"), amount=q(1, "mg"), compartment="central"),))
    t = times(24, 25)
    r = simulate(one_cpt(1, 1), reg, t, s)
    ref = simulate_reference(one_cpt(1, 1), reg, t)
    assert r.exact_segments >= 1
    close(r.concentrations["central"], ref.concentrations["central"], 1.0)


def test_error_estimate_not_diluted_by_repeated_dosing() -> None:
    """Found by the numerical campaign (VALIDATION.md N-10): the estimate was divided by the
    cumulative amount dosed (56 x 100 mg), not by the drug actually in the body (~140 mg),
    so a 28-day regimen under-reported its error about 35-fold."""
    model = one_cpt(10, 1)
    reg = Regimen(
        doses=tuple(
            Bolus(time=q(12 * i, "h"), amount=q(100, "mg"), compartment="central")
            for i in range(56)
        )
    )
    t = quantity_array(np.linspace(0, 672, 1345), "h")
    s = SolverSettings(method=SolverMethod.BDF, rtol=1e-6, atol=1e-8, solver_units="mg_L_h")
    r = simulate(model, reg, t, s)
    ref = simulate_reference(model, reg, t)
    a = ref.amounts["central"].magnitude
    true_err = float(np.max(np.abs(r.amounts["central"].magnitude - a))) / float(a.max())
    assert r.numerical_error_estimate is not None
    est = float(r.numerical_error_estimate.magnitude)
    assert true_err / 2 <= est <= true_err * 2
