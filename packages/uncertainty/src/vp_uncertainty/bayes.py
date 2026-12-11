"""Bayesian individualisation from measured drug levels (SPEC §8.2; Phase 7 core feature).

Method reference: Sheiner & Beal 1982, J Pharm Sci 71:1344-8, doi:10.1002/jps.2600711209
(Bayesian individualisation using population priors and the patient's measured levels).
The objective below is the standard MAP objective with a prediction-dependent residual
variance (MODEL_ASSUMPTIONS A-0029, expert review):

    theta_k = m_k · exp(eta_k),   omega_k^2 = ln(1 + CV_k^2)      log-normal prior (A-0009)
    sigma_i^2 = a^2 + (b · f_i(theta))^2                           combined residual error
    OBJ(eta) = sum_i [ (y_i - f_i(theta))^2 / sigma_i^2 + ln sigma_i^2 ] + sum_k eta_k^2 / omega_k^2
    eta_hat  = argmin OBJ                                          (MAP estimate)

With a purely additive error (b = 0) the ln sigma_i^2 term is constant, and OBJ is exactly
the SPEC §8.2 objective  sum (y_i - f(t_i, theta))^2 / sigma_i^2 + (theta - theta_pop)^T
Omega^-1 (theta - theta_pop)  with theta on the log scale (tested).

Uncertainty of the estimate:
    Laplace:  eta | y ~ N(eta_hat, H^-1),  H = 1/2 · Hessian of OBJ at eta_hat
    Full posterior (option): sampling importance resampling, proposal = the Laplace normal
    with its covariance inflated; weights w_j = exp(-OBJ_j / 2) / q(eta_j), effective
    sample size ESS = (sum w)^2 / sum w^2. A low ESS is reported, never hidden.

a (additive SD) and b (proportional CV) describe the assay and model misfit. They are an
input, never a default: the laboratory knows its assay error.
Validity: unimodal posteriors. Several optimiser starts are run and disagreement is
reported (``starts_agree``); a non-positive curvature (unidentifiable parameter) raises.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Self

import numpy as np
import pint
from pydantic import BaseModel, ConfigDict, field_validator, model_validator
from scipy.optimize import minimize
from scipy.stats import multivariate_normal, norm

from vp_audit.sim_snapshot import SolverSettings
from vp_pk import simulate
from vp_uncertainty.monte_carlo import LogNormal, ModelBuilder, simulate_samples
from vp_units import Dimension, check_quantity, quantity, quantity_array
from vp_units.arrays import check_quantity_array

CONC = "mg/L"
START_OFFSET = (
    1.5  # literal-ok: extra optimiser starts at +/- 1.5 prior SD (numerical, not clinical)
)
# Finite-difference step for the curvature, as a share of each parameter's prior SD (log
# scale). Large enough that ODE-solver noise in OBJ (about 1e-5 at rtol 1e-6) does not swamp
# the second difference, small enough that the quartic term is negligible (M-21).
HESSIAN_STEP_SHARE = 0.05  # literal-ok: numerical step choice, see comment above
AGREE_TOL = 1e-3  # literal-ok: starts agree if eta differs by less than this (log scale)
XATOL = 1e-8  # literal-ok: optimiser tolerance on eta (numerical)
FATOL = 1e-10  # literal-ok: optimiser tolerance on OBJ (numerical)
MAX_ITER = 4000  # literal-ok: optimiser iteration cap (numerical)
PROPOSAL_INFLATION = 1.5  # literal-ok: SIR proposal SD = 1.5 x Laplace SD (numerical)
P_HIGH = quantity(95, "percent")  # literal-ok: upper end of the app's 5th-95th percentile interval
LOG_DENSITY = -0.5  # literal-ok: log posterior = -OBJ / 2 (OBJ is -2 log posterior)


class BayesError(ValueError):
    """The estimate cannot be made or trusted (bad data, unidentifiable parameter)."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)


