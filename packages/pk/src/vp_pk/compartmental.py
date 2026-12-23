"""One- and two-compartment plasma models for population-PK drugs.

Many drugs a clinician monitors (vancomycin, gentamicin, meropenem, digoxin) have no
published whole-body tissue partition set, so the perfusion-limited PBPK model of
``vp_pk.pbpk`` cannot be built for them honestly. What the literature does publish for
these drugs is a population model: clearance, volumes, intercompartmental clearance, the
covariates each depends on, and the between-subject variability of each. This module turns
such a published parameter set into the same :class:`~vp_pk.model.LinearPKModel` the engine
already solves, so one solver, one mass-balance check and one Monte Carlo path serve both.

What this model can and cannot say (stated on screen, SPEC rule 3):

* It gives the concentration in plasma only. It has no tissues, so it cannot answer "how
  much is in the brain"; a PBPK drug can.
* The parameters are empirical: they are fitted to the study population named in the source,
  and carry that population's covariates. Outside it the model is extrapolating.
* Volumes are apparent volumes of distribution, not anatomical volumes. The engine's mass
  balance still holds, because the compartments are mathematical.

Structure (Gibaldi M, Perrier D. *Pharmacokinetics*, 2nd edition, Marcel Dekker, 1982,
chapter 2; the same textbook the closed-form checks in ``vp_pk.analytical`` come from, see
docs/MODEL_ASSUMPTIONS.md A-0006):

    one compartment      dA/dt = -CL/V1 · A
    two compartments     dA1/dt = -(CL + Q)/V1 · A1 + Q/V2 · A2
                         dA2/dt = Q/V1 · A1 - Q/V2 · A2

Validity: linear (first-order) kinetics, parameters constant over the simulated period, all
of CL, V1, Q, V2 strictly positive. Saturable elimination (phenytoin), time-varying
clearance and target-mediated disposition are NOT covered; a drug whose source reports
nonlinearity must not be modelled here.

All inputs and outputs are unit-checked quantities.
"""

import math
from typing import Self

import pint
from pydantic import BaseModel, ConfigDict, model_validator

from vp_pk.model import Compartment, Depot, Elimination, Exchange, LinearPKModel
from vp_units import Dimension
from vp_units.registry import check_quantity, quantity

CENTRAL = "central"
"""Name of the compartment whose concentration is the measured plasma concentration."""

PERIPHERAL = "peripheral"
"""Name of the second compartment of a two-compartment model."""

DEPOT = "depot"
"""Name of the absorption site for an extravascular dose."""

ONE_COMPARTMENT = 1  # literal-ok: a count of compartments, not a measurement
TWO_COMPARTMENTS = 2  # literal-ok: a count of compartments, not a measurement

_LN2 = math.log(2)  # literal-ok: the 2 of a half-life, part of the definition


def _positive(q: pint.Quantity, dim: Dimension, what: str) -> pint.Quantity:
    q = check_quantity(q, dim)
    if q.magnitude <= 0:
        raise ValueError(f"{what} must be > 0, got {q}")
    return q


class CompartmentalParameters(BaseModel):
    """A published population-PK parameter set for one patient, already covariate-adjusted.

    ``peripheral_volume`` and ``intercompartmental_clearance`` are given together or not at
    all: one without the other is a half-specified two-compartment model, which is rejected
    rather than silently completed (SPEC §14: no silent defaults).
    """

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    clearance: pint.Quantity
    central_volume: pint.Quantity
    intercompartmental_clearance: pint.Quantity | None = None
    peripheral_volume: pint.Quantity | None = None
    absorption_rate: pint.Quantity | None = None
    bioavailability: pint.Quantity | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        _positive(self.clearance, Dimension.VOLUMETRIC_FLOW, "clearance")
        _positive(self.central_volume, Dimension.VOLUME, "central volume")
        if (self.intercompartmental_clearance is None) != (self.peripheral_volume is None):
            raise ValueError(
                "a two-compartment model needs both intercompartmental clearance and "
                "peripheral volume; give both or neither"
            )
        if self.intercompartmental_clearance is not None:
            _positive(
                self.intercompartmental_clearance,
                Dimension.VOLUMETRIC_FLOW,
                "intercompartmental clearance",
            )
        if self.peripheral_volume is not None:
            _positive(self.peripheral_volume, Dimension.VOLUME, "peripheral volume")
        if (self.absorption_rate is None) != (self.bioavailability is None):
            raise ValueError(
                "an absorption model needs both the absorption rate constant and the "
                "bioavailable fraction; give both or neither"
            )
        if self.absorption_rate is not None:
            _positive(self.absorption_rate, Dimension.RATE, "absorption rate constant")
        if self.bioavailability is not None:
            f = check_quantity(self.bioavailability, Dimension.DIMENSIONLESS)
            if not 0 < f.to("dimensionless").magnitude <= 1:
                raise ValueError(f"bioavailability must be within (0, 1], got {f}")
        return self

    @property
    def compartments(self) -> int:
        """1 or 2: how many disposition compartments this parameter set describes."""
        return ONE_COMPARTMENT if self.peripheral_volume is None else TWO_COMPARTMENTS

    @property
    def has_depot(self) -> bool:
        """True when a dose enters through an absorption site rather than the blood."""
        return self.absorption_rate is not None


