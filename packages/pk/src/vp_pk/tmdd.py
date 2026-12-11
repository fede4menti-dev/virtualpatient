"""Target-mediated drug disposition (TMDD) for biologics (SPEC §7.1, Phase 8): model structure.

One central compartment with drug binding to a turned-over target. No drug in the knowledge
base uses it yet, so every result is a structural demonstration: nothing here is validated.

Full model (Mager & Jusko 2001, doi:10.1023/a:1014414520282), concentrations in nmol/L:

    dC/dt  = -kel·C - kon·C·R + koff·RC
    dR/dt  =  ksyn - kdeg·R - kon·C·R + koff·RC
    dRC/dt =  kon·C·R - koff·RC - kint·RC

with R(0) = R0 = ksyn / kdeg and IV boluses adding Dose / V to C.

Quasi-steady-state approximation (Gibiansky et al. 2008, doi:10.1007/s10928-008-9102-8), in
total drug Ctot = C + RC and total target Rtot = R + RC, with KSS = (koff + kint) / kon:

    C       = ½·[(Ctot - Rtot - KSS) + sqrt((Ctot - Rtot - KSS)² + 4·KSS·Ctot)]
    dCtot/dt = -kel·C - kint·(Ctot - C)
    dRtot/dt =  ksyn - kdeg·Rtot - (kint - kdeg)·(Ctot - C)

Validity: any positive rate constants; the QSS form is close to the full model only when
binding equilibrates fast relative to the other processes (Gibiansky 2008). Both forms were
written from the published equations as commonly reproduced; I have not read the full papers,
so this is marked for expert review (docs/MODEL_ASSUMPTIONS.md A-0039).

Drug mass balance is checked at every output time: Σ dose = V·(C + RC) + eliminated, where
eliminated = ∫ V·(kel·C + kint·RC) dt (linear and target-mediated routes kept separately).
"""

import itertools
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
import pint
from numpy.typing import NDArray
from scipy.integrate import solve_ivp

from vp_audit import SolverSettings
from vp_units import Dimension, check_quantity, quantity_array

Vec = NDArray[np.float64]  # units-ok: internal solver arrays in nmol/L, nmol and h only

_C, _A, _T = "nmol/L", "nmol", "h"
MASS_BALANCE_RTOL = 1e-6  # literal-ok: SPEC §8.1 required mass-balance relative tolerance


class TmddMassBalanceError(ArithmeticError):
    """Drug was created or lost by the numerics; the result is refused."""


@dataclass(frozen=True)
class TmddParameters:
    """All rates as quantities; checked for dimension and sign on construction."""

    volume: pint.Quantity
    kel: pint.Quantity
    kon: pint.Quantity
    koff: pint.Quantity
    kint: pint.Quantity
    ksyn: pint.Quantity
    kdeg: pint.Quantity

    def __post_init__(self) -> None:
        dims = {
            "volume": Dimension.VOLUME,
            "kel": Dimension.RATE,
            "koff": Dimension.RATE,
            "kint": Dimension.RATE,
            "kdeg": Dimension.RATE,
        }
        for name, dim in dims.items():
            q = check_quantity(getattr(self, name), dim)
            if q.magnitude <= 0:
                raise ValueError(f"{name} must be > 0")
        if self.kon.to(f"1/({_C}*{_T})").magnitude <= 0:
            raise ValueError("kon must be > 0")
        if self.ksyn.to(f"{_C}/{_T}").magnitude <= 0:
            raise ValueError("ksyn must be > 0")

    def _mags(self) -> tuple[float, float, float, float, float, float, float]:
        return (
            float(self.volume.to("L").magnitude),
            float(self.kel.to(f"1/{_T}").magnitude),
            float(self.kon.to(f"1/({_C}*{_T})").magnitude),
            float(self.koff.to(f"1/{_T}").magnitude),
            float(self.kint.to(f"1/{_T}").magnitude),
            float(self.ksyn.to(f"{_C}/{_T}").magnitude),
            float(self.kdeg.to(f"1/{_T}").magnitude),
        )

    @property
    def r0(self) -> pint.Quantity:
        """Baseline free target R0 = ksyn / kdeg."""
        return (self.ksyn / self.kdeg).to(_C)

    @property
    def kss(self) -> pint.Quantity:
        """Quasi-steady-state constant KSS = (koff + kint) / kon."""
        return ((self.koff + self.kint) / self.kon).to(_C)


@dataclass(frozen=True)
class TmddResult:
    times: pint.Quantity
    free_drug: pint.Quantity
    free_target: pint.Quantity
    complex: pint.Quantity
    eliminated_linear: pint.Quantity
    eliminated_target: pint.Quantity
    max_mass_balance_error: float  # units-ok: relative, dimensionless


@dataclass(frozen=True)
class TmddDose:
    """IV bolus of drug (amount in nmol, given at ``time``)."""

    time: pint.Quantity
    amount: pint.Quantity


