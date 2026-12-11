"""PBPK ODE engine and PopPK.

Architecture layer L3. Phase 1 groundwork: linear compartment engine, closed-form reference
solutions and non-compartmental analysis, all verified against exact mathematics.
"""

from vp_pk.engine import (
    MASS_BALANCE_RTOL,
    SOLVER_UNITS,
    MassBalanceError,
    SimulationResult,
    simulate,
    simulate_reference,
)
from vp_pk.model import Compartment, Depot, Elimination, Exchange, Flow, LinearPKModel
from vp_pk.modulation import ClearanceModulation
from vp_pk.regimen import Bolus, DepotDose, Infusion, Regimen

__all__ = [
    "MASS_BALANCE_RTOL",
    "SOLVER_UNITS",
    "Bolus",
    "ClearanceModulation",
    "Compartment",
    "Depot",
    "DepotDose",
    "Elimination",
    "Exchange",
    "Flow",
    "Infusion",
    "LinearPKModel",
    "MassBalanceError",
    "Regimen",
    "SimulationResult",
    "simulate",
    "simulate_reference",
]
