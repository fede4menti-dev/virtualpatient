"""Whole-body perfusion-limited PBPK assembly (SPEC §8.1).

Covers: REQ-040, REQ-012, REQ-013

Every number here is arbitrary, chosen only to exercise the mathematics; none is a
physiological or drug value. The checks are exact identities of the model:
* steady state reduces to the well-stirred liver and to the renal clearance expression;
* oral AUC / IV AUC = F_a · F_g · F_h exactly (linear system, integrated to infinity);
* with no elimination, drug distributes so that every tissue satisfies C_T · B:P / Kp_T = C_blood;
* mass balance on random bodies and regimens, and agreement with the exact solution.
"""

import numpy as np
import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from vp_audit import SolverMethod, SolverSettings
from vp_pk import Regimen, engine, simulate, simulate_reference
from vp_pk.clearance import (
    hepatic_availability,
    unbound_fraction_in_blood,
    well_stirred_hepatic_clearance,
)
from vp_pk.pbpk import (
    ARTERIAL,
    GUT_LUMEN,
    VENOUS,
    DrainsTo,
    DrugDisposition,
    OralAbsorption,
    Physiology,
    RenalHandling,
    TissuePhysiology,
    build_model,
    iv_bolus,
    iv_infusion,
    oral_dose,
    unbound_venous_plasma,
    venous_plasma,
)
from vp_units import quantity, quantity_array

V, L = DrainsTo.VENOUS, DrainsTo.LIVER
SOLVER = SolverSettings(method=SolverMethod.LSODA, rtol=1e-8, atol=1e-10, solver_units="mg_L_h")


def q(v: float, u: str):  # type: ignore[no-untyped-def]
    return quantity(v, u)


def tissue(name: str, vol: float, flow: float | None, to: DrainsTo = V) -> TissuePhysiology:
    return TissuePhysiology(
        name=name,
        volume=q(vol, "L"),
        blood_flow=None if flow is None else q(flow, "L/h"),
        drains_to=to,
    )


def body(gfr: float = 6.0) -> Physiology:
    return Physiology(
        arterial_volume=q(1.5, "L"),
        venous_volume=q(3.5, "L"),
        gfr=q(gfr, "L/h"),
        tissues=(
            tissue("lung", 1.2, None),
            tissue("liver", 1.8, 20.0),
            tissue("gut", 1.1, 60.0, L),
            tissue("spleen", 0.2, 8.0, L),
            tissue("kidney", 0.3, 70.0),
            tissue("muscle", 30.0, 60.0),
            tissue("adipose", 15.0, 18.0),
        ),
    )


KP = {
    "lung": 1.5,
    "liver": 4.0,
    "gut": 3.0,
    "spleen": 2.0,
    "kidney": 3.5,
    "muscle": 1.2,
    "adipose": 8.0,
}


def drug(
    *,
    cl_int: float = 40.0,
    fu: float = 0.3,
    bp: float = 0.8,
    sec: float = 0.0,
    reab: float = 0.0,
    kp: dict[str, float] | None = None,
) -> DrugDisposition:
    return DrugDisposition(
        fu=q(fu, "dimensionless"),
        blood_plasma_ratio=q(bp, "dimensionless"),
        kp={k: q(v, "dimensionless") for k, v in (kp or KP).items()},
        hepatic_intrinsic_clearance=q(cl_int, "L/h"),
        renal=RenalHandling(
            secretion_clearance=q(sec, "L/h"), fraction_reabsorbed=q(reab, "dimensionless")
        ),
    )


ORAL = OralAbsorption(ka=q(1.3, "1/h"), fa=q(0.85, "dimensionless"), fg=q(0.7, "dimensionless"))


def _sub(phys: Physiology, d: DrugDisposition, oral: OralAbsorption | None = None):  # type: ignore[no-untyped-def]
    sys = engine._build(build_model(phys, d, oral))
    return sys, sys.k[:-1, :-1]  # drop the 'eliminated' state


