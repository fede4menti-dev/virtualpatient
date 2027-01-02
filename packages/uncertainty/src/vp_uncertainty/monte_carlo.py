"""Monte Carlo over parameter uncertainty (SPEC §9; product-owner direction on Q6, 2026-12-10).

One "result" is many simulations: the uncertain parameters are sampled (Latin hypercube),
the engine is run once per sample, every sample is stored, and the output is summarised as
percentile bands and probabilities with their own Monte Carlo confidence intervals.

Reproducibility: the engine is deterministic, and samples come from a recorded seed, so the
same seed gives bit-identical results on the same image and CPU (Q6).

Equations:
    Log-normal from median m and coefficient of variation CV:
        sigma = sqrt(ln(1 + CV^2)),   X = m · exp(sigma · Phi^-1(u)),   u ~ U(0, 1)
    (standard identity for a log-normal variable; e.g. Limpert, Stahel & Abbt 2001,
    BioScience 51:341, Table 1 - citation to confirm, MODEL_ASSUMPTIONS A-0009).
    Wilson score interval for a probability p_hat from n samples at confidence 1 - alpha:
        centre = (p_hat + z^2/2n) / (1 + z^2/n)
        half   = z · sqrt(p_hat(1 - p_hat)/n + z^2/4n^2) / (1 + z^2/n),  z = Phi^-1(1 - alpha/2)
    (Wilson 1927, JASA 22:209).
"""

from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial

import numpy as np
import pint
from pydantic import BaseModel, ConfigDict, field_validator
from scipy.stats import norm, qmc

from vp_audit.sim_snapshot import SolverSettings
from vp_pk import ClearanceModulation, LinearPKModel, Regimen, simulate
from vp_units import Dimension, quantity, quantity_array
from vp_units.registry import check_quantity

ModelBuilder = Callable[
    [Mapping[str, pint.Quantity]],
    tuple[LinearPKModel, Regimen] | tuple[LinearPKModel, Regimen, ClearanceModulation],
]
"""Turns one set of sampled parameter values into a model and regimen, and optionally a
time-varying clearance modulation (vp_pk.modulation, e.g. a drug interaction). Must be a
top-level function (picklable) when workers > 1."""


class LogNormal(BaseModel):
    """Log-normal parameter distribution. Median and CV come from the evidence base."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    median: pint.Quantity
    cv: pint.Quantity

    @field_validator("median")
    @classmethod
    def _positive(cls, v: pint.Quantity) -> pint.Quantity:
        if not isinstance(v, pint.Quantity) or not v.magnitude > 0:
            raise ValueError("must be a value above zero")
        return v

    @field_validator("cv")
    @classmethod
    def _cv(cls, v: pint.Quantity) -> pint.Quantity:
        q = check_quantity(v, Dimension.DIMENSIONLESS)
        if not q.magnitude > 0:
            raise ValueError(
                "must be above zero; for no spread at all, give a fixed value rather than a "
                "distribution"
            )
        return q

    def from_uniform(self, u: "np.ndarray") -> pint.Quantity:  # units-ok: unit-free u in (0,1)
        one = 1  # literal-ok: identity sigma^2 = ln(1 + CV^2)
        cv = float(self.cv.to("dimensionless").magnitude)
        sigma = np.sqrt(np.log(one + cv * cv))
        factors = np.exp(sigma * norm.ppf(np.asarray(u, dtype=np.float64)))
        unit = f"{self.median.units}"
        return quantity_array(float(self.median.magnitude) * factors, unit)


class Probability(BaseModel):
    """A probability from Monte Carlo, with its Wilson confidence interval."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    estimate: pint.Quantity
    lower: pint.Quantity
    upper: pint.Quantity
    confidence: pint.Quantity
    n: int

    def as_percent(self) -> str:
        e, lo, hi = (x.to("percent").magnitude for x in (self.estimate, self.lower, self.upper))
        c = self.confidence.to("percent").magnitude
        return f"{e:.1f}% ({c:.0f}% CI {lo:.1f} to {hi:.1f}%, n={self.n})"


def wilson(successes: int, n: int, confidence: pint.Quantity) -> Probability:
    if n <= 0 or not 0 <= successes <= n:
        raise ValueError("need 0 <= successes <= n and n > 0")
    level = float(check_quantity(confidence, Dimension.DIMENSIONLESS).to("dimensionless").magnitude)
    if not 0 < level < 1:
        raise ValueError("confidence must be strictly between 0 and 1")
    two, four, one = 2, 4, 1  # literal-ok: Wilson (1927) formula constants
    z = float(norm.ppf(one - (one - level) / two))
    p = successes / n
    denom = one + z * z / n
    centre = (p + z * z / (two * n)) / denom
    half = z * np.sqrt(p * (one - p) / n + z * z / (four * n * n)) / denom
    d = "dimensionless"
    return Probability(
        estimate=quantity(p, d, Dimension.DIMENSIONLESS),
        lower=quantity(max(0.0, centre - half), d, Dimension.DIMENSIONLESS),
        upper=quantity(min(1.0, centre + half), d, Dimension.DIMENSIONLESS),
        confidence=quantity(level, d, Dimension.DIMENSIONLESS),
        n=n,
    )


