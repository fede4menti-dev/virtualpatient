"""Sobol indices against analytic results. All constants are test values, not clinical data.

Ishigami function (Ishigami & Homma 1990, doi:10.1109/ISUMA.1990.151285), X_i ~ U(-pi, pi):
    Y = sin X1 + a sin^2 X2 + b X3^4 sin X1
    V   = a^2/8 + b pi^4/5 + b^2 pi^8/18 + 1/2
    V1  = (1 + b pi^4/5)^2 / 2,   V2 = a^2/8,   V3 = 0,   V13 = b^2 pi^8 (1/18 - 1/50)
    S_Ti: VT1 = V1 + V13,  VT2 = V2,  VT3 = V13
Additive log-normal model Y = a1 ln X1 + a2 ln X2, ln X_i ~ N(mu_i, sigma_i^2):
    S_i = S_Ti = a_i^2 sigma_i^2 / Σ_k a_k^2 sigma_k^2

Covers: REQ-051
"""

from collections.abc import Mapping

import numpy as np
import pint
import pytest

from vp_audit.sim_snapshot import SolverMethod, SolverSettings
from vp_pk import Bolus, Compartment, Elimination, LinearPKModel, Regimen
from vp_pk.nca import cmax_tmax
from vp_uncertainty import LogNormal
from vp_uncertainty.sobol import PkOutput, SobolDesign, sobol_indices
from vp_units import Dimension, quantity, quantity_array

CONF = quantity(0.95, "dimensionless")


class Uniform:
    def __init__(self, lo: float, hi: float) -> None:
        self.lo, self.hi = lo, hi

    def from_uniform(self, u: np.ndarray) -> pint.Quantity:
        return quantity_array(self.lo + (self.hi - self.lo) * u, "dimensionless")


A_ISH, B_ISH = 7.0, 0.1


def ishigami(p: Mapping[str, pint.Quantity]) -> pint.Quantity:
    x1, x2, x3 = (p[k].magnitude for k in ("x1", "x2", "x3"))
    y = np.sin(x1) + A_ISH * np.sin(x2) ** 2 + B_ISH * x3**4 * np.sin(x1)
    return quantity_array(y, "dimensionless")


def ishigami_exact() -> dict[str, tuple[float, float]]:
    a, b, pi = A_ISH, B_ISH, np.pi
    v = a**2 / 8 + b * pi**4 / 5 + b**2 * pi**8 / 18 + 0.5
    v1 = 0.5 * (1 + b * pi**4 / 5) ** 2
    v2 = a**2 / 8
    v13 = b**2 * pi**8 * (1 / 18 - 1 / 50)
    return {"x1": (v1 / v, (v1 + v13) / v), "x2": (v2 / v, v2 / v), "x3": (0.0, v13 / v)}


ISH = {k: Uniform(-np.pi, np.pi) for k in ("x1", "x2", "x3")}


@pytest.fixture(scope="module")
def ish():  # type: ignore[no-untyped-def]
    return sobol_indices(
        ishigami, ISH, SobolDesign(n=2**14, seed=11, bootstrap=200, confidence=CONF)
    )


def test_ishigami_matches_analytic(ish) -> None:  # type: ignore[no-untyped-def]
    exact = ishigami_exact()
    for s in ish.indices:
        s1, st = exact[s.parameter]
        assert s.first_order.estimate.magnitude == pytest.approx(s1, abs=0.02)
        assert s.total.estimate.magnitude == pytest.approx(st, abs=0.02)


def test_ishigami_intervals_cover_truth(ish) -> None:  # type: ignore[no-untyped-def]
    exact = ishigami_exact()
    covered = 0
    for s in ish.indices:
        s1, st = exact[s.parameter]
        for iv, truth in ((s.first_order, s1), (s.total, st)):
            assert iv.lower.magnitude <= iv.estimate.magnitude <= iv.upper.magnitude
            covered += iv.lower.magnitude <= truth <= iv.upper.magnitude
    assert covered >= 5  # 6 intervals at 95%: allow one miss


def test_ranking_and_cost(ish) -> None:  # type: ignore[no-untyped-def]
    assert [s.parameter for s in ish.ranked()] == ["x1", "x2", "x3"]
    assert ish.evaluations == 2**14 * (3 + 2)


def test_ishigami_variance(ish) -> None:  # type: ignore[no-untyped-def]
    a, b, pi = A_ISH, B_ISH, np.pi
    v = a**2 / 8 + b * pi**4 / 5 + b**2 * pi**8 / 18 + 0.5
    assert ish.output_variance.magnitude == pytest.approx(v, rel=0.03)


SIG = {"x1": 0.3, "x2": 0.6}
COEF = {"x1": 2.0, "x2": 1.0}


def additive(p: Mapping[str, pint.Quantity]) -> pint.Quantity:
    y = sum(COEF[k] * np.log(p[k].to("L/h").magnitude) for k in COEF)
    return quantity_array(np.asarray(y), "dimensionless")


def lognormal_with_sigma(sigma: float) -> LogNormal:
    cv = float(np.sqrt(np.exp(sigma**2) - 1))
    return LogNormal(median=quantity(5.0, "L/h"), cv=quantity(cv, "dimensionless"))


