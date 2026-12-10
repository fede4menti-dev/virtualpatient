"""Variance-based global sensitivity analysis: Sobol first-order and total indices (SPEC §9).

Answers "which uncertain parameter drives the spread of this output?" so the UI can say, for
example, that a prediction is uncertain mainly because CYP2D6 status is unknown.

Design and estimators (Saltelli et al. 2010, Comput Phys Commun 181:259-270,
doi:10.1016/j.cpc.2009.09.018, Table 2; total index estimator from Jansen 1999, Comput Phys
Commun 117:35-43, doi:10.1016/S0010-4655(98)00154-4):

    A, B         two independent N x d sample matrices (one quasi-random 2d-dim sequence)
    A_B^(i)      A with column i taken from B
    Var(Y)     ~ sample variance of [f(A), f(B)]
    V_i        ~ (1/N)  · Σ_j f(B)_j · ( f(A_B^(i))_j - f(A)_j )         first order
    V_Ti       ~ (1/2N) · Σ_j ( f(A)_j - f(A_B^(i))_j )^2                 total
    S_i = V_i / Var(Y),   S_Ti = V_Ti / Var(Y)

Centring: outputs are shifted by f0 = mean of [f(A), f(B)] before the first-order estimator.
This leaves its expectation unchanged, because A_B^(i) and A have the same distribution:
    E[ (f(B) - c) · (f(A_B^(i)) - f(A)) ] = V_i - c · E[ f(A_B^(i)) - f(A) ] = V_i
but removes the variance term proportional to f0^2, which otherwise dominates when the mean
output is large relative to its spread (seen in the demo: S_1 interval -0.07 to 1.96 at
N = 128 without centring). Subtracting c ~ f0 is the device discussed by Sobol' 2001, Math
Comput Simul 55:271-280, doi:10.1016/S0378-4754(00)00270-6 (page to confirm, A-0013).
The Jansen total estimator is shift-invariant already.

Cost: N · (d + 2) model evaluations. Confidence intervals come from a bootstrap over the N
rows (percentile method). Estimates are reported as computed: a small negative S_i is
sampling noise and is shown with its interval, never clamped to zero (SPEC §14).

Validity: the indices assume independent inputs and a finite output variance. They describe
the spread caused by the stated input distributions, nothing more.
"""

from collections.abc import Callable, Mapping
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from functools import partial
from typing import Protocol

import numpy as np
import pint
from scipy.stats import qmc

from vp_audit.sim_snapshot import SolverSettings
from vp_uncertainty.monte_carlo import ModelBuilder, _one
from vp_units import Dimension, check_quantity_array, quantity, quantity_array
from vp_units.registry import check_quantity


class FromUniform(Protocol):
    """A parameter distribution given by its inverse CDF (LogNormal satisfies this)."""

    def from_uniform(self, u: "np.ndarray") -> pint.Quantity: ...  # units-ok: u in (0, 1)


VectorModel = Callable[[Mapping[str, pint.Quantity]], pint.Quantity]
"""Takes one 1-D Quantity array per parameter (same length M) and returns M outputs."""


@dataclass(frozen=True)
class SobolDesign:
    """Sample size and bootstrap settings. ``n`` rows per matrix must be a power of two
    (the quasi-random Sobol sequence is only balanced at powers of two)."""

    n: int
    seed: int
    bootstrap: int
    confidence: pint.Quantity


@dataclass(frozen=True)
class Interval:
    estimate: pint.Quantity
    lower: pint.Quantity
    upper: pint.Quantity


@dataclass(frozen=True)
class SobolIndex:
    parameter: str
    first_order: Interval
    total: Interval


@dataclass(frozen=True)
class SobolResult:
    indices: tuple[SobolIndex, ...]
    output_variance: pint.Quantity
    evaluations: int
    design: SobolDesign

    def ranked(self) -> tuple[SobolIndex, ...]:
        """Parameters ordered by total index, largest first (the UI's 'top drivers')."""
        return tuple(sorted(self.indices, key=lambda s: -float(s.total.estimate.to("").magnitude)))


def _dimless(x: float) -> pint.Quantity:  # units-ok: wraps an index into a quantity
    return quantity(x, "dimensionless", Dimension.DIMENSIONLESS)


def _estimates(
    fa: "np.ndarray", fb: "np.ndarray", fab: "np.ndarray"
) -> tuple["np.ndarray", "np.ndarray", float]:  # units-ok: unit-free model outputs
    """S_i, S_Ti for every column of fab (shape N x d) and Var(Y)."""
    two = 2  # literal-ok: Jansen (1999) estimator, 1/(2N)
    both = np.concatenate([fa, fb])
    var = float(np.var(both, ddof=1))
    f0 = float(np.mean(both))
    first = np.mean((fb - f0)[:, None] * (fab - fa[:, None]), axis=0) / var
    total = np.mean((fa[:, None] - fab) ** two, axis=0) / two / var
    return first, total, var