def steady_state(phys: Physiology, d: DrugDisposition, rate: float) -> dict[str, float]:
    """Exact steady-state concentrations (mg/L) under a constant venous infusion (mg/h)."""
    sys, k = _sub(phys, d)
    r = np.zeros(k.shape[0])
    r[sys.idx[VENOUS]] = rate
    amounts = np.linalg.solve(k, -r)
    return {name: amounts[sys.idx[name]] / sys.volumes[sys.idx[name]] for name in sys.comp_names}


def auc_venous(
    phys: Physiology, d: DrugDisposition, oral: OralAbsorption | None, y0_state: str, amt: float
) -> float:
    """Exact AUC(0, inf) of venous blood (mg·h/L) for an initial amount in one state."""
    sys, k = _sub(phys, d, oral)
    y0 = np.zeros(k.shape[0])
    y0[sys.idx[y0_state]] = amt
    integral = np.linalg.solve(k, -y0)
    return float(integral[sys.idx[VENOUS]] / sys.volumes[sys.idx[VENOUS]])


# ---------------- reductions to closed forms ----------------


@pytest.mark.parametrize(
    ("cl_int", "fu", "bp"), [(40.0, 0.3, 0.8), (5.0, 0.05, 1.6), (300.0, 0.9, 0.6)]
)
def test_steady_state_liver_is_well_stirred(cl_int: float, fu: float, bp: float) -> None:
    phys, d = body(gfr=0.0), drug(cl_int=cl_int, fu=fu, bp=bp)
    rate = 10.0
    css = steady_state(phys, d, rate)
    # Non-eliminating portal tissues return arterial concentration to the liver at steady
    # state, so the liver sees C_A and the whole-body blood clearance is CL_H (well-stirred).
    fu_b = unbound_fraction_in_blood(d.fu, d.blood_plasma_ratio)
    expected = well_stirred_hepatic_clearance(
        phys.hepatic_blood_flow(), fu_b, d.hepatic_intrinsic_clearance
    )
    assert rate / css[ARTERIAL] == pytest.approx(expected.to("L/h").magnitude, rel=1e-10)


def test_steady_state_renal_clearance() -> None:
    fu, bp, gfr, sec, reab = 0.4, 1.1, 7.0, 3.0, 0.25
    phys, d = body(gfr=gfr), drug(cl_int=0.0, fu=fu, bp=bp, sec=sec, reab=reab)
    css = steady_state(phys, d, 5.0)
    x = (fu * gfr + sec) * (1 - reab) / bp  # blood-basis 'intrinsic' renal clearance
    q_k = 70.0
    assert 5.0 / css[ARTERIAL] == pytest.approx(q_k * x / (q_k + x), rel=1e-10)


@pytest.mark.parametrize(
    ("fa", "fg", "cl_int"), [(0.85, 0.7, 40.0), (1.0, 1.0, 0.5), (0.3, 0.2, 400.0)]
)
def test_oral_bioavailability_is_fa_fg_fh(fa: float, fg: float, cl_int: float) -> None:
    phys, d = body(), drug(cl_int=cl_int)
    oral = OralAbsorption(ka=q(0.9, "1/h"), fa=q(fa, "dimensionless"), fg=q(fg, "dimensionless"))
    dose = 100.0
    auc_iv = auc_venous(phys, d, oral, VENOUS, dose)
    auc_po = auc_venous(phys, d, oral, GUT_LUMEN, dose * fa)  # F_a applied at dose time
    fu_b = unbound_fraction_in_blood(d.fu, d.blood_plasma_ratio)
    f_h = hepatic_availability(phys.hepatic_blood_flow(), fu_b, d.hepatic_intrinsic_clearance)
    assert auc_po / auc_iv == pytest.approx(fa * fg * f_h.magnitude, rel=1e-10)


def test_no_elimination_reaches_partition_equilibrium() -> None:
    phys, d = body(gfr=0.0), drug(cl_int=0.0)
    model = build_model(phys, d)
    dose = 50.0
    t = quantity_array(np.array([0.0, 2000.0]), "h")
    res = simulate_reference(model, Regimen(doses=(iv_bolus(q(0, "h"), q(dose, "mg")),)), t)
    bp = 0.8
    v_eff = 1.5 + 3.5 + sum(t_.volume.to("L").magnitude * KP[t_.name] / bp for t_ in phys.tissues)
    c_blood = dose / v_eff
    assert res.concentrations[VENOUS].to("mg/L").magnitude[-1] == pytest.approx(c_blood, rel=1e-8)
    for t_ in phys.tissues:
        c_t = res.concentrations[t_.name].to("mg/L").magnitude[-1]
        assert c_t * bp / KP[t_.name] == pytest.approx(c_blood, rel=1e-8), t_.name
    assert res.eliminated.to("mg").magnitude[-1] == pytest.approx(0.0, abs=1e-9)


