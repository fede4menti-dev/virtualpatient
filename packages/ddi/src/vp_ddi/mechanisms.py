"""Enzyme-level drug-drug interaction mechanisms (SPEC §8.3, Phase 2).

Functional forms only. Every constant (Ki, KI, kinact, kdeg, Emax, EC50, fm, Fg and the
induction scaling factor d) is a parameter passed in by the caller, who resolves it from the
Evidence KB. Concentrations are the UNBOUND inhibitor concentration at the relevant site
([I]u); passing a total concentration is the caller's error and cannot be detected here.

Equations (as in SPEC §8.3; static model as in Fahmi et al. 2009, Drug Metab Dispos
37:1658-66, doi:10.1124/dmd.108.026252, and ICH M12 Step 5, EMA/CHMP/ICH/652460/2022,
section 7.5.1.2 and Table 3, page 45/63; checked against that primary text 2026-12-10):

    Reversible:  A = 1 / (1 + [I]u / Ki)                       CLint,inh = A · CLint
    TDI (MBI):   dE/dt = kdeg·E0 - kdeg·E - λ·E,   λ = kinact·[I]u / (KI + [I]u)
                 steady state  B = E_ss / E0 = kdeg / (kdeg + λ)
    Induction:   C = 1 + d · Emax · [I]u / (EC50 + [I]u)
    Static AUC ratio for a substrate cleared by the affected enzyme (fraction fm in liver,
    gut availability Fg without interaction):
        AUCR = 1 / [ (A·B·C)_g · (1 - Fg) + Fg ] · 1 / [ (A·B·C)_h · fm + (1 - fm) ]

Validity: each form assumes a single enzyme pool, unbound-concentration-driven kinetics and,
for the static model, constant [I]u and negligible extrahepatic clearance of the victim (as
ICH M12 states). M12 notes the static model "can be overly conservative and thus result in
false positive results". The dynamic (time-varying) answer comes from the PBPK
engine; the static ratio is the regulatory cross-check (SPEC §8.3), never the only answer.
"""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pint
from scipy.integrate import solve_ivp

from vp_audit import SolverSettings
from vp_units import (
    Dimension,
    check_quantity,
    check_quantity_array,
    quantity,
    quantity_array,
)

CONCENTRATIONS = (Dimension.MOLAR_CONCENTRATION, Dimension.MASS_CONCENTRATION)


def _ratio(numerator: pint.Quantity, denominator: pint.Quantity, what: str) -> float:
    """[I]/K with both as concentrations of the same kind; raises on a mixed mass/molar pair."""
    n_dim = next((d for d in CONCENTRATIONS if numerator.check(d.value)), None)
    d_dim = next((d for d in CONCENTRATIONS if denominator.check(d.value)), None)
    if n_dim is None or d_dim is None:
        raise ValueError(f"{what}: both values must be concentrations")
    if n_dim is not d_dim:
        raise ValueError(
            f"{what}: one value is molar and the other a mass concentration; convert with an "
            "explicit molecular weight first (vp_units.mass_to_amount)"
        )
    if numerator.magnitude < 0:
        raise ValueError(f"{what}: inhibitor concentration cannot be negative")
    if denominator.magnitude <= 0:
        raise ValueError(f"{what}: the constant must be greater than zero")
    return float(check_quantity(numerator / denominator, Dimension.DIMENSIONLESS).to("").magnitude)


def _dimensionless(x: float) -> pint.Quantity:
    return quantity(x, "dimensionless", Dimension.DIMENSIONLESS)


def _fraction(q: pint.Quantity, name: str, *, allow_zero: bool = True) -> float:
    v = float(check_quantity(q, Dimension.DIMENSIONLESS).to("").magnitude)
    if not (0 <= v <= 1) or (not allow_zero and v == 0):
        raise ValueError(f"{name} must be a fraction between 0 and 1, got {v}")
    return v


def reversible_fraction(i_u: pint.Quantity, ki: pint.Quantity) -> pint.Quantity:
    """A = 1 / (1 + [I]u / Ki): fraction of intrinsic clearance left under reversible inhibition."""
    return _dimensionless(1 / (1 + _ratio(i_u, ki, "reversible inhibition")))


def inactivation_rate(
    i_u: pint.Quantity, kinact: pint.Quantity, ki_inact: pint.Quantity
) -> pint.Quantity:
    """λ = kinact · [I]u / (KI + [I]u): first-order enzyme loss rate caused by the inhibitor."""
    k = check_quantity(kinact, Dimension.RATE)
    if k.magnitude < 0:
        raise ValueError("kinact cannot be negative")
    r = _ratio(i_u, ki_inact, "time-dependent inhibition")
    return check_quantity(k * (r / (1 + r)), Dimension.RATE)


