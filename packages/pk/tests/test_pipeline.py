"""End to end: simulate -> explicit noise handling -> AUC, against exact integrals.

Arbitrary parameters, not clinical values.

Covers: REQ-012, REQ-013
"""

import numpy as np
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from vp_audit.sim_snapshot import SolverMethod, SolverSettings
from vp_pk import Bolus, Compartment, Elimination, LinearPKModel, Regimen, simulate
from vp_pk.nca import AucMethod, auc, zero_solver_noise
from vp_units import quantity, quantity_array

S = SolverSettings(method=SolverMethod.BDF, rtol=1e-8, atol=1e-10, solver_units="mg_L_h")


@settings(max_examples=30, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(d=st.floats(1, 1000), v=st.floats(1, 500), c=st.floats(0.1, 50))
def test_auc_of_simulated_bolus_matches_exact_integral(d: float, v: float, c: float) -> None:
    # AUC(0..T) = D/CL · (1 - e^(-(CL/V)·T))
    end, n = 72.0, 1441
    t = quantity_array(np.linspace(0, end, n), "h")
    model = LinearPKModel(
        compartments=(Compartment(name="central", volume=quantity(v, "L")),),
        eliminations=(Elimination(compartment="central", clearance=quantity(c, "L/h")),),
    )
    reg = Regimen(
        doses=(Bolus(time=quantity(0, "h"), amount=quantity(d, "mg"), compartment="central"),)
    )
    r = simulate(model, reg, t, S)
    assert r.numerical_error_estimate is not None
    # Floor from the run's own error estimate (relative to dose), as concentration.
    floor = quantity(10 * float(r.numerical_error_estimate.magnitude) * d / v, "mg/L")
    conc, _ = zero_solver_noise(r.concentrations["central"], floor)
    exact = d / c * -np.expm1(-(c / v) * end)
    got = auc(t, conc, AucMethod.LINEAR_UP_LOG_DOWN).to("mg*h/L").magnitude
    assert got == pytest.approx(exact, rel=1e-5)