def test_anuria_removes_renal_elimination_only() -> None:
    phys = body(gfr=0.0)
    d = drug(cl_int=0.0, sec=0.0)
    _, k = _sub(phys, d)
    # No exit from the body at all: every column of the rate matrix sums to zero.
    assert np.allclose(k.sum(axis=0), 0.0, atol=1e-12)


# ---------------- simulation: numerics on the whole body ----------------


def test_iv_and_oral_simulation_match_exact_and_conserve_mass() -> None:
    phys, d = body(), drug(sec=1.0, reab=0.1)
    model = build_model(phys, d, ORAL)
    reg = Regimen(
        doses=(
            iv_bolus(q(0, "h"), q(10, "mg")),
            oral_dose(q(6, "h"), q(200, "mg"), ORAL),
            iv_infusion(q(12, "h"), q(2, "h"), q(30, "mg")),
            oral_dose(q(24, "h"), q(200, "mg"), ORAL),
        )
    )
    t = quantity_array(np.linspace(0, 72, 145), "h")
    num = simulate(model, reg, t, SOLVER)
    ref = simulate_reference(model, reg, t)
    scale = ref.dosed.to("mg").magnitude.max()
    for name, amt in ref.amounts.items():
        diff = np.abs(num.amounts[name].to("mg").magnitude - amt.to("mg").magnitude)
        assert diff.max() / scale <= 1e-6, name
    assert num.max_mass_balance_error.magnitude <= 1e-6
    assert num.unabsorbed.to("mg").magnitude[-1] == pytest.approx(2 * 200 * (1 - 0.85))
    cp = venous_plasma(num, d).to("mg/L").magnitude
    cu = unbound_venous_plasma(num, d).to("mg/L").magnitude
    assert np.allclose(cp, num.concentrations[VENOUS].to("mg/L").magnitude / 0.8)
    assert np.allclose(cu, cp * 0.3)


@st.composite
def random_body(draw: st.DrawFn) -> tuple[Physiology, DrugDisposition]:
    vol, flow, kp = st.floats(0.05, 40), st.floats(0.5, 120), st.floats(0.05, 50)
    extra = draw(
        st.lists(
            st.sampled_from(["muscle", "adipose", "skin", "bone", "brain", "heart"]),
            unique=True,
            max_size=6,
        )
    )
    tissues = [
        tissue("lung", draw(vol), None),
        tissue("liver", draw(vol), draw(flow)),
        tissue("gut", draw(vol), draw(flow), L),
        tissue("kidney", draw(vol), draw(flow)),
        *(tissue(nm, draw(vol), draw(flow)) for nm in extra),
    ]
    phys = Physiology(
        arterial_volume=q(draw(st.floats(0.2, 3)), "L"),
        venous_volume=q(draw(st.floats(0.5, 6)), "L"),
        gfr=q(draw(st.floats(0, 10)), "L/h"),
        tissues=tuple(tissues),
    )
    d = drug(
        cl_int=draw(st.floats(0, 500)),
        fu=draw(st.floats(0.01, 1)),
        bp=draw(st.floats(0.5, 2)),
        sec=draw(st.floats(0, 20)),
        reab=draw(st.floats(0, 0.99)),
        kp={t.name: draw(kp) for t in tissues},
    )
    return phys, d