def _check_design(design: SobolDesign, d: int) -> float:
    if d < 1:
        raise ValueError("sensitivity analysis needs at least one uncertain parameter")
    two = 2  # literal-ok: power-of-two check and minimum sample size
    if design.n < two or design.n & (design.n - 1):
        raise ValueError(f"n must be a power of two (>= 2), got {design.n}")
    if design.bootstrap < 1:
        raise ValueError("bootstrap must be at least 1")
    level = float(check_quantity(design.confidence, Dimension.DIMENSIONLESS).to("").magnitude)
    if not 0 < level < 1:
        raise ValueError("confidence must be strictly between 0 and 1")
    return level


def _outputs(
    model: VectorModel, params: Mapping[str, pint.Quantity], size: int
) -> tuple["np.ndarray", pint.Unit]:  # units-ok: magnitudes returned with their unit
    y = check_quantity_array(model(params))
    mags = np.asarray(y.magnitude, dtype=np.float64)
    if mags.shape != (size,):
        raise ValueError(f"model must return {size} outputs, got shape {mags.shape}")
    return mags, y.units


def sobol_indices(
    model: VectorModel,
    distributions: Mapping[str, FromUniform],
    design: SobolDesign,
) -> SobolResult:
    """Saltelli design, Saltelli 2010 first-order and Jansen 1999 total indices, bootstrap CIs.

    The model is called once with all N·(d + 2) rows stacked, so a vectorised model runs in
    one pass; ``PkOutput`` adapts the PBPK engine (one simulation per row).
    """
    names = sorted(distributions)
    d = len(names)
    level = _check_design(design, d)
    n = design.n
    matrices = 2  # literal-ok: Saltelli design uses two base matrices, A and B
    sampler = qmc.Sobol(d=matrices * d, scramble=True, rng=np.random.default_rng(design.seed))
    u = sampler.random_base2(int(np.log2(n)))
    if np.any(u <= 0) or np.any(u >= 1):
        raise ArithmeticError(f"quasi-random point on the unit-cube boundary (seed {design.seed})")
    ua, ub = u[:, :d], u[:, d:]
    blocks = [ua, ub] + [np.where(np.arange(d) == i, ub, ua) for i in range(d)]
    stacked = np.vstack(blocks)
    params = {nm: distributions[nm].from_uniform(stacked[:, j]) for j, nm in enumerate(names)}
    y, unit = _outputs(model, params, stacked.shape[0])
    fa, fb = y[:n], y[n : matrices * n]
    fab = np.column_stack([y[(matrices + i) * n : (matrices + i + 1) * n] for i in range(d)])
    if not np.var(np.concatenate([fa, fb])) > 0:
        raise ArithmeticError("output variance is zero: the indices are undefined")

    first, total, var = _estimates(fa, fb, fab)
    rng = np.random.default_rng(design.seed)
    boot_first = np.empty((design.bootstrap, d))
    boot_total = np.empty((design.bootstrap, d))
    for b in range(design.bootstrap):
        k = rng.integers(0, n, n)
        boot_first[b], boot_total[b], _ = _estimates(fa[k], fb[k], fab[k])
    hundred, two = 100, 2  # literal-ok: percent scale and two-sided interval
    lo_p, hi_p = hundred * (1 - level) / two, hundred * (1 + level) / two

    def interval(est: float, boot: "np.ndarray") -> Interval:  # units-ok: unit-free samples
        lo, hi = np.percentile(boot, [lo_p, hi_p])
        return Interval(_dimless(float(est)), _dimless(float(lo)), _dimless(float(hi)))

    indices = tuple(
        SobolIndex(
            parameter=nm,
            first_order=interval(first[i], boot_first[:, i]),
            total=interval(total[i], boot_total[:, i]),
        )
        for i, nm in enumerate(names)
    )
    two_power = 2  # literal-ok: a variance carries the output unit squared
    return SobolResult(
        indices=indices,
        output_variance=quantity(var, f"({unit})**{two_power}"),
        evaluations=int(stacked.shape[0]),
        design=design,
    )


Metric = Callable[[pint.Quantity, pint.Quantity], pint.Quantity]
"""(times, concentrations of one compartment) -> one scalar output. Must be picklable."""


@dataclass(frozen=True)
class PkOutput:
    """Adapts the PBPK engine to ``sobol_indices``: one simulation per row, then a metric."""

    build: ModelBuilder
    times: pint.Quantity
    settings: SolverSettings
    compartment: str
    metric: Metric
    workers: int = 1

    def __call__(self, params: Mapping[str, pint.Quantity]) -> pint.Quantity:
        names = sorted(params)
        size = len(params[names[0]])
        rows = [
            {nm: (float(params[nm][i].magnitude), f"{params[nm].units}") for nm in names}
            for i in range(size)
        ]
        t_plain = (np.asarray(self.times.magnitude), f"{self.times.units}")
        task = partial(_one, self.build, t_plain, self.settings)
        if self.workers > 1:
            with ProcessPoolExecutor(max_workers=self.workers) as pool:
                out = list(pool.map(task, rows))
        else:
            out = [task(r) for r in rows]
        values = [
            self.metric(
                self.times,
                quantity_array(o[0][self.compartment], "mg/L", Dimension.MASS_CONCENTRATION),
            )
            for o in out
        ]
        unit = f"{values[0].units}"
        return quantity_array(np.array([v.to(unit).magnitude for v in values]), unit)