def tdi_fraction(
    i_u: pint.Quantity, kinact: pint.Quantity, ki_inact: pint.Quantity, kdeg: pint.Quantity
) -> pint.Quantity:
    """B = kdeg / (kdeg + λ): steady-state active enzyme relative to baseline."""
    kd = check_quantity(kdeg, Dimension.RATE)
    if kd.magnitude <= 0:
        raise ValueError("kdeg must be greater than zero")
    lam = inactivation_rate(i_u, kinact, ki_inact)
    return _dimensionless(float((kd / (kd + lam)).to("").magnitude))


def induction_fold(
    i_u: pint.Quantity, emax: pint.Quantity, ec50: pint.Quantity, d: pint.Quantity
) -> pint.Quantity:
    """C = 1 + d · Emax · [I]u / (EC50 + [I]u): fold change in enzyme amount from induction.

    ``emax`` is the maximal fold increase above baseline (dimensionless); ``d`` is the
    calibration factor of the static model (an evidence record, e.g. from regulatory guidance).
    """
    e = float(check_quantity(emax, Dimension.DIMENSIONLESS).to("").magnitude)
    dd = float(check_quantity(d, Dimension.DIMENSIONLESS).to("").magnitude)
    if e < 0 or dd < 0:
        raise ValueError("Emax and d cannot be negative")
    r = _ratio(i_u, ec50, "induction")
    return _dimensionless(1 + dd * e * r / (1 + r))


def static_auc_ratio(
    *,
    fm: pint.Quantity,
    fg: pint.Quantity,
    hepatic: pint.Quantity,
    gut: pint.Quantity,
) -> pint.Quantity:
    """Mechanistic static model AUC ratio (victim AUC with / without the perpetrator).

    ``hepatic`` and ``gut`` are the combined enzyme factors A·B·C at each site (1 = no effect).
    ``fm`` is the fraction of the victim's clearance through the affected enzyme in the liver;
    ``fg`` the victim's intestinal availability without interaction.
    """
    f_m = _fraction(fm, "fm")
    f_g = _fraction(fg, "Fg", allow_zero=False)
    h = float(check_quantity(hepatic, Dimension.DIMENSIONLESS).to("").magnitude)
    g = float(check_quantity(gut, Dimension.DIMENSIONLESS).to("").magnitude)
    if h <= 0 or g <= 0:
        raise ValueError("enzyme factors must be greater than zero")
    gut_term = 1 / (g * (1 - f_g) + f_g)
    liver_term = 1 / (h * f_m + (1 - f_m))
    return _dimensionless(gut_term * liver_term)


@dataclass(frozen=True)
class TdiParameters:
    """Time-dependent inhibition constants for one inhibitor-enzyme pair (all from the KB)."""

    kinact: pint.Quantity
    ki_inact: pint.Quantity
    kdeg: pint.Quantity


def enzyme_time_course(
    times: pint.Quantity,
    inhibitor: Callable[[pint.Quantity], pint.Quantity],
    tdi: TdiParameters,
    solver: SolverSettings,
) -> pint.Quantity:
    """Active enzyme relative to baseline, E(t)/E0, under a time-varying [I]u(t).

    Solves dE/dt = kdeg·(E0 - E) - λ(t)·E with E(0) = E0 (stiff-safe LSODA, explicit
    tolerances from ``solver``; time in hours internally). ``inhibitor(t)`` returns [I]u at
    time t. Returns a dimensionless array.
    """
    t_h = np.asarray(check_quantity_array(times, Dimension.TIME).to("h").magnitude, dtype=float)
    if t_h.ndim != 1 or t_h.size == 0 or np.any(np.diff(t_h) < 0):
        raise ValueError("times must be a non-empty, non-decreasing 1-D array")
    kd = float(check_quantity(tdi.kdeg, Dimension.RATE).to("1/h").magnitude)
    if kd <= 0:
        raise ValueError("kdeg must be greater than zero")

    def rhs(t: float, e: np.ndarray) -> np.ndarray:
        lam = float(
            inactivation_rate(inhibitor(quantity(t, "h")), tdi.kinact, tdi.ki_inact)
            .to("1/h")
            .magnitude
        )
        return np.array([kd * (1 - e[0]) - lam * e[0]])

    sol = solve_ivp(
        rhs,
        (float(t_h[0]), float(t_h[-1])),
        np.array([1.0]),
        method=solver.method.value,
        t_eval=t_h,
        rtol=solver.rtol,
        atol=solver.atol,
    )
    if not sol.success:
        raise ArithmeticError(f"enzyme turnover solve failed: {sol.message}")
    return quantity_array(sol.y[0], "dimensionless", Dimension.DIMENSIONLESS)
