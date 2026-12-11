"""Dynamic enzyme interactions coupled to the PBPK engine, against closed forms and the
static model. Arbitrary test values, not drug parameters.

Covers: REQ-042, REQ-033
"""

import math

import numpy as np
import pytest

from vp_audit import SolverMethod, SolverSettings
from vp_ddi import (
    Enzyme,
    Exposure,
    Perpetration,
    enzyme_activity,
    hepatic_modulation,
    liver_unbound,
)
from vp_ddi.mechanisms import (
    TdiParameters,
    enzyme_time_course,
    induction_fold,
    reversible_fraction,
    static_auc_ratio,
    tdi_fraction,
)
from vp_pk import Regimen, simulate
from vp_pk.clearance import unbound_fraction_in_blood, well_stirred_hepatic_clearance
from vp_pk.pbpk import (
    DrainsTo,
    DrugDisposition,
    OralAbsorption,
    Physiology,
    RenalHandling,
    TissuePhysiology,
    build_model,
    iv_bolus,
    oral_dose,
    venous_plasma,
)
from vp_units import quantity, quantity_array

TURN = SolverSettings(method=SolverMethod.LSODA, rtol=1e-10, atol=1e-12, solver_units="h")
PK = SolverSettings(method=SolverMethod.LSODA, rtol=1e-9, atol=1e-12, solver_units="mg_L_h")
CYP = Enzyme(name="CYPX", kdeg=quantity(0.05, "1/h"))
DL = "dimensionless"


def mgl(v: float) -> object:
    return quantity(v, "mg/L")


def constant(c: float, end: float) -> Exposure:
    return Exposure(
        times=quantity_array(np.array([0, end]), "h"),
        unbound=quantity_array(np.array([c, c]), "mg/L"),
    )


def tabulated(t: "np.ndarray", c: "np.ndarray") -> Exposure:
    return Exposure(times=quantity_array(t, "h"), unbound=quantity_array(c, "mg/L"))


ALL = Perpetration(
    enzyme="CYPX",
    ki=mgl(0.5),
    kinact=quantity(2, "1/h"),
    ki_inact=mgl(1),
    emax=quantity(3, DL),
    ec50=mgl(0.25),
)


def mags(x: object) -> "np.ndarray":
    return np.asarray(x.to("").magnitude)  # type: ignore[attr-defined]


# ---------------- enzyme turnover ----------------


def test_constant_exposure_matches_the_closed_form() -> None:
    """dE/dt = kdeg·C - (kdeg + λ)·E  =>  E = Ess + (1 - Ess)·exp(-(kdeg + λ)·t)."""
    i = 0.5
    grid = np.linspace(0, 48, 481)
    act = enzyme_activity(CYP, [(constant(i, 48), ALL)], quantity_array(grid, "h"), TURN)
    lam = 2 * i / (1 + i)
    c = 1 + 3 * i / (0.25 + i)
    ess = 0.05 * c / (0.05 + lam)
    e = ess + (1 - ess) * np.exp(-(0.05 + lam) * grid)
    np.testing.assert_allclose(mags(act.amount), e, rtol=1e-7)
    np.testing.assert_allclose(mags(act.reversible), 1 / (1 + i / 0.5), rtol=1e-12)
    np.testing.assert_allclose(mags(act.activity), e / (1 + i / 0.5), rtol=1e-7)


def test_steady_state_equals_the_static_model_factors() -> None:
    """a_ss = A · B · C with d = 1 (vp_ddi.mechanisms, ICH M12 Table 3)."""
    i = mgl(0.3)
    grid = np.linspace(0, 400, 401)
    act = enzyme_activity(CYP, [(constant(0.3, 400), ALL)], quantity_array(grid, "h"), TURN)
    a = mags(reversible_fraction(i, ALL.ki))  # type: ignore[arg-type]
    b = mags(tdi_fraction(i, ALL.kinact, ALL.ki_inact, CYP.kdeg))  # type: ignore[arg-type]
    c = mags(induction_fold(i, ALL.emax, ALL.ec50, quantity(1, DL)))  # type: ignore[arg-type]
    assert mags(act.activity)[-1] == pytest.approx(float(a * b * c), rel=1e-8)


def test_inactivation_only_agrees_with_the_existing_time_course() -> None:
    """Same TDI equation, solved by vp_ddi.mechanisms.enzyme_time_course with a callable."""
    grid = np.linspace(0, 72, 7201)
    conc = 2 * np.exp(-0.2 * grid)
    tdi = Perpetration(enzyme="CYPX", kinact=quantity(1.5, "1/h"), ki_inact=mgl(0.7))
    act = enzyme_activity(CYP, [(tabulated(grid, conc), tdi)], quantity_array(grid, "h"), TURN)
    ref = enzyme_time_course(
        quantity_array(grid, "h"),
        lambda t: mgl(2 * math.exp(-0.2 * float(t.to("h").magnitude))),  # type: ignore[arg-type,return-value]
        TdiParameters(kinact=quantity(1.5, "1/h"), ki_inact=mgl(0.7), kdeg=CYP.kdeg),
        TURN,
    )
    np.testing.assert_allclose(mags(act.amount), mags(ref), rtol=1e-6)