@settings(max_examples=25, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(bd=random_body(), t_oral=st.floats(0, 24), dose=st.floats(1, 1000))
def test_random_bodies_conserve_mass_and_match_exact(
    bd: tuple[Physiology, DrugDisposition], t_oral: float, dose: float
) -> None:
    phys, d = bd
    model = build_model(phys, d, ORAL)
    reg = Regimen(
        doses=(iv_bolus(q(0, "h"), q(dose, "mg")), oral_dose(q(t_oral, "h"), q(dose, "mg"), ORAL))
    )
    t = quantity_array(np.linspace(0, 48, 97), "h")
    num = simulate(model, reg, t, SOLVER)  # raises MassBalanceError on violation
    ref = simulate_reference(model, reg, t)
    scale = ref.dosed.to("mg").magnitude.max()
    for name, amt in ref.amounts.items():
        diff = np.abs(num.amounts[name].to("mg").magnitude - amt.to("mg").magnitude)
        assert diff.max() / scale <= 1e-6, name


# ---------------- input validation (no silent defaults) ----------------


def test_lung_required() -> None:
    with pytest.raises(ValueError, match="lung is required"):
        Physiology(
            arterial_volume=q(1, "L"),
            venous_volume=q(1, "L"),
            gfr=q(0, "L/h"),
            tissues=(tissue("muscle", 1, 1),),
        )


def test_lung_flow_must_not_be_given() -> None:
    with pytest.raises(ValueError, match="derived cardiac output"):
        tissue("lung", 1, 5.0)


def test_portal_tissue_needs_a_liver() -> None:
    with pytest.raises(ValueError, match="no liver"):
        Physiology(
            arterial_volume=q(1, "L"),
            venous_volume=q(1, "L"),
            gfr=q(0, "L/h"),
            tissues=(tissue("lung", 1, None), tissue("gut", 1, 5.0, L)),
        )


def test_kp_must_cover_exactly_the_tissues() -> None:
    kp = dict(KP)
    del kp["adipose"]
    with pytest.raises(ValueError, match=r"missing \['adipose'\]"):
        build_model(body(), drug(kp=kp))
    with pytest.raises(ValueError, match=r"extra \['bone'\]"):
        build_model(body(), drug(kp={**KP, "bone": 1.0}))


def test_renal_elimination_without_kidney_rejected() -> None:
    phys = Physiology(
        arterial_volume=q(1, "L"),
        venous_volume=q(1, "L"),
        gfr=q(6, "L/h"),
        tissues=(tissue("lung", 1, None), tissue("muscle", 10, 50.0)),
    )
    with pytest.raises(ValueError, match="no kidney"):
        build_model(phys, drug(kp={"lung": 1.0, "muscle": 1.0}))


def test_oral_needs_gut_draining_to_liver() -> None:
    phys = Physiology(
        arterial_volume=q(1, "L"),
        venous_volume=q(1, "L"),
        gfr=q(0, "L/h"),
        tissues=(tissue("lung", 1, None), tissue("liver", 1, 10.0), tissue("gut", 1, 10.0, V)),
    )
    with pytest.raises(ValueError, match="first pass"):
        build_model(phys, drug(kp={"lung": 1.0, "liver": 1.0, "gut": 1.0}), ORAL)


@pytest.mark.parametrize("bad", [0.0, 1.2])
def test_fu_out_of_range_rejected(bad: float) -> None:
    with pytest.raises(ValueError, match="fu"):
        drug(fu=bad)


def test_reabsorption_of_one_rejected() -> None:
    with pytest.raises(ValueError, match=r"< 1"):
        drug(reab=1.0)


def test_wrong_units_rejected() -> None:
    with pytest.raises(Exception, match=r"dimension|Dimension"):
        TissuePhysiology(name="muscle", volume=q(1, "kg"), blood_flow=q(1, "L/h"), drains_to=V)


def test_reserved_names_rejected() -> None:
    with pytest.raises(ValueError, match="reserved"):
        tissue("venous_blood", 1, 1.0)


def test_well_stirred_limits() -> None:
    qh, fub = q(90, "L/h"), q(0.5, "dimensionless")
    assert well_stirred_hepatic_clearance(qh, fub, q(0, "L/h")).magnitude == 0
    # Very high CL_int: clearance approaches hepatic blood flow, never exceeds it.
    high = well_stirred_hepatic_clearance(qh, fub, q(1e9, "L/h")).to("L/h").magnitude
    assert 89.99 < high < 90
    with pytest.raises(ValueError, match="hepatic blood flow"):
        well_stirred_hepatic_clearance(q(0, "L/h"), fub, q(1, "L/h"))
