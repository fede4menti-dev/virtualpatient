"""Monte Carlo engine tests against exact results. Arbitrary parameters, not clinical values.

One-compartment IV bolus with log-normal clearance CL:
    C(t) = (D/V) · exp(-CL·t/V)  is decreasing in CL, so the p-th percentile of C(t) equals
    C(t) evaluated at the (100 - p)-th percentile of CL:
    CL_q = CL_median · exp(sigma · Phi^-1(q)),  sigma = sqrt(ln(1 + CV^2)).
    AUC(0..inf) = D/CL, so P(AUC > x) = P(CL < D/x) = Phi((ln(D/x) - ln CL_median) / sigma).

Covers: REQ-050, REQ-032
"""

from collections.abc import Mapping

import numpy as np
import pint
import pytest
from scipy.stats import norm

from vp_audit.sim_snapshot import SolverMethod, SolverSettings
from vp_pk import Bolus, Compartment, Elimination, LinearPKModel, Regimen
from vp_uncertainty import LogNormal, run_monte_carlo, wilson
from vp_units import quantity, quantity_array

D, V, CL_MED, CV = 100.0, 20.0, 2.0, 0.4
SIGMA = float(np.sqrt(np.log(1 + CV**2)))
S = SolverSettings(method=SolverMethod.LSODA, rtol=1e-8, atol=1e-10, solver_units="mg_L_h")
T = quantity_array(np.array([0.0, 2.0, 6.0, 12.0, 24.0]), "h")
DIST = {"cl": LogNormal(median=quantity(CL_MED, "L/h"), cv=quantity(CV, "dimensionless"))}


def build(p: Mapping[str, pint.Quantity]) -> tuple[LinearPKModel, Regimen]:
    model = LinearPKModel(
        compartments=(Compartment(name="central", volume=quantity(V, "L")),),
        eliminations=(Elimination(compartment="central", clearance=p["cl"]),),
    )
    reg = Regimen(
        doses=(Bolus(time=quantity(0, "h"), amount=quantity(D, "mg"), compartment="central"),)
    )
    return model, reg


@pytest.fixture(scope="module")
def mc():  # type: ignore[no-untyped-def]
    return run_monte_carlo(build, DIST, T, S, n=2000, seed=20261210)


def test_same_seed_is_bit_identical(mc) -> None:  # type: ignore[no-untyped-def]
    """Q6: a stored result can be reproduced exactly from its seed."""
    again = run_monte_carlo(build, DIST, T, S, n=2000, seed=20261210)
    assert np.array_equal(
        mc.concentrations["central"].magnitude, again.concentrations["central"].magnitude
    )


def test_different_seed_differs_but_agrees_statistically(mc) -> None:  # type: ignore[no-untyped-def]
    other = run_monte_carlo(build, DIST, T, S, n=2000, seed=7)
    a = mc.percentiles("central", [50])[50].magnitude
    b = other.percentiles("central", [50])[50].magnitude
    assert not np.array_equal(mc.parameters["cl"].magnitude, other.parameters["cl"].magnitude)
    assert np.allclose(a, b, rtol=0.02)


def test_latin_hypercube_stratifies(mc) -> None:  # type: ignore[no-untyped-def]
    """Each of the n equal-probability strata of CL is sampled exactly once."""
    cl = mc.parameters["cl"].to("L/h").magnitude
    u = norm.cdf(np.log(cl / CL_MED) / SIGMA)
    strata = np.floor(u * mc.n).astype(int)
    assert sorted(strata.tolist()) == list(range(mc.n))


@pytest.mark.parametrize("p", [5, 50, 95])
def test_percentile_bands_match_exact(mc, p: int) -> None:  # type: ignore[no-untyped-def]
    t = T.to("h").magnitude
    cl_q = CL_MED * np.exp(SIGMA * norm.ppf(1 - p / 100))
    exact = D / V * np.exp(-cl_q * t / V)
    got = mc.percentiles("central", [p])[p].to("mg/L").magnitude
    assert np.allclose(got, exact, rtol=0.01)


def test_probability_of_target_matches_exact(mc) -> None:  # type: ignore[no-untyped-def]
    x = 60.0  # target: AUC above 60 mg·h/L
    cl = mc.parameters["cl"].to("L/h").magnitude
    prob = mc.probability(D / cl > x, quantity(0.95, "dimensionless"))
    exact = norm.cdf((np.log(D / x) - np.log(CL_MED)) / SIGMA)
    assert prob.lower.magnitude <= exact <= prob.upper.magnitude
    assert "%" in prob.as_percent()


def test_band_precision_shrinks_with_n() -> None:
    small = run_monte_carlo(build, DIST, T, S, n=100, seed=1)
    large = run_monte_carlo(build, DIST, T, S, n=1600, seed=1)
    assert (
        large.band_precision("central", 95).magnitude.max()
        < small.band_precision("central", 95).magnitude.max()
    )


def test_wilson_known_values() -> None:
    # 0 of 10: lower bound 0, upper bound > 0 (never a falsely certain 0%)
    w = wilson(0, 10, quantity(0.95, "dimensionless"))
    assert w.lower.magnitude == 0
    assert 0.2 < w.upper.magnitude < 0.35
    with pytest.raises(ValueError, match="successes"):
        wilson(11, 10, quantity(0.95, "dimensionless"))


def test_no_silent_drops() -> None:
    with pytest.raises(ValueError, match="at least one"):
        run_monte_carlo(build, {}, T, S, n=10, seed=1)
    with pytest.raises(ValueError, match="cv"):
        LogNormal(median=quantity(1, "L/h"), cv=quantity(0, "dimensionless"))


def test_parallel_matches_serial() -> None:
    a = run_monte_carlo(build, DIST, T, S, n=40, seed=3, workers=1)
    b = run_monte_carlo(build, DIST, T, S, n=40, seed=3, workers=2)
    assert np.array_equal(
        a.concentrations["central"].magnitude, b.concentrations["central"].magnitude
    )
