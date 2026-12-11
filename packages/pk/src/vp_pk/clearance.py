"""Organ clearance relationships (SPEC §7.3).

Well-stirred liver model. Rowland M, Benet LZ, Graham GG. Clearance concepts in
pharmacokinetics. J Pharmacokinet Biopharm 1973;1(2):123-136. doi:10.1007/BF01059626.
Citation to be checked against the primary text (MODEL_ASSUMPTIONS.md A-0015).

    CL_H = Q_H · fu_b · CL_int / (Q_H + fu_b · CL_int)        (blood clearance)
    E_H  = fu_b · CL_int / (Q_H + fu_b · CL_int)
    F_H  = 1 - E_H = Q_H / (Q_H + fu_b · CL_int)
    fu_b = fu / B:P

Units: Q_H and CL_int are volumetric flows (any unit, converted to L/h); fu_b dimensionless.
CL_int is the UNBOUND intrinsic clearance of the whole liver.
Validity: Q_H > 0, CL_int >= 0, 0 < fu_b. Note fu_b can exceed 1 when B:P < fu (drug
excluded from red cells); it is not clamped. The model assumes instantaneous mixing in the
liver and perfusion-limited distribution; it is the steady-state reduction of the PBPK liver
term in vp_pk.pbpk, which the tests check exactly.
"""

import pint

from vp_units import Dimension, check_quantity, quantity


def _inputs(
    q_h: pint.Quantity, fu_b: pint.Quantity, cl_int: pint.Quantity
) -> tuple[float, float, float]:
    q = float(check_quantity(q_h, Dimension.VOLUMETRIC_FLOW).to("L/h").magnitude)
    f = float(check_quantity(fu_b, Dimension.DIMENSIONLESS).to("dimensionless").magnitude)
    c = float(check_quantity(cl_int, Dimension.VOLUMETRIC_FLOW).to("L/h").magnitude)
    if q <= 0:
        raise ValueError(f"hepatic blood flow must be > 0, got {q_h}")
    if f <= 0:
        raise ValueError(f"fu_b must be > 0, got {fu_b}")
    if c < 0:
        raise ValueError(f"CL_int must be >= 0, got {cl_int}")
    return q, f, c


def well_stirred_hepatic_clearance(
    q_h: pint.Quantity, fu_b: pint.Quantity, cl_int: pint.Quantity
) -> pint.Quantity:
    """CL_H = Q_H · fu_b · CL_int / (Q_H + fu_b · CL_int), blood clearance in L/h."""
    q, f, c = _inputs(q_h, fu_b, cl_int)
    return quantity(q * f * c / (q + f * c), "L/h", Dimension.VOLUMETRIC_FLOW)


def hepatic_availability(
    q_h: pint.Quantity, fu_b: pint.Quantity, cl_int: pint.Quantity
) -> pint.Quantity:
    """F_H = 1 - E_H = Q_H / (Q_H + fu_b · CL_int)."""
    q, f, c = _inputs(q_h, fu_b, cl_int)
    return quantity(q / (q + f * c), "dimensionless", Dimension.DIMENSIONLESS)


def unbound_fraction_in_blood(
    fu: pint.Quantity, blood_plasma_ratio: pint.Quantity
) -> pint.Quantity:
    """fu_b = fu / B:P."""
    f = float(check_quantity(fu, Dimension.DIMENSIONLESS).to("dimensionless").magnitude)
    bp = float(
        check_quantity(blood_plasma_ratio, Dimension.DIMENSIONLESS).to("dimensionless").magnitude
    )
    if not 0 < f <= 1:
        raise ValueError(f"fu must be within (0, 1], got {fu}")
    if bp <= 0:
        raise ValueError(f"blood:plasma ratio must be > 0, got {blood_plasma_ratio}")
    return quantity(f / bp, "dimensionless", Dimension.DIMENSIONLESS)


def intrinsic_clearance_cv(
    clearance_cv: pint.Quantity, q_h: pint.Quantity, fu_b: pint.Quantity, cl_int: pint.Quantity
) -> pint.Quantity:
    """Between-person CV of CL_int that gives an observed CV of hepatic clearance.

    From the well-stirred model above (no extra source): the sensitivity of CL_H to CL_int is

        d ln CL_H / d ln CL_int = Q_H / (Q_H + fu_b · CL_int) = 1 - E_H = F_H

    so, to first order, CV(CL_H) = F_H · CV(CL_int), and CV(CL_int) = CV(CL_H) / F_H.
    Assumption (MODEL_ASSUMPTIONS A-0027): all between-person spread in clearance is put on
    CL_int; Q_H and fu are held at their reference values. First-order only: callers should
    report the CV their samples actually reach. Validity: CV(CL_H) > 0; F_H > 0.
    """
    cv = float(check_quantity(clearance_cv, Dimension.DIMENSIONLESS).to("").magnitude)
    if cv <= 0:
        raise ValueError(f"clearance CV must be > 0, got {clearance_cv}")
    f_h = float(hepatic_availability(q_h, fu_b, cl_int).to("").magnitude)
    return quantity(cv / f_h, "dimensionless", Dimension.DIMENSIONLESS)
