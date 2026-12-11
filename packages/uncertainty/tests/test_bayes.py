"""Bayesian TDM (MAP) tests against independent calculations. Arbitrary numbers, not clinical.

Model: one-compartment IV bolus, C(t) = (D/V) · exp(-CL·t/V). The independent reference
objective below is written from the module docstring with the closed form, not with the
engine, so an error in either the engine coupling or the optimiser shows up.

Covers: REQ-041, REQ-050, REQ-002
"""

from collections.abc import Mapping

import numpy as np
import pint
import pytest

from vp_audit.sim_snapshot import SolverMethod, SolverSettings
from vp_pk import Bolus, Compartment, Elimination, LinearPKModel, Regimen
from vp_uncertainty import (
    LogNormal,
    Measurements,
    ObservationModel,
    ResidualError,
    TdmProblem,
    map_estimate,
    posterior_samples,
    weighted_residuals,
)
from vp_units import quantity, quantity_array

D = 100.0
CL_MED, CL_CV = 2.0, 0.4
V_MED, V_CV = 20.0, 0.2
W_CL, W_V = np.log1p(CL_CV**2), np.log1p(V_CV**2)
S = SolverSettings(method=SolverMethod.LSODA, rtol=1e-10, atol=1e-12, solver_units="mg_L_h")
PRIORS = {
    "cl": LogNormal(median=quantity(CL_MED, "L/h"), cv=quantity(CL_CV, "dimensionless")),
    "v": LogNormal(median=quantity(V_MED, "L"), cv=quantity(V_CV, "dimensionless")),
}
CL_ONLY = {"cl": PRIORS["cl"]}
OBS = ObservationModel(compartment="central", factor=quantity(1, "dimensionless"))


def build(p: Mapping[str, pint.Quantity]) -> tuple[LinearPKModel, Regimen]:
    v = p.get("v", quantity(V_MED, "L"))
    model = LinearPKModel(
        compartments=(Compartment(name="central", volume=v),),
        eliminations=(Elimination(compartment="central", clearance=p["cl"]),),
    )
    reg = Regimen(
        doses=(Bolus(time=quantity(0, "h"), amount=quantity(D, "mg"), compartment="central"),)
    )
    return model, reg


def conc(cl: "np.ndarray | float", v: "np.ndarray | float", t: "np.ndarray") -> "np.ndarray":
    return np.asarray(D / v * np.exp(-np.multiply.outer(np.asarray(cl / v), t)))


def ref_obj(
    eta_cl: "np.ndarray",
    eta_v: "np.ndarray",
    t: "np.ndarray",
    y: "np.ndarray",
    *,
    a: float,
    b: float,
) -> "np.ndarray":
    cl = CL_MED * np.exp(eta_cl)
    v = V_MED * np.exp(eta_v)
    f = D / v[..., None] * np.exp(-(cl / v)[..., None] * t)
    var = a * a + (b * f) ** 2
    data = np.sum((y - f) ** 2 / var + np.log(var), axis=-1)
    return np.asarray(data + eta_cl**2 / W_CL + eta_v**2 / W_V)


def meas(t: "np.ndarray", y: "np.ndarray") -> Measurements:
    return Measurements(times=quantity_array(t, "h"), values=quantity_array(y, "mg/L"))


def problem(priors: Mapping[str, LogNormal], data: Measurements, res: ResidualError) -> TdmProblem:
    return TdmProblem(build=build, priors=priors, data=data, obs=OBS, residual=res, settings=S)


def err(a: float, b: float) -> ResidualError:
    return ResidualError(additive=quantity(a, "mg/L"), proportional=quantity(b, "dimensionless"))


T3 = np.array([1.0, 6.0, 12.0])
NOISE3 = np.array([1.05, 0.97, 1.02])
Y3 = conc(3.0, V_MED, T3)[()] * NOISE3


def test_no_measurements_returns_the_prior() -> None:
    fit = map_estimate(problem(PRIORS, meas(np.zeros(0), np.zeros(0)), err(0.01, 0.1)))
    assert abs(fit.eta["cl"].magnitude) < 1e-6
    assert abs(fit.eta["v"].magnitude) < 1e-6
    assert fit.estimates["cl"].to("L/h").magnitude == pytest.approx(CL_MED, rel=1e-6)
    assert fit.posterior_sd_log["cl"].magnitude == pytest.approx(np.sqrt(W_CL), rel=1e-4)
    assert fit.posterior_sd_log["v"].magnitude == pytest.approx(np.sqrt(W_V), rel=1e-4)


def test_additive_error_objective_is_the_spec_formula() -> None:
    """SPEC §8.2: sum (y - f)^2 / sigma^2 + eta^T Omega^-1 eta, plus the constant n·ln(a^2)."""
    a = 0.05
    fit = map_estimate(problem(PRIORS, meas(T3, Y3), err(a, 0)))
    cl = fit.estimates["cl"].to("L/h").magnitude
    v = fit.estimates["v"].to("L").magnitude
    f = conc(cl, v, T3)[()]
    ec, ev = np.log(cl / CL_MED), np.log(v / V_MED)
    spec = np.sum((Y3 - f) ** 2) / a**2 + ec**2 / W_CL + ev**2 / W_V
    assert fit.objective.magnitude == pytest.approx(spec + len(T3) * np.log(a * a), rel=1e-9)