class ResidualError(_Frozen):
    """sigma^2 = additive^2 + (proportional · prediction)^2. At least one must be > 0."""

    additive: pint.Quantity
    proportional: pint.Quantity

    @model_validator(mode="after")
    def _check(self) -> Self:
        a = check_quantity(self.additive, Dimension.MASS_CONCENTRATION)
        b = check_quantity(self.proportional, Dimension.DIMENSIONLESS)
        if a.magnitude < 0 or b.magnitude < 0:
            raise ValueError("residual error terms cannot be negative")
        if a.magnitude == 0 and b.magnitude == 0:
            raise ValueError("residual error cannot be zero: give the assay's additive SD or CV")
        return self

    def variance(self, f_mg_l: "np.ndarray") -> "np.ndarray":  # units-ok: (mg/L)^2 internal
        a = float(self.additive.to(CONC).magnitude)
        b = float(self.proportional.to("dimensionless").magnitude)
        bf = b * f_mg_l
        return np.asarray(a * a + bf * bf, dtype=np.float64)


class Measurements(_Frozen):
    """Measured concentrations at distinct, increasing times after the first dose."""

    times: pint.Quantity
    values: pint.Quantity

    @field_validator("times")
    @classmethod
    def _times(cls, v: pint.Quantity) -> pint.Quantity:
        q = check_quantity_array(v, Dimension.TIME)
        t = q.to("h").magnitude
        if np.any(t < 0) or np.any(np.diff(t) <= 0):
            raise ValueError("measurement times must be at or after time 0 and strictly increasing")
        return q

    @field_validator("values")
    @classmethod
    def _values(cls, v: pint.Quantity) -> pint.Quantity:
        q = check_quantity_array(v, Dimension.MASS_CONCENTRATION)
        if np.any(q.magnitude <= 0):
            raise ValueError(
                "measured levels must be above zero; results below the assay limit are not "
                "supported yet and must not be entered as zero"
            )
        return q

    @model_validator(mode="after")
    def _same_length(self) -> Self:
        if len(self.times.magnitude) != len(self.values.magnitude):
            raise ValueError("need one time per measured value")
        return self

    @property
    def n(self) -> int:
        return len(self.times.magnitude)


class ObservationModel(_Frozen):
    """What the assay measures: ``factor`` x the concentration in ``compartment``.

    For a PBPK model, plasma = venous blood / (B:P), so factor = 1 / (B:P).
    """

    compartment: str
    factor: pint.Quantity

    @field_validator("factor")
    @classmethod
    def _factor(cls, v: pint.Quantity) -> pint.Quantity:
        q = check_quantity(v, Dimension.DIMENSIONLESS)
        if not q.magnitude > 0:
            raise ValueError("observation factor must be greater than zero")
        return q


@dataclass(frozen=True)
class MapResult:
    """MAP estimate with its Laplace uncertainty. Log-scale quantities are dimensionless."""

    names: tuple[str, ...]
    estimates: dict[str, pint.Quantity]
    prior_medians: dict[str, pint.Quantity]
    eta: dict[str, pint.Quantity]
    posterior_sd_log: dict[str, pint.Quantity]
    prior_sd_log: dict[str, pint.Quantity]
    interval_low: dict[str, pint.Quantity]
    interval_high: dict[str, pint.Quantity]
    # units-ok: covariance of log-scale (dimensionless) parameters
    covariance_log: "np.ndarray"
    predicted: pint.Quantity
    objective: pint.Quantity
    objective_at_prior: pint.Quantity
    starts_agree: bool
    n_measurements: int


@dataclass(frozen=True)
class TdmProblem:
    """Everything a Bayesian update needs: model, priors, data and the error model."""

    build: ModelBuilder
    priors: Mapping[str, LogNormal]
    data: Measurements
    obs: ObservationModel
    residual: ResidualError
    settings: SolverSettings


