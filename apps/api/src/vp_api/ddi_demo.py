"""Interaction pre-check demo: POST /api/v1/demo/ddi/static (demo mode only).

Runs the mechanistic static model (vp_ddi.mechanisms; Fahmi et al. 2009, doi:10.1124/
dmd.108.026252) on numbers the user types. Every answer is grade D: the inputs are not from
the evidence base and no drug pair is validated. Each mechanism is optional, but at least one
must be given; a mechanism left out contributes a factor of exactly 1 and the response says so.

    AUCR = 1 / [ (A·B·C)_g · (1 - Fg) + Fg ]  ·  1 / [ (A·B·C)_h · fm + (1 - fm) ]
"""

from typing import Literal

import pint
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from vp_core import Grade, GradeReason
from vp_ddi.mechanisms import induction_fold, reversible_fraction, static_auc_ratio, tdi_fraction
from vp_units import Dimension, quantity
from vp_units.pydantic_types import Dimensionless, MassConcentration, MolarConcentration, Rate

Concentration = MolarConcentration | MassConcentration


class Reversible(BaseModel):
    model_config = ConfigDict(extra="forbid")
    ki: Concentration


class TimeDependent(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kinact: Rate
    ki: Concentration
    kdeg_liver: Rate
    kdeg_gut: Rate


class Induction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    emax: Dimensionless
    ec50: Concentration
    d: Dimensionless


class DdiRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    fm: Dimensionless
    fg: Dimensionless
    inhibitor_liver: Concentration
    """Unbound perpetrator concentration at the liver enzyme."""
    inhibitor_gut: Concentration
    """Unbound perpetrator concentration in the gut wall (0 if it does not reach it)."""
    reversible: Reversible | None = None
    time_dependent: TimeDependent | None = None
    induction: Induction | None = None


class Factor(BaseModel):
    mechanism: Literal["reversible", "time_dependent", "induction"]
    site: Literal["liver", "gut"]
    symbol: str
    # units-ok: dimensionless enzyme factor (1 = no effect) on the JSON wire
    value: float
    given: bool


class DdiResponse(BaseModel):
    # units-ok: dimensionless AUC ratio on the JSON wire
    auc_ratio: float
    summary: str
    factors: list[Factor]
    # units-ok: dimensionless combined factors on the JSON wire
    liver_product: float
    # units-ok: dimensionless combined factors on the JSON wire
    gut_product: float
    formula: str
    citation: str
    grade: Grade
    grade_reasons: list[GradeReason]


FORMULA = "AUCR = 1 / [ (A·B·C)gut · (1 - Fg) + Fg ] · 1 / [ (A·B·C)liver · fm + (1 - fm) ]"
CITATION = (
    "Fahmi OA et al. Drug Metab Dispos 2009;37:1658-1666, doi:10.1124/dmd.108.026252 "
    "(mechanistic static model, as used in FDA/ICH M12 guidance)"
)


def _m(q: pint.Quantity) -> float:  # units-ok: reads a dimensionless factor for the wire
    return float(q.to("dimensionless").magnitude)


def _site(req: DdiRequest, i_u: pint.Quantity, site: Literal["liver", "gut"]) -> list[Factor]:
    one = quantity(1, "dimensionless", Dimension.DIMENSIONLESS)
    a = reversible_fraction(i_u, req.reversible.ki) if req.reversible else one
    if req.time_dependent:
        t = req.time_dependent
        kdeg = t.kdeg_liver if site == "liver" else t.kdeg_gut
        b = tdi_fraction(i_u, t.kinact, t.ki, kdeg)
    else:
        b = one
    if req.induction:
        n = req.induction
        c = induction_fold(i_u, n.emax, n.ec50, n.d)
    else:
        c = one
    return [
        Factor(
            mechanism="reversible", site=site, symbol="A", value=_m(a), given=bool(req.reversible)
        ),
        Factor(
            mechanism="time_dependent",
            site=site,
            symbol="B",
            value=_m(b),
            given=bool(req.time_dependent),
        ),
        Factor(
            mechanism="induction", site=site, symbol="C", value=_m(c), given=bool(req.induction)
        ),
    ]


def router() -> APIRouter:
    r = APIRouter(prefix="/api/v1/demo/ddi", tags=["demo"])

    @r.post("/static")
    def static(req: DdiRequest) -> DdiResponse:
        if not (req.reversible or req.time_dependent or req.induction):
            raise HTTPException(
                422, "give at least one mechanism: reversible, time-dependent or induction"
            )
        try:
            liver = _site(req, req.inhibitor_liver, "liver")
            gut = _site(req, req.inhibitor_gut, "gut")
            prod_l = liver[0].value * liver[1].value * liver[2].value
            prod_g = gut[0].value * gut[1].value * gut[2].value
            d = "dimensionless"
            aucr = _m(
                static_auc_ratio(
                    fm=req.fm,
                    fg=req.fg,
                    hepatic=quantity(prod_l, d, Dimension.DIMENSIONLESS),
                    gut=quantity(prod_g, d, Dimension.DIMENSIONLESS),
                )
            )
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        direction = "rise" if aucr > 1 else "fall" if aucr < 1 else "stay the same"
        return DdiResponse(
            auc_ratio=aucr,
            summary=(
                f"The victim drug's AUC is predicted to {direction}: "
                f"ratio {aucr:.3g} (with / without the perpetrator)."
            ),
            factors=liver + gut,
            liver_product=prod_l,
            gut_product=prod_g,
            formula=FORMULA,
            citation=CITATION,
            grade=Grade.D,
            grade_reasons=[
                GradeReason(
                    code="DEMO_USER_PARAMETERS",
                    message="parameters typed by the user, not from the evidence base",
                ),
                GradeReason(
                    code="MODEL_NOT_VALIDATED", message="no validated drug pair is involved"
                ),
                GradeReason(
                    code="STATIC_MODEL_ONLY",
                    message="static cross-check: assumes constant inhibitor levels; the dynamic "
                    "PBPK answer is not part of this demo",
                ),
            ],
        )

    return r