def test_map_matches_a_brute_force_grid_in_one_dimension() -> None:
    a, b = 0.01, 0.1
    fit = map_estimate(problem(CL_ONLY, meas(T3, Y3), err(a, b)))
    w = np.sqrt(W_CL)
    grid = np.linspace(-4 * w, 4 * w, 80001)
    vals = ref_obj(grid, np.zeros_like(grid), T3, Y3, a=a, b=b)
    best = grid[int(np.argmin(vals))]
    assert fit.eta["cl"].magnitude == pytest.approx(best, abs=2 * (grid[1] - grid[0]))
    assert fit.objective.magnitude == pytest.approx(float(np.min(vals)), rel=1e-6)


def test_map_matches_a_brute_force_grid_in_two_dimensions() -> None:
    a, b = 0.01, 0.1
    fit = map_estimate(problem(PRIORS, meas(T3, Y3), err(a, b)))
    gc = np.linspace(-1.0, 1.5, 1001)
    gv = np.linspace(-0.8, 0.8, 801)
    ec, ev = np.meshgrid(gc, gv, indexing="ij")
    vals = ref_obj(ec, ev, T3, Y3, a=a, b=b)
    i, j = np.unravel_index(int(np.argmin(vals)), vals.shape)
    assert fit.eta["cl"].magnitude == pytest.approx(gc[i], abs=2 * (gc[1] - gc[0]))
    assert fit.eta["v"].magnitude == pytest.approx(gv[j], abs=2 * (gv[1] - gv[0]))
    assert fit.starts_agree


def test_rich_precise_data_recover_the_true_values() -> None:
    t = np.array([0.5, 1, 2, 4, 6, 8, 12, 16, 20, 24])
    y = conc(4.0, 16.0, t)[()]
    fit = map_estimate(problem(PRIORS, meas(t, y), err(1e-4, 0.01)))
    assert fit.estimates["cl"].to("L/h").magnitude == pytest.approx(4.0, rel=0.01)
    assert fit.estimates["v"].to("L").magnitude == pytest.approx(16.0, rel=0.01)
    assert np.all(np.abs(weighted_residuals(fit, meas(t, y), err(1e-4, 0.01)).magnitude) < 1)


def test_uninformative_data_leave_the_prior_almost_unchanged() -> None:
    fit = map_estimate(problem(PRIORS, meas(T3, Y3), err(1000.0, 0)))
    assert fit.estimates["cl"].to("L/h").magnitude == pytest.approx(CL_MED, rel=1e-3)
    assert fit.estimates["v"].to("L").magnitude == pytest.approx(V_MED, rel=1e-3)


def test_more_measurements_narrow_the_estimate() -> None:
    t8 = np.array([0.5, 1, 2, 4, 6, 8, 12, 24])
    y8 = conc(3.0, V_MED, t8)[()]
    two = map_estimate(problem(CL_ONLY, meas(T3[:2], Y3[:2]), err(0.01, 0.1)))
    eight = map_estimate(problem(CL_ONLY, meas(t8, y8), err(0.01, 0.1)))
    prior = np.sqrt(W_CL)
    assert eight.posterior_sd_log["cl"].magnitude < two.posterior_sd_log["cl"].magnitude < prior
    lo, hi = eight.interval_low["cl"], eight.interval_high["cl"]
    assert lo < eight.estimates["cl"] < hi


def test_observation_factor_with_proportional_error_is_a_pure_rescaling() -> None:
    base = map_estimate(problem(CL_ONLY, meas(T3, Y3), err(0, 0.1)))
    doubled = TdmProblem(
        build=build,
        priors=CL_ONLY,
        data=meas(T3, 2 * Y3),
        obs=ObservationModel(compartment="central", factor=quantity(2, "dimensionless")),
        residual=err(0, 0.1),
        settings=S,
    )
    assert map_estimate(doubled).eta["cl"].magnitude == pytest.approx(
        base.eta["cl"].magnitude, abs=1e-6
    )


def test_posterior_sampling_matches_numerical_integration() -> None:
    a, b = 0.01, 0.1
    p = problem(CL_ONLY, meas(T3, Y3), err(a, b))
    fit = map_estimate(p)
    grid = np.linspace(-3, 3, 60001)
    logp = -0.5 * ref_obj(grid, np.zeros_like(grid), T3, Y3, a=a, b=b)
    w = np.exp(logp - logp.max())
    w /= w.sum()
    mean = float(np.sum(w * grid))
    sd = float(np.sqrt(np.sum(w * (grid - mean) ** 2)))
    post = posterior_samples(p, fit, n=4000, seed=11)
    eta = np.log(post.columns["cl"].to("L/h").magnitude / CL_MED)
    assert post.effective_sample_size > 0.5 * post.n_proposals
    se = sd / np.sqrt(post.effective_sample_size)
    assert abs(float(eta.mean()) - mean) < 4 * se
    assert float(eta.std()) == pytest.approx(sd, rel=0.1)
    # Laplace SD is an approximation of the same posterior SD
    assert fit.posterior_sd_log["cl"].magnitude == pytest.approx(sd, rel=0.15)


