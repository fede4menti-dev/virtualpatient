"""Closed-form solutions of standard linear compartment models.

Used ONLY to verify the numerical engine (SPEC §10: "test the solver against analytical
solutions"). They are textbook results for linear, time-invariant kinetics; see e.g.
Gibaldi M, Perrier D. *Pharmacokinetics*, 2nd edition, Marcel Dekker, 1982, chapters 1-2
(one- and two-compartment models). The citation should be confirmed against the book's exact
equation numbers during expert review (logged in docs/MODEL_ASSUMPTIONS.md A-0006).

Validity: linear kinetics, constant parameters, all rate constants > 0, t >= 0.
All inputs and outputs are unit-checked quantities; internal units mg, L, h.
"""

import numpy as np
import pint
from numpy.typing import NDArray

from vp_units import Dimension, check_quantity_array, quantity_array
from vp_units.registry import check_quantity

Vec = NDArray[np.float64]


def _pos(q: pint.Quantity, dim: Dimension, unit: str, what: str) -> float:
    v = float(check_quantity(q, dim).to(unit).magnitude)
    if v <= 0:
        raise ValueError(f"{what} must be > 0, got {q}")
    return v


def _times(t: pint.Quantity) -> Vec:
    arr: Vec = np.asarray(
        check_quantity_array(t, Dimension.TIME).to("h").magnitude, dtype=np.float64
    )
    if np.any(arr < 0):
        raise ValueError("times must be >= 0")
    return arr


def _conc(c: Vec) -> pint.Quantity:
    return quantity_array(c, "mg/L", Dimension.MASS_CONCENTRATION)


def one_cpt_iv_bolus(
    dose: pint.Quantity, volume: pint.Quantity, clearance: pint.Quantity, t: pint.Quantity
) -> pint.Quantity:
    """C(t) = (D / V) · exp(-k t), with k = CL / V."""
    d = _pos(dose, Dimension.MASS, "mg", "dose")
    v = _pos(volume, Dimension.VOLUME, "L", "volume")
    k = _pos(clearance, Dimension.VOLUMETRIC_FLOW, "L/h", "clearance") / v
    return _conc(d / v * np.exp(-k * _times(t)))


def one_cpt_infusion(
    dose: pint.Quantity,
    *,
    duration: pint.Quantity,
    volume: pint.Quantity,
    clearance: pint.Quantity,
    t: pint.Quantity,
) -> pint.Quantity:
    """Zero-order infusion of D over T starting at 0, rate R = D / T, k = CL / V.

    During (t <= T): C = (R / CL) · (1 - exp(-k t)).
    After  (t >  T): C = C(T) · exp(-k (t - T)).
    """
    d = _pos(dose, Dimension.MASS, "mg", "dose")
    tinf = _pos(duration, Dimension.TIME, "h", "duration")
    v = _pos(volume, Dimension.VOLUME, "L", "volume")
    cl = _pos(clearance, Dimension.VOLUMETRIC_FLOW, "L/h", "clearance")
    k = cl / v
    tt = _times(t)
    rate = d / tinf
    during = rate / cl * -np.expm1(-k * np.minimum(tt, tinf))
    return _conc(np.where(tt <= tinf, during, during * np.exp(-k * np.maximum(tt - tinf, 0))))


def one_cpt_first_order_absorption(
    dose: pint.Quantity,
    *,
    bioavailability: pint.Quantity,
    ka: pint.Quantity,
    volume: pint.Quantity,
    clearance: pint.Quantity,
    t: pint.Quantity,
) -> pint.Quantity:
    """Bateman function, k = CL / V:

        C(t) = F·D·ka / V · [exp(-k t) - exp(-ka t)] / (ka - k)

    Computed as F·D·ka/V · exp(-s t) · (-expm1(-(f - s) t)) / (f - s) with s = min(k, ka),
    f = max(k, ka): accurate when ka ≈ k (no cancellation), never overflows, and tends to the
    exact limit F·D·k·t·exp(-k t)/V when ka = k.
    """
    d = _pos(dose, Dimension.MASS, "mg", "dose")
    f = float(check_quantity(bioavailability, Dimension.DIMENSIONLESS).to("dimensionless").m)
    if not 0 <= f <= 1:
        raise ValueError("bioavailability must be within [0, 1]")
    a = _pos(ka, Dimension.RATE, "1/h", "ka")
    v = _pos(volume, Dimension.VOLUME, "L", "volume")
    k = _pos(clearance, Dimension.VOLUMETRIC_FLOW, "L/h", "clearance") / v
    tt = _times(t)
    # (exp(-k t) - exp(-ka t)) / (ka - k) is symmetric in k and ka. Factor out the slower
    # exponential so neither factor can overflow (an earlier version produced 0 * inf = NaN
    # when k > ka; VALIDATION.md N-2).
    slow, fast = min(a, k), max(a, k)
    diff = fast - slow
    frac = tt if diff == 0 else -np.expm1(-diff * tt) / diff
    return _conc(f * d * a / v * np.exp(-slow * tt) * frac)


def two_cpt_iv_bolus(
    dose: pint.Quantity,
    *,
    v1: pint.Quantity,
    clearance: pint.Quantity,
    q: pint.Quantity,
    v2: pint.Quantity,
    t: pint.Quantity,
) -> pint.Quantity:
    """Two-compartment IV bolus, central concentration.

    k10 = CL/V1, k12 = Q/V1, k21 = Q/V2. alpha and beta are the roots of
    s² - (k10 + k12 + k21)·s + k10·k21 = 0, and

        C(t) = D/V1 · [ (alpha - k21)/(alpha - beta) · e^(-alpha·t)
                      + (k21 - beta)/(alpha - beta) · e^(-beta·t) ]

    beta is computed as k10·k21/alpha to avoid cancellation when beta << alpha.
    """
    d = _pos(dose, Dimension.MASS, "mg", "dose")
    vc = _pos(v1, Dimension.VOLUME, "L", "V1")
    vp = _pos(v2, Dimension.VOLUME, "L", "V2")
    k10 = _pos(clearance, Dimension.VOLUMETRIC_FLOW, "L/h", "clearance") / vc
    qq = _pos(q, Dimension.VOLUMETRIC_FLOW, "L/h", "Q")
    k12, k21 = qq / vc, qq / vp
    s = k10 + k12 + k21
    disc = s * s - 4 * k10 * k21  # literal-ok: quadratic-formula discriminant
    alpha = (s + np.sqrt(disc)) / 2  # literal-ok: quadratic formula
    beta = k10 * k21 / alpha
    tt = _times(t)
    c = (
        d
        / vc
        * (
            (alpha - k21) / (alpha - beta) * np.exp(-alpha * tt)
            + (k21 - beta) / (alpha - beta) * np.exp(-beta * tt)
        )
    )
    return _conc(c)