class _Objective:
    """OBJ(eta) for fixed data, priors and residual error."""

    def __init__(self, problem: TdmProblem) -> None:
        priors = problem.priors
        self.build = problem.build
        self.names = tuple(sorted(priors))
        self.medians = {k: priors[k].median for k in self.names}
        cv = np.array([float(priors[k].cv.to("dimensionless").magnitude) for k in self.names])
        self.omega2 = np.log1p(cv * cv)
        self.data = problem.data
        self.obs = problem.obs
        self.residual = problem.residual
        self.settings = problem.settings
        self.y = problem.data.values.to(CONC).magnitude

    def theta(self, eta: "np.ndarray") -> dict[str, pint.Quantity]:  # units-ok: eta is log-scale
        return {k: self.medians[k] * float(np.exp(e)) for k, e in zip(self.names, eta, strict=True)}

    def predict(self, eta: "np.ndarray") -> "np.ndarray":  # units-ok: mg/L internal
        if self.data.n == 0:
            return np.zeros(0)
        built = self.build(self.theta(eta))
        mod = built[2] if len(built) == 3 else None  # noqa: PLR2004  # literal-ok: optional item
        r = simulate(built[0], built[1], self.data.times, self.settings, modulation=mod)
        f = r.concentrations[self.obs.compartment] * self.obs.factor
        return np.asarray(f.to(CONC).magnitude, dtype=np.float64)

    def from_prediction(self, f: "np.ndarray", eta: "np.ndarray") -> float:  # units-ok: OBJ
        prior = float(np.sum(eta * eta / self.omega2))
        if self.data.n == 0:
            return prior
        var = self.residual.variance(f)
        if np.any(var <= 0) or not np.all(np.isfinite(f)):
            return float("inf")
        r = self.y - f
        return float(np.sum(r * r / var + np.log(var))) + prior

    def __call__(self, eta: "np.ndarray") -> float:  # units-ok: OBJ is a pure number
        return self.from_prediction(self.predict(eta), np.asarray(eta, dtype=np.float64))


def _hessian(  # units-ok: log scale
    obj: _Objective, x: "np.ndarray", steps: "np.ndarray"
) -> "np.ndarray":
    """Central-difference Hessian of OBJ with a per-parameter step."""
    d = len(x)
    four = 4  # literal-ok: central-difference stencil constant
    f0 = obj(x)
    out = np.zeros((d, d))
    for i in range(d):
        ei = np.zeros(d)
        ei[i] = steps[i]
        out[i, i] = (obj(x + ei) - f0 - f0 + obj(x - ei)) / (steps[i] * steps[i])
        for j in range(i + 1, d):
            ej = np.zeros(d)
            ej[j] = steps[j]
            v = (obj(x + ei + ej) - obj(x + ei - ej) - obj(x - ei + ej) + obj(x - ei - ej)) / (
                four * steps[i] * steps[j]
            )
            out[i, j] = out[j, i] = v
    return out


def map_estimate(problem: TdmProblem) -> MapResult:
    """MAP estimate of the parameters in ``problem.priors`` given the measured levels."""
    if not problem.priors:
        raise BayesError("need at least one parameter to estimate")
    obj = _Objective(problem)
    data = problem.data
    d = len(obj.names)
    omega = np.sqrt(obj.omega2)
    starts = [np.zeros(d), START_OFFSET * omega, -START_OFFSET * omega]
    runs = [
        minimize(
            obj,
            s,
            method="Nelder-Mead",
            options={"xatol": XATOL, "fatol": FATOL, "maxiter": MAX_ITER * d},
        )
        for s in starts
    ]
    ok = [r for r in runs if r.success and np.isfinite(r.fun)]
    if not ok:
        raise BayesError("the optimiser did not converge from any start")
    best = min(ok, key=lambda r: float(r.fun))
    agree = len(ok) == len(runs) and all(
        float(np.max(np.abs(r.x - best.x))) < AGREE_TOL for r in ok
    )
    eta = np.asarray(best.x, dtype=np.float64)
    half = 2  # literal-ok: H = 1/2 Hessian of OBJ (OBJ is -2 log posterior)
    hess = _hessian(obj, eta, HESSIAN_STEP_SHARE * omega) / half
    try:
        np.linalg.cholesky(hess)
    except np.linalg.LinAlgError as e:
        raise BayesError(
            "the data do not pin down every parameter (posterior curvature not positive)"
        ) from e
    cov = np.linalg.inv(hess)
    sd = np.sqrt(np.diag(cov))
    z = float(norm.ppf(float(P_HIGH.to("dimensionless").magnitude)))
    dl = "dimensionless"
    theta = obj.theta(eta)
    return MapResult(
        names=obj.names,
        estimates=theta,
        prior_medians=dict(obj.medians),
        eta={k: quantity(float(e), dl) for k, e in zip(obj.names, eta, strict=True)},
        posterior_sd_log={k: quantity(float(s), dl) for k, s in zip(obj.names, sd, strict=True)},
        prior_sd_log={k: quantity(float(w), dl) for k, w in zip(obj.names, omega, strict=True)},
        interval_low={
            k: obj.medians[k] * float(np.exp(e - z * s))
            for k, e, s in zip(obj.names, eta, sd, strict=True)
        },
        interval_high={
            k: obj.medians[k] * float(np.exp(e + z * s))
            for k, e, s in zip(obj.names, eta, sd, strict=True)
        },
        covariance_log=cov,
        predicted=quantity_array(obj.predict(eta), CONC, Dimension.MASS_CONCENTRATION),
        objective=quantity(float(best.fun), dl),
        objective_at_prior=quantity(obj(np.zeros(d)), dl),
        starts_agree=agree,
        n_measurements=data.n,
    )