@dataclass(frozen=True)
class MonteCarloResult:
    """Every sample is kept. Concentrations are (n_samples, n_times) per compartment, mg/L."""

    seed: int
    n: int
    times: pint.Quantity
    parameters: dict[str, pint.Quantity]
    concentrations: dict[str, pint.Quantity]
    worst_numerical_error: pint.Quantity

    def percentiles(self, compartment: str, levels: Sequence[int]) -> dict[int, pint.Quantity]:
        c = self.concentrations[compartment]
        mags = c.to("mg/L").magnitude
        return {p: _mg_per_l(np.percentile(mags, p, axis=0), 1) for p in levels}

    def band_precision(self, compartment: str, level: int) -> pint.Quantity:
        """Monte Carlo precision of a percentile band: |band from first half - band from
        second half| at each time. Shrinks as n grows; large values mean run more samples."""
        mags = self.concentrations[compartment].to("mg/L").magnitude
        half = self.n // 2  # literal-ok: split into two halves
        a = np.percentile(mags[:half], level, axis=0)
        b = np.percentile(mags[half:], level, axis=0)
        return _mg_per_l(np.abs(a - b), 1)

    def probability(self, passed: Sequence[bool], confidence: pint.Quantity) -> Probability:
        """Probability that a sample meets a condition (e.g. AUC inside the target window)."""
        mask = np.asarray(passed, dtype=bool)
        if mask.shape != (self.n,):
            raise ValueError(f"need one boolean per sample ({self.n}), got shape {mask.shape}")
        return wilson(int(mask.sum()), self.n, confidence)


def _mg_per_l(values: "np.ndarray", ndim: int) -> pint.Quantity:  # units-ok: wraps into mg/L
    return quantity_array(values, "mg/L", Dimension.MASS_CONCENTRATION, ndim=ndim)


def _one(
    build: ModelBuilder,
    times: tuple["np.ndarray", str],  # units-ok: (magnitudes, unit) across processes
    settings: SolverSettings,
    values: Mapping[str, tuple[float, str]],  # units-ok: (magnitude, unit) across processes
) -> tuple[dict[str, "np.ndarray"], float]:
    # Quantities are rebuilt here: pickled pint objects land in a foreign unit registry in a
    # worker process, which vp_units rightly rejects.
    built = build({k: quantity(m, u) for k, (m, u) in values.items()})
    mod = built[2] if len(built) == 3 else None  # noqa: PLR2004  # literal-ok: optional third item
    r = simulate(
        built[0],
        built[1],
        quantity_array(times[0], times[1], Dimension.TIME),
        settings,
        modulation=mod,
    )
    est = r.numerical_error_estimate
    return (
        {k: v.to("mg/L").magnitude for k, v in r.concentrations.items()},
        float(est.magnitude) if est is not None else 0.0,
    )


def run_monte_carlo(  # noqa: PLR0913
    build: ModelBuilder,
    distributions: Mapping[str, LogNormal],
    times: pint.Quantity,
    settings: SolverSettings,
    *,
    n: int,
    seed: int,
    workers: int = 1,
) -> MonteCarloResult:
    """Sample with a Latin hypercube, simulate every sample, keep all of them.

    No sample is dropped: if any simulation fails, the whole run raises with the sample index.
    """
    min_n = 2  # literal-ok: need two halves for the precision check
    if n < min_n:
        raise ValueError("n must be at least 2")
    if not distributions:
        raise ValueError("Monte Carlo needs at least one uncertain parameter")
    names = sorted(distributions)
    sampler = qmc.LatinHypercube(d=len(names), rng=np.random.default_rng(seed))
    u = sampler.random(n)
    columns = {nm: distributions[nm].from_uniform(u[:, j]) for j, nm in enumerate(names)}
    return simulate_samples(build, columns, times, settings, seed=seed, workers=workers)


def simulate_samples(  # noqa: PLR0913
    build: ModelBuilder,
    columns: Mapping[str, pint.Quantity],
    times: pint.Quantity,
    settings: SolverSettings,
    *,
    seed: int,
    workers: int = 1,
) -> MonteCarloResult:
    """Simulate given parameter samples (one 1-D quantity array per parameter, equal length).

    Used by run_monte_carlo (prior samples) and by Bayesian TDM (posterior samples).
    """
    names = sorted(columns)
    if not names:
        raise ValueError("need at least one parameter column")
    n = len(columns[names[0]].magnitude)
    if any(len(columns[nm].magnitude) != n for nm in names):
        raise ValueError("every parameter column must have the same number of samples")
    rows = [
        {nm: (float(columns[nm][i].magnitude), f"{columns[nm].units}") for nm in names}
        for i in range(n)
    ]
    t_plain = (np.asarray(times.magnitude), f"{times.units}")
    task = partial(_one, build, t_plain, settings)
    if workers > 1:
        with ProcessPoolExecutor(max_workers=workers) as pool:
            out = list(pool.map(task, rows))
    else:
        out = [task(r) for r in rows]
    comps = out[0][0].keys()
    two_d = 2  # literal-ok: samples x times
    conc = {c: _mg_per_l(np.vstack([o[0][c] for o in out]), two_d) for c in comps}
    return MonteCarloResult(
        seed=seed,
        n=n,
        times=times,
        parameters=dict(columns),
        concentrations=conc,
        worst_numerical_error=quantity(
            max(o[1] for o in out), "dimensionless", Dimension.DIMENSIONLESS
        ),
    )