def _check(doses: Sequence[TmddDose], t_out: pint.Quantity) -> tuple[Vec, Vec, Vec]:
    if not doses:
        raise ValueError("at least one dose is needed")
    td = np.array([float(check_quantity(d.time, Dimension.TIME).to(_T).magnitude) for d in doses])
    ad = np.array(
        [float(check_quantity(d.amount, Dimension.AMOUNT).to(_A).magnitude) for d in doses]
    )
    if np.any(td < 0) or np.any(np.diff(td) < 0) or np.any(ad <= 0):
        raise ValueError("doses must be at times >= 0, in order, with amount > 0")
    t = np.asarray(t_out.to(_T).magnitude, dtype=np.float64)
    if t.ndim != 1 or t.size == 0 or np.any(np.diff(t) <= 0) or t[0] < 0:
        raise ValueError("output times must be strictly increasing and >= 0")
    if td[-1] > t[-1]:
        raise ValueError("a dose after the last output time would not be simulated")
    return td, ad, t


def _segments(td: Vec, t: Vec) -> list[tuple[float, float]]:
    edges = sorted({0.0, *td.tolist(), float(t[-1])})
    return list(itertools.pairwise(edges))


def simulate_tmdd(  # noqa: PLR0915
    p: TmddParameters,
    doses: Sequence[TmddDose],
    t_out: pint.Quantity,
    settings: SolverSettings,
    *,
    approximation: str = "full",
) -> TmddResult:
    """Simulate full TMDD or its QSS approximation (``approximation='qss'``).

    The state is integrated segment by segment between doses so the solver never steps over a
    bolus. Output at a dose time includes that dose.
    """
    if approximation not in ("full", "qss"):
        raise ValueError("approximation must be 'full' or 'qss'")
    td, ad, t = _check(doses, t_out)
    v, kel, kon, koff, kint, ksyn, kdeg = p._mags()
    r0 = ksyn / kdeg
    kss = (koff + kint) / kon

    def free(ctot: float, rtot: float) -> float:  # units-ok: nmol/L internal
        b = ctot - rtot - kss
        return float(0.5 * (b + np.sqrt(b * b + 4 * kss * ctot)))  # literal-ok: QSS root

    def rhs_full(_t: float, y: Vec) -> Vec:
        c, r, rc, _el, _et = y
        bind = kon * c * r - koff * rc
        return np.array(
            [-kel * c - bind, ksyn - kdeg * r - bind, bind - kint * rc, v * kel * c, v * kint * rc]
        )

    def rhs_qss(_t: float, y: Vec) -> Vec:
        ctot, rtot, _el, _et = y
        c = free(ctot, rtot)
        rc = ctot - c
        return np.array(
            [
                -kel * c - kint * rc,
                ksyn - kdeg * rtot - (kint - kdeg) * rc,
                v * kel * c,
                v * kint * rc,
            ]
        )

    full = approximation == "full"
    y = np.array([0.0, r0, 0.0, 0.0, 0.0]) if full else np.array([0.0, r0, 0.0, 0.0])
    out = np.empty((t.size, y.size))
    dosed_out = np.empty(t.size)
    given = 0.0
    k_out = 0

    def take(at: float, state: Vec) -> None:
        nonlocal k_out
        while k_out < t.size and t[k_out] == at:
            out[k_out], dosed_out[k_out] = state, given
            k_out += 1

    for t0, t1 in _segments(td, t):
        add = ad[td == t0].sum()
        y[0] += add / v
        given += add
        take(t0, y)
        inside = t[(t > t0) & (t < t1)]
        sol = solve_ivp(
            rhs_full if full else rhs_qss,
            (t0, t1),
            y,
            method=settings.method.value,
            rtol=settings.rtol,
            atol=settings.atol,
            t_eval=np.append(inside, t1),
        )
        if not sol.success:
            raise ArithmeticError(f"TMDD solver failed: {sol.message}")
        for j, tt in enumerate(sol.t[:-1]):
            take(float(tt), sol.y[:, j])
        y = sol.y[:, -1].copy()
    # Last output time: any dose given exactly then is included (right-continuous).
    add = ad[td == t[-1]].sum()
    y[0] += add / v
    given += add
    take(float(t[-1]), y)
    if full:
        c, r, rc, el, et = out.T
    else:
        ctot, rtot, el, et = out.T
        c = np.array([free(a, b) for a, b in zip(ctot, rtot, strict=True)])
        rc = ctot - c
        r = rtot - rc
    in_body = v * (c + rc)
    scale = np.maximum(dosed_out, np.finfo(float).tiny)
    err = np.abs(dosed_out - in_body - el - et) / scale
    worst = float(err.max())
    if worst > MASS_BALANCE_RTOL:
        raise TmddMassBalanceError(f"drug mass balance off by {worst:.2e} (relative)")
    return TmddResult(
        times=quantity_array(t, _T, Dimension.TIME),
        free_drug=quantity_array(c, _C, Dimension.MOLAR_CONCENTRATION),
        free_target=quantity_array(r, _C, Dimension.MOLAR_CONCENTRATION),
        complex=quantity_array(rc, _C, Dimension.MOLAR_CONCENTRATION),
        eliminated_linear=quantity_array(el, _A, Dimension.AMOUNT),
        eliminated_target=quantity_array(et, _A, Dimension.AMOUNT),
        max_mass_balance_error=worst,
    )