@dataclass(frozen=True)
class PosteriorSamples:
    """Equal-weight posterior samples (after resampling) and the importance-sampling ESS."""

    columns: dict[str, pint.Quantity]
    # units-ok: a count (importance-sampling effective sample size), no unit
    effective_sample_size: float
    n_proposals: int


def posterior_samples(
    problem: TdmProblem,
    fit: MapResult,
    *,
    n: int,
    seed: int,
    workers: int = 1,
) -> PosteriorSamples:
    """Sampling importance resampling around the MAP estimate (full-posterior option)."""
    obj = _Objective(problem)
    if obj.names != fit.names:
        raise BayesError("the fit was made with different parameters")
    data, obs = problem.data, problem.obs
    rng = np.random.default_rng(seed)
    mean = np.array([float(fit.eta[k].magnitude) for k in fit.names])
    cov = fit.covariance_log * PROPOSAL_INFLATION * PROPOSAL_INFLATION
    proposal = multivariate_normal(mean=mean, cov=cov)
    draws = np.atleast_2d(proposal.rvs(size=n, random_state=rng))
    if draws.shape != (n, len(fit.names)):
        draws = draws.reshape(n, len(fit.names))
    if data.n == 0:
        logw = LOG_DENSITY * np.array([obj.from_prediction(np.zeros(0), e) for e in draws])
    else:
        cols = {
            k: quantity_array(
                float(fit.prior_medians[k].magnitude) * np.exp(draws[:, j]),
                f"{fit.prior_medians[k].units}",
            )
            for j, k in enumerate(fit.names)
        }
        mc = simulate_samples(
            problem.build, cols, data.times, problem.settings, seed=seed, workers=workers
        )
        f = mc.concentrations[obs.compartment].to(CONC).magnitude * float(
            obs.factor.to("dimensionless").magnitude
        )
        logw = LOG_DENSITY * np.array([obj.from_prediction(f[i], draws[i]) for i in range(n)])
    logw = logw - proposal.logpdf(draws)
    logw = logw - np.max(logw)
    w = np.exp(logw)
    w = w / w.sum()
    ess = float(1.0 / np.sum(w * w))
    pick = rng.choice(n, size=n, replace=True, p=w)
    chosen = draws[pick]
    columns = {
        k: quantity_array(
            float(fit.prior_medians[k].magnitude) * np.exp(chosen[:, j]),
            f"{fit.prior_medians[k].units}",
        )
        for j, k in enumerate(fit.names)
    }
    return PosteriorSamples(columns=columns, effective_sample_size=ess, n_proposals=n)


def weighted_residuals(
    fit: MapResult, data: Measurements, residual: ResidualError
) -> pint.Quantity:
    """(y_i - f_i) / sigma_i at the MAP estimate (dimensionless, one per measurement)."""
    f = fit.predicted.to(CONC).magnitude
    y = data.values.to(CONC).magnitude
    return quantity_array((y - f) / np.sqrt(residual.variance(f)), "dimensionless")
