"""TMDD structure (Mager & Jusko 2001; QSS: Gibiansky 2008): limits, invariants, signature.

Arbitrary parameter values, not any real drug.

Covers: REQ-048, REQ-012, REQ-013
"""

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vp_audit import SolverSettings
from vp_audit.sim_snapshot import SolverMethod
from vp_pk.tmdd import TmddDose, TmddParameters, simulate_tmdd
from vp_units import quantity, quantity_array

TIGHT = SolverSettings(method=SolverMethod.LSODA, rtol=1e-10, atol=1e-12, solver_units="nmol_L_h")


def params(**over: float) -> TmddParameters:
    v = {
        "volume": 3.0,
        "kel": 0.01,
        "kon": 0.5,
        "koff": 0.05,
        "kint": 0.2,
        "ksyn": 0.5,
        "kdeg": 0.1,
    }
    v.update(over)
    return TmddParameters(
        volume=quantity(v["volume"], "L"),
        kel=quantity(v["kel"], "1/h"),
        kon=quantity(v["kon"], "1/(nmol/L*h)"),
        koff=quantity(v["koff"], "1/h"),
        kint=quantity(v["kint"], "1/h"),
        ksyn=quantity(v["ksyn"], "nmol/L/h"),
        kdeg=quantity(v["kdeg"], "1/h"),
    )


def dose(nmol: float, at: float = 0.0) -> TmddDose:
    return TmddDose(time=quantity(at, "h"), amount=quantity(nmol, "nmol"))


T = quantity_array(np.linspace(0, 200, 201), "h")


def test_without_target_it_is_linear_one_compartment() -> None:
    p = params(ksyn=1e-12)  # R0 = 1e-11 nmol/L: no target to speak of
    r = simulate_tmdd(p, [dose(30)], T, TIGHT)
    t = T.to("h").magnitude
    exact = 30 / 3.0 * np.exp(-0.01 * t)
    assert np.allclose(r.free_drug.to("nmol/L").magnitude, exact, rtol=1e-6, atol=1e-12)


def test_target_starts_at_baseline_and_complex_at_zero() -> None:
    p = params()
    r = simulate_tmdd(p, [dose(30, at=10)], T, TIGHT)
    before = T.to("h").magnitude < 10
    assert np.allclose(r.free_target.to("nmol/L").magnitude[before], p.r0.to("nmol/L").magnitude)
    assert np.all(r.complex.to("nmol/L").magnitude[before] == 0)
    assert r.free_drug.to("nmol/L").magnitude[10] == pytest.approx(10)  # dose included at t=10


def test_clearance_falls_with_dose() -> None:
    # Mager & Jusko 2001: apparent clearance decreases with dose when binding eliminates drug.
    t = T.to("h").magnitude
    auc_per_dose = []
    frac_target = []
    for d in (3.0, 30.0, 300.0):
        r = simulate_tmdd(params(), [dose(d)], T, TIGHT)
        c = r.free_drug.to("nmol/L").magnitude + r.complex.to("nmol/L").magnitude
        auc_per_dose.append(np.trapezoid(c, t) / d)
        et, el = (
            r.eliminated_target.to("nmol").magnitude[-1],
            r.eliminated_linear.to("nmol").magnitude[-1],
        )
        frac_target.append(et / (et + el))
    assert auc_per_dose[0] < auc_per_dose[1] < auc_per_dose[2]
    assert frac_target[0] > frac_target[1] > frac_target[2]


def _qss_error(kon: float, koff: float) -> float:
    p = params(kon=kon, koff=koff)  # KSS fixed at 0.104 nmol/L, binding speed varied
    a = simulate_tmdd(p, [dose(30)], T, TIGHT).free_drug.to("nmol/L").magnitude[5:60]
    b = simulate_tmdd(p, [dose(30)], T, TIGHT, approximation="qss").free_drug
    return float(np.max(np.abs(a - b.to("nmol/L").magnitude[5:60]) / a))


def test_qss_converges_to_the_full_model_as_binding_gets_faster() -> None:
    # The QSS error is an approximation error, so it must shrink in proportion to how much
    # faster binding is than the other processes (checked from 5 h on, away from t = 0 where
    # QSS binds instantly by construction).
    errs = [_qss_error(k, k / 10) for k in (50.0, 500.0, 5000.0)]
    assert errs[2] < 0.001
    assert errs[0] / errs[1] == pytest.approx(10, rel=0.1)
    assert errs[1] / errs[2] == pytest.approx(10, rel=0.1)


def test_qss_differs_when_binding_is_slow() -> None:
    p = params(kon=0.001, koff=0.0001)
    full = simulate_tmdd(p, [dose(30)], T, TIGHT)
    qss = simulate_tmdd(p, [dose(30)], T, TIGHT, approximation="qss")
    a = full.free_drug.to("nmol/L").magnitude[1:20]
    b = qss.free_drug.to("nmol/L").magnitude[1:20]
    assert not np.allclose(a, b, rtol=0.02)


@settings(max_examples=25, deadline=None)
@given(
    kel=st.floats(1e-3, 1.0),
    kon=st.floats(1e-3, 10.0),
    koff=st.floats(1e-3, 10.0),
    kint=st.floats(1e-3, 10.0),
    ksyn=st.floats(1e-3, 10.0),
    kdeg=st.floats(1e-3, 1.0),
    d=st.floats(0.1, 1000.0),
    approx=st.sampled_from(["full", "qss"]),
)
def test_mass_balance_holds_for_random_systems(  # noqa: PLR0917
    kel: float,
    kon: float,
    koff: float,
    kint: float,
    ksyn: float,
    kdeg: float,
    d: float,
    approx: str,
) -> None:
    p = params(kel=kel, kon=kon, koff=koff, kint=kint, ksyn=ksyn, kdeg=kdeg)
    r = simulate_tmdd(p, [dose(d), dose(d / 2, at=50)], T, TIGHT, approximation=approx)
    assert r.max_mass_balance_error <= 1e-6
    assert np.all(r.free_drug.to("nmol/L").magnitude >= -1e-9)


@pytest.mark.parametrize("bad", [{"kel": 0.0}, {"kon": -1.0}, {"ksyn": 0.0}, {"volume": 0.0}])
def test_non_positive_rates_are_refused(bad: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="must be > 0"):
        params(**bad)


def test_doses_out_of_order_or_bad_options_are_refused() -> None:
    with pytest.raises(ValueError, match="in order"):
        simulate_tmdd(params(), [dose(1, at=5), dose(1, at=1)], T, TIGHT)
    with pytest.raises(ValueError, match="after the last output"):
        simulate_tmdd(params(), [dose(1, at=500)], T, TIGHT)
    with pytest.raises(ValueError, match="approximation"):
        simulate_tmdd(params(), [dose(1)], T, TIGHT, approximation="mm")
