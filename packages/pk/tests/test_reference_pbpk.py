"""Whole-body PBPK on the sourced reference adult (organ volumes and flows from the KB drafts).

Covers: REQ-040, REQ-031, REQ-012, REQ-013

The body is real (sourced draft records); the DRUG values and the GFR below are arbitrary test
inputs chosen to exercise the mathematics, not a physiological or drug value. The checks are
exact identities of the model on this body:
* the mapping keeps every volume and flow, and the derived flows add up;
* steady-state clearance is the well-stirred liver plus the renal term;
* a mixed IV + oral regimen balances mass and agrees with the exact solution.
"""

from pathlib import Path

import numpy as np
import pytest

from vp_audit import SolverMethod, SolverSettings
from vp_evidence.drafts import load_bundle
from vp_patient.coefficients import DraftBundleSource
from vp_patient.reference_body import reference_body
from vp_pk import Regimen, engine, simulate, simulate_reference
from vp_pk.clearance import unbound_fraction_in_blood, well_stirred_hepatic_clearance
from vp_pk.pbpk import (
    ARTERIAL,
    VENOUS,
    DrainsTo,
    DrugDisposition,
    OralAbsorption,
    RenalHandling,
    build_model,
    iv_bolus,
    oral_dose,
    physiology_from_reference,
)
from vp_units import Dimension, quantity, quantity_array

BUNDLE = load_bundle(
    Path(__file__).resolve().parents[3] / "kb" / "drafts" / "physiology_adult_reference.json"
)
SRC = DraftBundleSource(BUNDLE)
KEYS = [r.key for r in BUNDLE.records]
SOLVER = SolverSettings(method=SolverMethod.LSODA, rtol=1e-8, atol=1e-10, solver_units="mg_L_h")
GFR = 6.0  # L/h, arbitrary test input


def q(v: float, u: str):  # type: ignore[no-untyped-def]
    return quantity(v, u)


def ref(sex: str = "male", years: float = 30):  # type: ignore[no-untyped-def]
    return reference_body(SRC, KEYS, sex, quantity(years, "year", Dimension.TIME))  # type: ignore[arg-type]


def drug(*, cl_int: float = 40.0, fu: float = 0.3, bp: float = 0.8) -> DrugDisposition:
    names = [t.name for t in ref().tissues]
    return DrugDisposition(
        fu=q(fu, "dimensionless"),
        blood_plasma_ratio=q(bp, "dimensionless"),
        kp={n: q(1.0 + 0.5 * i, "dimensionless") for i, n in enumerate(names)},
        hepatic_intrinsic_clearance=q(cl_int, "L/h"),
        renal=RenalHandling(
            secretion_clearance=q(0.0, "L/h"), fraction_reabsorbed=q(0.0, "dimensionless")
        ),
    )


@pytest.mark.parametrize(("sex", "years"), [("male", 30), ("female", 47.5), ("female", 100)])
def test_mapping_keeps_volumes_and_flows(sex: str, years: float) -> None:
    b = ref(sex, years)
    phys = physiology_from_reference(b, q(GFR, "L/h"))
    assert phys.arterial_volume == b.arterial_volume
    assert phys.venous_volume == b.venous_volume
    for t in b.tissues:
        p = phys.tissue(t.name)
        assert p.volume == t.volume
        assert p.blood_flow == t.blood_flow
        assert p.drains_to is DrainsTo(t.drains_to)
    flows = {t.name: t.blood_flow.to("L/h").magnitude for t in b.tissues if t.blood_flow}
    co = phys.cardiac_output().to("L/h").magnitude
    assert co == pytest.approx(sum(flows.values()), rel=1e-12)
    q_h = phys.hepatic_blood_flow().to("L/h").magnitude
    assert q_h == pytest.approx(flows["liver"] + flows["gut"], rel=1e-12)


@pytest.mark.parametrize(("cl_int", "fu", "bp"), [(40.0, 0.3, 0.8), (500.0, 0.9, 0.6)])
def test_steady_state_clearance_on_reference_body(cl_int: float, fu: float, bp: float) -> None:
    phys = physiology_from_reference(ref("female", 62), q(GFR, "L/h"))
    d = drug(cl_int=cl_int, fu=fu, bp=bp)
    sys = engine._build(build_model(phys, d))
    k = sys.k[:-1, :-1]
    r = np.zeros(k.shape[0])
    rate = 10.0
    r[sys.idx[VENOUS]] = rate
    c_art = np.linalg.solve(k, -r)[sys.idx[ARTERIAL]] / sys.volumes[sys.idx[ARTERIAL]]
    fu_b = unbound_fraction_in_blood(d.fu, d.blood_plasma_ratio).magnitude
    cl_h = (
        well_stirred_hepatic_clearance(
            phys.hepatic_blood_flow(), q(fu_b, "dimensionless"), d.hepatic_intrinsic_clearance
        )
        .to("L/h")
        .magnitude
    )
    q_k = phys.tissue("kidney").flow().to("L/h").magnitude
    x = fu * GFR / bp
    assert rate / c_art == pytest.approx(cl_h + q_k * x / (q_k + x), rel=1e-9)


def test_mixed_regimen_balances_mass_and_matches_exact() -> None:
    phys = physiology_from_reference(ref("male", 75), q(GFR, "L/h"))
    d = drug()
    oral = OralAbsorption(ka=q(1.1, "1/h"), fa=q(0.8, "dimensionless"), fg=q(0.6, "dimensionless"))
    model = build_model(phys, d, oral)
    reg = Regimen(
        doses=(
            iv_bolus(q(0, "h"), q(100, "mg")),
            oral_dose(q(12, "h"), q(200, "mg"), oral),
            oral_dose(q(24, "h"), q(200, "mg"), oral),
        )
    )
    t = quantity_array(np.linspace(0.0, 72.0, 145), "h")
    num = simulate(model, reg, t, SOLVER)
    ref_res = simulate_reference(model, reg, t)
    assert num.max_mass_balance_error.magnitude <= 1e-6
    for name in (VENOUS, "liver", "adipose", "gut"):
        a = num.concentrations[name].to("mg/L").magnitude
        b = ref_res.concentrations[name].to("mg/L").magnitude
        assert np.max(np.abs(a - b)) <= 1e-5 * np.max(np.abs(b)), name