def build_model(p: CompartmentalParameters) -> LinearPKModel:
    """The engine model for ``p``: central (+ peripheral) (+ depot), elimination from central."""
    comps = [Compartment(name=CENTRAL, volume=p.central_volume)]
    exchanges: list[Exchange] = []
    if p.peripheral_volume is not None and p.intercompartmental_clearance is not None:
        comps.append(Compartment(name=PERIPHERAL, volume=p.peripheral_volume))
        exchanges.append(Exchange(a=CENTRAL, b=PERIPHERAL, flow=p.intercompartmental_clearance))
    depots: list[Depot] = []
    if p.absorption_rate is not None and p.bioavailability is not None:
        depots.append(
            Depot(
                name=DEPOT,
                target=CENTRAL,
                ka=p.absorption_rate,
                availability=p.bioavailability,
            )
        )
    return LinearPKModel(
        compartments=tuple(comps),
        eliminations=(Elimination(compartment=CENTRAL, clearance=p.clearance),),
        exchanges=tuple(exchanges),
        depots=tuple(depots),
    )


def disposition_rate_constants(p: CompartmentalParameters) -> tuple[pint.Quantity, ...]:
    """Macro rate constants of the disposition phases, fastest first.

    One compartment: ``(k,)`` with k = CL / V1.

    Two compartments, with k10 = CL/V1, k12 = Q/V1, k21 = Q/V2 (Gibaldi and Perrier
    chapter 2): alpha and beta are the roots of

        lambda^2 - (k10 + k12 + k21) · lambda + k10 · k21 = 0

    so alpha = (s + sqrt(s^2 - 4·k10·k21)) / 2 and beta = (s - sqrt(s^2 - 4·k10·k21)) / 2
    with s = k10 + k12 + k21. The discriminant is never negative for positive rate
    constants, so both roots are real and positive.
    """
    k10 = float((p.clearance / p.central_volume).to("1/h").magnitude)
    if p.peripheral_volume is None or p.intercompartmental_clearance is None:
        return (quantity(k10, "1/h", Dimension.RATE),)
    k12 = float((p.intercompartmental_clearance / p.central_volume).to("1/h").magnitude)
    k21 = float((p.intercompartmental_clearance / p.peripheral_volume).to("1/h").magnitude)
    s = k10 + k12 + k21
    root = math.sqrt(max(s * s - 4 * k10 * k21, 0.0))  # literal-ok: 4 from the quadratic formula
    alpha = (s + root) / 2  # literal-ok: 2 from the quadratic formula
    beta = (s - root) / 2  # literal-ok: 2 from the quadratic formula
    return (
        quantity(alpha, "1/h", Dimension.RATE),
        quantity(beta, "1/h", Dimension.RATE),
    )


def half_lives(p: CompartmentalParameters) -> tuple[pint.Quantity, ...]:
    """Half-life of each disposition phase, fastest first: t_half = ln 2 / lambda.

    For a two-compartment drug the last value is the terminal half-life, the one that
    governs how long the drug takes to wash out; the first is the distribution phase, which
    is what makes an early sample fall quickly.
    """
    return tuple(
        quantity(_LN2 / float(k.to("1/h").magnitude), "h", Dimension.TIME)
        for k in disposition_rate_constants(p)
    )


def steady_state_volume(p: CompartmentalParameters) -> pint.Quantity:
    """Volume of distribution at steady state: V1 for one compartment, V1 + V2 for two."""
    if p.peripheral_volume is None:
        return p.central_volume
    return p.central_volume + p.peripheral_volume