def test_additive_lognormal_model_analytic() -> None:
    dists = {k: lognormal_with_sigma(SIG[k]) for k in SIG}
    r = sobol_indices(additive, dists, SobolDesign(n=2**13, seed=3, bootstrap=100, confidence=CONF))
    denom = sum(COEF[k] ** 2 * SIG[k] ** 2 for k in SIG)
    for s in r.indices:
        exact = COEF[s.parameter] ** 2 * SIG[s.parameter] ** 2 / denom
        assert s.first_order.estimate.magnitude == pytest.approx(exact, abs=0.01)
        assert s.total.estimate.magnitude == pytest.approx(exact, abs=0.01)


def test_unused_parameter_has_total_index_exactly_zero() -> None:
    """Jansen: f(A) - f(A_B^i) is identically 0 when the output ignores X_i."""
    dists = {"x1": Uniform(-np.pi, np.pi), "dummy": Uniform(0, 1)}

    def f(p: Mapping[str, pint.Quantity]) -> pint.Quantity:
        return quantity_array(np.sin(p["x1"].magnitude), "dimensionless")

    r = sobol_indices(f, dists, SobolDesign(n=2**8, seed=1, bootstrap=20, confidence=CONF))
    dummy = next(s for s in r.indices if s.parameter == "dummy")
    assert dummy.total.estimate.magnitude == 0
    assert dummy.first_order.estimate.magnitude == 0


def test_same_seed_identical_different_seed_differs() -> None:
    d = SobolDesign(n=2**8, seed=5, bootstrap=20, confidence=CONF)
    a, b = sobol_indices(ishigami, ISH, d), sobol_indices(ishigami, ISH, d)
    c = sobol_indices(ishigami, ISH, SobolDesign(n=2**8, seed=6, bootstrap=20, confidence=CONF))
    assert a == b
    assert a.indices[0].total.estimate != c.indices[0].total.estimate


@pytest.mark.parametrize("n", [0, 1, 3, 100])
def test_n_must_be_power_of_two(n: int) -> None:
    with pytest.raises(ValueError, match="power of two"):
        sobol_indices(ishigami, ISH, SobolDesign(n=n, seed=1, bootstrap=10, confidence=CONF))


def test_constant_output_refused() -> None:
    def flat(p: Mapping[str, pint.Quantity]) -> pint.Quantity:
        return quantity_array(np.zeros(len(p["x1"].magnitude)), "dimensionless")

    with pytest.raises(ArithmeticError, match="variance is zero"):
        sobol_indices(flat, ISH, SobolDesign(n=2**4, seed=1, bootstrap=10, confidence=CONF))


def test_wrong_output_length_refused() -> None:
    def short(p: Mapping[str, pint.Quantity]) -> pint.Quantity:
        return quantity_array(np.ones(3), "dimensionless")

    with pytest.raises(ValueError, match="outputs"):
        sobol_indices(short, ISH, SobolDesign(n=2**4, seed=1, bootstrap=10, confidence=CONF))


# ---- through the PK engine ---------------------------------------------------------------

S = SolverSettings(method=SolverMethod.LSODA, rtol=1e-8, atol=1e-10, solver_units="mg_L_h")
T = quantity_array(np.array([0.0, 1.0, 4.0, 12.0]), "h", Dimension.TIME)


def build(p: Mapping[str, pint.Quantity]) -> tuple[LinearPKModel, Regimen]:
    model = LinearPKModel(
        compartments=(Compartment(name="central", volume=p["v"]),),
        eliminations=(Elimination(compartment="central", clearance=p["cl"]),),
    )
    reg = Regimen(
        doses=(Bolus(time=quantity(0, "h"), amount=quantity(100, "mg"), compartment="central"),)
    )
    return model, reg


def cmax(t: pint.Quantity, c: pint.Quantity) -> pint.Quantity:
    return cmax_tmax(t, c)[0]


def test_engine_bolus_cmax_depends_only_on_volume() -> None:
    """IV bolus: Cmax = C(0) = Dose / V exactly, whatever the clearance."""
    dists = {
        "cl": LogNormal(median=quantity(2, "L/h"), cv=quantity(0.4, "dimensionless")),
        "v": LogNormal(median=quantity(20, "L"), cv=quantity(0.3, "dimensionless")),
    }
    out = PkOutput(build=build, times=T, settings=S, compartment="central", metric=cmax)
    r = sobol_indices(out, dists, SobolDesign(n=2**6, seed=2, bootstrap=50, confidence=CONF))
    by = {s.parameter: s for s in r.indices}
    assert by["cl"].total.estimate.magnitude == pytest.approx(0, abs=1e-9)
    assert by["v"].total.estimate.magnitude == pytest.approx(1, abs=0.15)
    assert r.output_variance.check("[mass]**2/[length]**6")


def test_indices_do_not_depend_on_an_added_constant() -> None:
    """Variance decomposition is shift-invariant, so the estimates must be too (A-0013).

    Without centring, adding 1e4 to Ishigami makes the first-order intervals ~100x wider.
    """
    d = SobolDesign(n=2**10, seed=4, bootstrap=100, confidence=CONF)

    def shifted(p: Mapping[str, pint.Quantity]) -> pint.Quantity:
        return quantity_array(ishigami(p).magnitude + 1e4, "dimensionless")

    a, b = sobol_indices(ishigami, ISH, d), sobol_indices(shifted, ISH, d)
    for x, y in zip(a.indices, b.indices, strict=True):
        assert y.first_order.estimate.magnitude == pytest.approx(
            x.first_order.estimate.magnitude, abs=1e-6
        )
        width_a = x.first_order.upper.magnitude - x.first_order.lower.magnitude
        width_b = y.first_order.upper.magnitude - y.first_order.lower.magnitude
        assert width_b == pytest.approx(width_a, rel=1e-3)