def test_competing_reversible_inhibitors_add_their_ratios() -> None:
    grid = np.linspace(0, 10, 11)
    p1 = Perpetration(enzyme="CYPX", ki=mgl(0.5))
    p2 = Perpetration(enzyme="CYPX", ki=mgl(2.0))
    act = enzyme_activity(
        CYP, [(constant(1, 10), p1), (constant(1, 10), p2)], quantity_array(grid, "h"), TURN
    )
    np.testing.assert_allclose(mags(act.activity), 1 / (1 + 1 / 0.5 + 1 / 2.0), rtol=1e-12)
    np.testing.assert_allclose(mags(act.amount), 1, rtol=0, atol=0)


def test_no_exposure_means_baseline_enzyme() -> None:
    grid = np.linspace(0, 100, 101)
    act = enzyme_activity(CYP, [(constant(0, 100), ALL)], quantity_array(grid, "h"), TURN)
    np.testing.assert_allclose(mags(act.activity), 1, atol=1e-10)


# ---------------- coupling to the PBPK engine ----------------


def tissue(
    name: str, vol: float, flow: float | None, to: DrainsTo = DrainsTo.VENOUS
) -> TissuePhysiology:
    return TissuePhysiology(
        name=name,
        volume=quantity(vol, "L"),
        blood_flow=None if flow is None else quantity(flow, "L/h"),
        drains_to=to,
    )


BODY = Physiology(
    arterial_volume=quantity(1.5, "L"),
    venous_volume=quantity(3.5, "L"),
    gfr=quantity(0, "L/h"),
    tissues=(
        tissue("lung", 1.2, None),
        tissue("liver", 1.8, 20.0),
        tissue("gut", 1.1, 60.0, DrainsTo.LIVER),
        tissue("kidney", 0.3, 70.0),
        tissue("muscle", 30.0, 60.0),
        tissue("adipose", 15.0, 18.0),
    ),
)
KP = {"lung": 1.5, "liver": 3.0, "gut": 2.0, "kidney": 2.5, "muscle": 0.8, "adipose": 1.0}
VICTIM = DrugDisposition(
    fu=quantity(0.3, DL),
    blood_plasma_ratio=quantity(0.8, DL),
    kp={k: quantity(v, DL) for k, v in KP.items()},
    hepatic_intrinsic_clearance=quantity(40, "L/h"),
    renal=RenalHandling(
        secretion_clearance=quantity(0, "L/h"), fraction_reabsorbed=quantity(0, DL)
    ),
)
ORAL_NO_GUT = OralAbsorption(ka=quantity(1.2, "1/h"), fa=quantity(0.9, DL), fg=quantity(1, DL))
FM = 0.8
T_DOSE, T_END = 150.0, 350.0
# Log-spaced points just after the dose resolve the IV bolus spike in venous blood, which a
# uniform grid under-samples (A-0028); the trapezoid AUC is otherwise biased by about 1e-3.
GRID = np.unique(
    np.concatenate(
        [
            np.linspace(0, T_DOSE, 151),
            T_DOSE + np.geomspace(1e-5, 1, 400),
            T_DOSE + np.linspace(0, T_END - T_DOSE, 20001),
        ]
    )
)


def victim_auc(*, oral: bool, act: object | None) -> float:
    model = build_model(BODY, VICTIM, ORAL_NO_GUT if oral else None)
    dose = (
        oral_dose(quantity(T_DOSE, "h"), quantity(10, "mg"), ORAL_NO_GUT)
        if oral
        else iv_bolus(quantity(T_DOSE, "h"), quantity(10, "mg"))
    )
    mod = None if act is None else hepatic_modulation([act], {"CYPX": quantity(FM, DL)})  # type: ignore[list-item]
    res = simulate(model, Regimen(doses=(dose,)), quantity_array(GRID, "h"), PK, modulation=mod)
    c = venous_plasma(res, VICTIM).to("mg/L").magnitude
    keep = GRID >= T_DOSE
    return float(np.trapezoid(c[keep], GRID[keep]))


@pytest.fixture(scope="module")
def steady_activity() -> object:
    return enzyme_activity(CYP, [(constant(0.3, T_END), ALL)], quantity_array(GRID, "h"), TURN)


@pytest.fixture(scope="module")
def baseline_auc() -> dict[bool, float]:
    return {oral: victim_auc(oral=oral, act=None) for oral in (True, False)}


def test_oral_victim_reproduces_the_static_auc_ratio(
    steady_activity: object, baseline_auc: dict[bool, float]
) -> None:
    """Oral, no gut-wall loss, hepatic elimination only: AUCR = 1 / (fm·a + 1 - fm) exactly."""
    a = float(mags(steady_activity.activity)[-1])  # type: ignore[attr-defined]
    expected = mags(
        static_auc_ratio(
            fm=quantity(FM, DL), fg=quantity(1, DL), hepatic=quantity(a, DL), gut=quantity(1, DL)
        )
    )
    got = victim_auc(oral=True, act=steady_activity) / baseline_auc[True]
    assert got == pytest.approx(float(expected), rel=1e-4)