def test_posterior_sampling_is_reproducible() -> None:
    p = problem(CL_ONLY, meas(T3, Y3), err(0.01, 0.1))
    fit = map_estimate(p)
    one = posterior_samples(p, fit, n=300, seed=5)
    two = posterior_samples(p, fit, n=300, seed=5)
    assert np.array_equal(one.columns["cl"].magnitude, two.columns["cl"].magnitude)


@pytest.mark.parametrize(
    ("t", "y", "match"),
    [
        (np.array([1.0, 2.0]), np.array([1.0, 0.0]), "above zero"),
        (np.array([1.0, 2.0]), np.array([1.0, -1.0]), "above zero"),
        (np.array([2.0, 1.0]), np.array([1.0, 1.0]), "strictly increasing"),
        (np.array([1.0, 1.0]), np.array([1.0, 1.0]), "strictly increasing"),
        (np.array([1.0, 2.0]), np.array([1.0]), "one time per"),
    ],
)
def test_bad_measurements_are_refused(t: "np.ndarray", y: "np.ndarray", match: str) -> None:
    with pytest.raises(ValueError, match=match):
        meas(t, y)


def test_molar_levels_are_refused_without_a_conversion() -> None:
    with pytest.raises(ValueError, match="MASS_CONCENTRATION"):
        Measurements(times=quantity_array(T3, "h"), values=quantity_array(Y3, "umol/L"))


def test_residual_error_cannot_be_zero() -> None:
    with pytest.raises(ValueError, match="cannot be zero"):
        err(0, 0)


def noisy_build(p: Mapping[str, pint.Quantity]) -> tuple[LinearPKModel, Regimen]:
    """The same model, but the forward solution is only accurate to about 1e-6 relative,
    like a PBPK solve at demo tolerances (measured: OBJ noise about 2e-5, M-21). The
    perturbation is a deterministic function of the parameter, so it behaves like solver
    noise: fixed for a given input, irregular between nearby inputs."""
    cl = p["cl"].to("L/h").magnitude
    wobble = 1e-6 * np.sin(1e7 * cl)
    return build({**p, "cl": quantity(cl * (1 + wobble), "L/h")})


def test_laplace_sd_survives_a_noisy_forward_model() -> None:
    """Regression (M-21): a finite-difference step that is too small divides forward-model
    noise by h², the curvature blows up and the reported interval collapses (live case:
    SD 0.014 against an exact 0.138, ESS 12 of 1000). The Laplace SD must still match the
    exactly integrated posterior SD, and SIR must keep most of its samples."""
    a, b = 0.01, 0.1
    p = TdmProblem(
        build=noisy_build,
        priors=CL_ONLY,
        data=meas(T3, Y3),
        obs=OBS,
        residual=err(a, b),
        settings=S,
    )
    fit = map_estimate(p)
    grid = np.linspace(-3, 3, 60001)
    logp = -0.5 * ref_obj(grid, np.zeros_like(grid), T3, Y3, a=a, b=b)
    w = np.exp(logp - logp.max())
    w /= w.sum()
    mean = float(np.sum(w * grid))
    sd = float(np.sqrt(np.sum(w * (grid - mean) ** 2)))
    assert fit.posterior_sd_log["cl"].magnitude == pytest.approx(sd, rel=0.15)
    post = posterior_samples(p, fit, n=1000, seed=5)
    assert post.effective_sample_size > 0.5 * post.n_proposals


def test_laplace_covariance_survives_a_noisy_forward_model_in_two_dimensions() -> None:
    a, b = 0.01, 0.1
    p = TdmProblem(
        build=noisy_build, priors=PRIORS, data=meas(T3, Y3), obs=OBS, residual=err(a, b), settings=S
    )
    fit = map_estimate(p)
    gc = np.linspace(-2.5, 2.5, 1001)
    gv = np.linspace(-1.2, 1.2, 801)
    ec, ev = np.meshgrid(gc, gv, indexing="ij")
    logp = -0.5 * ref_obj(ec, ev, T3, Y3, a=a, b=b)
    w = np.exp(logp - logp.max())
    w /= w.sum()
    for name, g in (("cl", ec), ("v", ev)):
        m = float(np.sum(w * g))
        sd = float(np.sqrt(np.sum(w * (g - m) ** 2)))
        assert fit.posterior_sd_log[name].magnitude == pytest.approx(sd, rel=0.2), name