def test_iv_victim_follows_the_well_stirred_clearance(
    steady_activity: object, baseline_auc: dict[bool, float]
) -> None:
    """IV: AUC = Dose / CL; the ratio is CL_H(CL_int) / CL_H(CL_int · (fm·a + 1 - fm))."""
    a = float(mags(steady_activity.activity)[-1])  # type: ignore[attr-defined]
    q_h = quantity(20 + 60, "L/h")
    fub = unbound_fraction_in_blood(VICTIM.fu, VICTIM.blood_plasma_ratio)
    cl0 = well_stirred_hepatic_clearance(q_h, fub, quantity(40, "L/h"))
    cl1 = well_stirred_hepatic_clearance(q_h, fub, quantity(40 * (FM * a + 1 - FM), "L/h"))
    got = victim_auc(oral=False, act=steady_activity) / baseline_auc[False]
    assert got == pytest.approx(float((cl0 / cl1).to("").magnitude), rel=1e-4)


def test_dynamic_ratio_lies_between_the_static_ratios_at_lowest_and_highest_exposure(
    baseline_auc: dict[bool, float],
) -> None:
    """With an exposure that falls over the victim's time course, the dynamic AUCR is
    bounded by the static AUCR at the exposure's minimum and maximum (reversible only, so
    activity responds instantly)."""
    c = 0.6 * np.exp(-0.03 * np.clip(GRID - T_DOSE, 0, None))
    rev = Perpetration(enzyme="CYPX", ki=mgl(0.2))
    act = enzyme_activity(CYP, [(tabulated(GRID, c), rev)], quantity_array(GRID, "h"), TURN)
    got = victim_auc(oral=True, act=act) / baseline_auc[True]

    def static(i: float) -> float:
        a = 1 / (1 + i / 0.2)
        return 1 / (FM * a + 1 - FM)

    assert static(float(c[-1])) < got < static(float(c.max()))


def test_liver_unbound_is_fu_times_liver_concentration_over_kp() -> None:
    model = build_model(BODY, VICTIM)
    res = simulate(
        model,
        Regimen(doses=(iv_bolus(quantity(0, "h"), quantity(5, "mg")),)),
        quantity_array(np.linspace(0, 10, 11), "h"),
        PK,
    )
    exp = liver_unbound(res, VICTIM)
    want = res.concentrations["liver"].to("mg/L").magnitude * 0.3 / 3.0
    np.testing.assert_allclose(exp.unbound.to("mg/L").magnitude, want, rtol=1e-12)


# ---------------- refusals ----------------


@pytest.mark.parametrize(
    ("kwargs", "match"),
    [
        ({}, "at least one mechanism"),
        ({"kinact": quantity(1, "1/h")}, "both kinact and KI"),
        ({"emax": quantity(2, DL)}, "both Emax and EC50"),
        ({"ki": quantity(1, "umol/L")}, "molar"),
        ({"ki": mgl(0)}, "greater than zero"),
        ({"kinact": quantity(-1, "1/h"), "ki_inact": mgl(1)}, "negative"),
    ],
)
def test_bad_perpetration_is_refused(kwargs: dict[str, object], match: str) -> None:
    with pytest.raises(ValueError, match=match):
        Perpetration(enzyme="CYPX", **kwargs)  # type: ignore[arg-type]


def test_exposure_must_cover_the_run() -> None:
    with pytest.raises(ValueError, match="never extrapolates"):
        enzyme_activity(
            CYP, [(constant(1, 10), ALL)], quantity_array(np.linspace(0, 20, 3), "h"), TURN
        )


def test_perpetration_for_another_enzyme_is_refused() -> None:
    other = Perpetration(enzyme="CYPY", ki=mgl(1))
    with pytest.raises(ValueError, match="passed to enzyme"):
        enzyme_activity(
            CYP, [(constant(1, 10), other)], quantity_array(np.linspace(0, 10, 3), "h"), TURN
        )


@pytest.mark.parametrize(
    ("fm", "match"),
    [
        ({"CYPX": quantity(0.7, DL), "CYPY": quantity(0.2, DL)}, "no enzyme activity"),
        ({"CYPX": quantity(1.2, DL)}, "at most 1"),
        ({}, "at least one enzyme"),
    ],
)
def test_bad_fm_is_refused(fm: dict[str, object], match: str) -> None:
    act = enzyme_activity(
        CYP, [(constant(1, 10), ALL)], quantity_array(np.linspace(0, 10, 3), "h"), TURN
    )
    with pytest.raises(ValueError, match=match):
        hepatic_modulation([act], fm)  # type: ignore[arg-type]


def test_kdeg_must_be_positive() -> None:
    with pytest.raises(ValueError, match="greater than zero"):
        Enzyme(name="CYPX", kdeg=quantity(0, "1/h"))
