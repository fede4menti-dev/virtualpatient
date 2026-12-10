"""Whole-body perfusion-limited PBPK model (SPEC §8.1), assembled as a linear model.

Topology (blood flows in L/h; arrows are directional flows):

    venous_blood ──Q_co──▶ lung ──Q_co──▶ arterial_blood
    arterial_blood ──Q_T──▶ T            for every tissue T except the lung
    T ──Q_T──▶ venous_blood              tissues with drains_to = VENOUS (kidney, muscle, ...)
    T ──Q_T──▶ liver                     tissues with drains_to = LIVER (gut, spleen, pancreas)
    liver ──Q_ha + Σ Q_portal──▶ venous_blood

``blood_flow`` of the liver is the hepatic ARTERIAL flow Q_ha; the total hepatic blood flow
Q_H = Q_ha + Σ Q_portal is derived. Cardiac output Q_co = Σ Q_T over all tissues except the
lung is derived too, never an input, so the circuit always balances.

Equations (SPEC §8.1, perfusion-limited; C_T tissue concentration, C_A arterial blood
concentration, Kp_T tissue:plasma partition coefficient, B:P blood:plasma ratio):

    V_T · dC_T/dt = Q_T · (C_in - C_T · B:P / Kp_T)
    liver adds    - CL_int · fu · C_liver / Kp_liver          (CL_int: unbound intrinsic)
    kidney adds   - (fu · GFR + CL_sec) · (1 - F_reab) · C_kidney / Kp_kidney

At steady state the liver term reduces exactly to the well-stirred model
CL_H = Q_H · fu_b · CL_int / (Q_H + fu_b · CL_int), fu_b = fu / B:P (vp_pk.clearance; tested).

Renal handling follows SPEC §7.2 (CL_R = fu · GFR + CL_secretion - reabsorption) with
reabsorption expressed as a fraction F_reab of the filtered plus secreted load. That form is
an assumption recorded in MODEL_ASSUMPTIONS.md (A-0017) for expert review.

Oral (SPEC §7.3, F = F_a · F_g · F_h): a lumen depot absorbs first-order (ka) into the gut
tissue; F_a is booked as unabsorbed at dose time, (1 - F_g) is eliminated at the gut wall as
the drug is absorbed, and F_h arises from the liver itself. This is a first-order absorption
model, not the segmented ACAT-type model SPEC §7.3 asks for; that is still to build
(MODEL_ASSUMPTIONS.md A-0018).

No physiological or drug value lives here. Every volume, flow, Kp, fu, B:P, CL_int, GFR and
absorption parameter is passed in by the caller, who resolves it from the Evidence KB.
"""

from collections.abc import Iterable
from enum import StrEnum
from typing import Self

import pint
from pydantic import BaseModel, ConfigDict, Field, model_validator

from vp_patient.reference_body import ReferenceBody
from vp_pk.engine import SimulationResult
from vp_pk.model import NAME, Compartment, Depot, Flow, LinearPKModel
from vp_pk.regimen import Bolus, DepotDose, Infusion
from vp_units import Dimension, check_quantity, check_quantity_array, quantity

ARTERIAL = "arterial_blood"
VENOUS = "venous_blood"
LUNG = "lung"
LIVER = "liver"
GUT = "gut"
KIDNEY = "kidney"
GUT_LUMEN = "gut_lumen"
RESERVED = frozenset({ARTERIAL, VENOUS, GUT_LUMEN})


class DrainsTo(StrEnum):
    VENOUS = "venous"
    LIVER = "liver"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)


def _fraction(q: pint.Quantity, what: str, *, allow_zero: bool) -> float:
    f = float(check_quantity(q, Dimension.DIMENSIONLESS).to("dimensionless").magnitude)
    low_ok = f >= 0 if allow_zero else f > 0
    if not (low_ok and f <= 1):
        bound = "[0, 1]" if allow_zero else "(0, 1]"
        raise ValueError(f"{what} must be within {bound}, got {f}")
    return f


def _positive(q: pint.Quantity, dim: Dimension, what: str) -> pint.Quantity:
    q = check_quantity(q, dim)
    if q.magnitude <= 0:
        raise ValueError(f"{what} must be > 0, got {q}")
    return q


def _non_negative(q: pint.Quantity, dim: Dimension, what: str) -> pint.Quantity:
    q = check_quantity(q, dim)
    if q.magnitude < 0:
        raise ValueError(f"{what} must be >= 0, got {q}")
    return q


class TissuePhysiology(_Frozen):
    """One organ or tissue of the patient.

    For the liver, ``blood_flow`` is the hepatic ARTERIAL flow. The lung must have
    ``blood_flow=None``: its flow is the derived cardiac output, so a value would either be
    redundant or contradict the other flows.
    """

    name: str = Field(pattern=NAME)
    volume: pint.Quantity
    blood_flow: pint.Quantity | None
    drains_to: DrainsTo = Field(description="Where the tissue's venous blood goes")

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.name in RESERVED:
            raise ValueError(f"{self.name!r} is reserved for the blood pools and the oral depot")
        _positive(self.volume, Dimension.VOLUME, f"volume of {self.name}")
        if self.name == LUNG:
            if self.blood_flow is not None:
                raise ValueError("lung blood_flow must be None: it is the derived cardiac output")
            if self.drains_to is not DrainsTo.VENOUS:
                raise ValueError("the lung is modelled as draining to arterial blood; use VENOUS")
            return self
        if self.blood_flow is None:
            raise ValueError(f"blood flow of {self.name} is required")
        _non_negative(self.blood_flow, Dimension.VOLUMETRIC_FLOW, f"blood flow of {self.name}")
        if self.name == LIVER and self.drains_to is not DrainsTo.VENOUS:
            raise ValueError("the liver drains to venous blood")
        return self

    def flow(self) -> pint.Quantity:
        if self.blood_flow is None:
            raise ValueError(f"{self.name} has no blood flow of its own")
        return check_quantity(self.blood_flow.to("L/h"), Dimension.VOLUMETRIC_FLOW)


def _total(flows: Iterable[pint.Quantity]) -> pint.Quantity:
    total = quantity(0, "L/h", Dimension.VOLUMETRIC_FLOW)
    for f in flows:
        total = total + f
    return check_quantity(total, Dimension.VOLUMETRIC_FLOW)


class Physiology(_Frozen):
    """The patient's circulation. Must contain a lung; a liver if any tissue drains to it."""

    arterial_volume: pint.Quantity
    venous_volume: pint.Quantity
    tissues: tuple[TissuePhysiology, ...] = Field(min_length=1)
    gfr: pint.Quantity = Field(description="Glomerular filtration rate; 0 for anuria")

    @model_validator(mode="after")
    def _check(self) -> Self:
        _positive(self.arterial_volume, Dimension.VOLUME, "arterial blood volume")
        _positive(self.venous_volume, Dimension.VOLUME, "venous blood volume")
        _non_negative(self.gfr, Dimension.VOLUMETRIC_FLOW, "GFR")
        names = [t.name for t in self.tissues]
        if len(set(names)) != len(names):
            raise ValueError("tissue names must be unique")
        if LUNG not in names:
            raise ValueError("a lung is required: it closes the circulation")
        if len(names) == 1:
            raise ValueError("at least one tissue besides the lung is required")
        if any(t.drains_to is DrainsTo.LIVER for t in self.tissues) and LIVER not in names:
            raise ValueError("a tissue drains to the liver but there is no liver")
        if self.cardiac_output().magnitude <= 0:
            raise ValueError("cardiac output (sum of tissue blood flows) must be > 0")
        return self

    def tissue(self, name: str) -> TissuePhysiology:
        for t in self.tissues:
            if t.name == name:
                return t
        raise KeyError(name)

    def has(self, name: str) -> bool:
        return any(t.name == name for t in self.tissues)

    def cardiac_output(self) -> pint.Quantity:
        """Q_co = Σ Q_T over every tissue except the lung (derived)."""
        return _total(t.flow() for t in self.tissues if t.name != LUNG)

    def portal_flow(self) -> pint.Quantity:
        """Σ Q_T over tissues draining to the liver (gut, spleen, pancreas)."""
        return _total(t.flow() for t in self.tissues if t.drains_to is DrainsTo.LIVER)

    def hepatic_blood_flow(self) -> pint.Quantity:
        """Q_H = Q_ha + Σ Q_portal (derived)."""
        return check_quantity(
            self.tissue(LIVER).flow() + self.portal_flow(), Dimension.VOLUMETRIC_FLOW
        )


class RenalHandling(_Frozen):
    """Active secretion (plasma clearance) and fraction reabsorbed, both from the KB."""

    secretion_clearance: pint.Quantity
    fraction_reabsorbed: pint.Quantity

    @model_validator(mode="after")
    def _check(self) -> Self:
        _non_negative(self.secretion_clearance, Dimension.VOLUMETRIC_FLOW, "secretion CL")
        f = _fraction(self.fraction_reabsorbed, "fraction reabsorbed", allow_zero=True)
        if f >= 1:
            raise ValueError("fraction reabsorbed must be < 1 (1 means no renal elimination)")
        return self


class DrugDisposition(_Frozen):
    """Drug properties for one patient (already adjusted for that patient by the caller)."""

    fu: pint.Quantity = Field(description="Fraction unbound in plasma")
    blood_plasma_ratio: pint.Quantity
    kp: dict[str, pint.Quantity] = Field(description="Tissue:plasma partition, every tissue")
    hepatic_intrinsic_clearance: pint.Quantity = Field(description="Unbound CL_int, whole liver")
    renal: RenalHandling

    @model_validator(mode="after")
    def _check(self) -> Self:
        _fraction(self.fu, "fu", allow_zero=False)
        _positive(self.blood_plasma_ratio, Dimension.DIMENSIONLESS, "blood:plasma ratio")
        _non_negative(self.hepatic_intrinsic_clearance, Dimension.VOLUMETRIC_FLOW, "CL_int")
        for name, kp in self.kp.items():
            _positive(kp, Dimension.DIMENSIONLESS, f"Kp of {name}")
        return self


class OralAbsorption(_Frozen):
    """First-order oral absorption: rate constant ka, fraction absorbed F_a, gut F_g."""

    ka: pint.Quantity
    fa: pint.Quantity
    fg: pint.Quantity

    @model_validator(mode="after")
    def _check(self) -> Self:
        _positive(self.ka, Dimension.RATE, "ka")
        _fraction(self.fa, "F_a", allow_zero=True)
        _fraction(self.fg, "F_g", allow_zero=True)
        return self


def build_model(
    physiology: Physiology, drug: DrugDisposition, oral: OralAbsorption | None = None
) -> LinearPKModel:
    """Assemble the whole-body linear model. Raises if a tissue has no Kp or a Kp no tissue."""
    tissues = {t.name for t in physiology.tissues}
    if set(drug.kp) != tissues:
        missing, extra = sorted(tissues - set(drug.kp)), sorted(set(drug.kp) - tissues)
        raise ValueError(f"Kp must cover exactly the tissues; missing {missing}, extra {extra}")
    if oral is not None and GUT not in tissues:
        raise ValueError("oral dosing needs a gut tissue")
    if oral is not None and physiology.tissue(GUT).drains_to is not DrainsTo.LIVER:
        raise ValueError("oral dosing needs the gut to drain to the liver (first pass)")

    bp = drug.blood_plasma_ratio
    comps = [
        Compartment(name=ARTERIAL, volume=physiology.arterial_volume),
        Compartment(name=VENOUS, volume=physiology.venous_volume),
        *(Compartment(name=t.name, volume=t.volume) for t in physiology.tissues),
    ]
    q_co = physiology.cardiac_output()
    flows = [
        Flow(source=VENOUS, target=LUNG, clearance=q_co),
        Flow(source=LUNG, target=ARTERIAL, clearance=q_co, partition=drug.kp[LUNG] / bp),
    ]
    for t in physiology.tissues:
        if t.name == LUNG:
            continue
        flows.append(Flow(source=ARTERIAL, target=t.name, clearance=t.flow()))
        out = physiology.hepatic_blood_flow() if t.name == LIVER else t.flow()
        target = LIVER if t.drains_to is DrainsTo.LIVER else VENOUS
        flows.append(
            Flow(source=t.name, target=target, clearance=out, partition=drug.kp[t.name] / bp)
        )
    if LIVER in tissues:
        flows.append(
            Flow(
                source=LIVER,
                clearance=drug.hepatic_intrinsic_clearance * drug.fu,
                partition=drug.kp[LIVER],
            )
        )
    if KIDNEY in tissues:
        reab = drug.renal.fraction_reabsorbed
        load = physiology.gfr * drug.fu + drug.renal.secretion_clearance
        flows.append(Flow(source=KIDNEY, clearance=load * (1 - reab), partition=drug.kp[KIDNEY]))
    elif physiology.gfr.magnitude > 0 or drug.renal.secretion_clearance.magnitude > 0:
        raise ValueError("renal elimination is set but there is no kidney tissue")
    depots: tuple[Depot, ...] = ()
    if oral is not None:
        depots = (Depot(name=GUT_LUMEN, target=GUT, ka=oral.ka, availability=oral.fg),)
    return LinearPKModel(compartments=tuple(comps), flows=tuple(flows), depots=depots)


def physiology_from_reference(body: ReferenceBody, gfr: pint.Quantity) -> Physiology:
    """Physiology for :func:`build_model` from a sourced reference body (vp_patient).

    Organ volumes, flows and blood pools are taken over unchanged; ``gfr`` comes from the
    patient's renal function (the reference body records carry no GFR). Gut drains to the
    liver and the liver's own flow is hepatic arterial, as the reference body defines them.
    """
    return Physiology(
        arterial_volume=body.arterial_volume,
        venous_volume=body.venous_volume,
        tissues=tuple(
            TissuePhysiology(
                name=t.name,
                volume=t.volume,
                blood_flow=t.blood_flow,
                drains_to=DrainsTo(t.drains_to),
            )
            for t in body.tissues
        ),
        gfr=gfr,
    )


def iv_bolus(time: pint.Quantity, amount: pint.Quantity) -> Bolus:
    """IV bolus into venous blood."""
    return Bolus(time=time, amount=amount, compartment=VENOUS)


def iv_infusion(start: pint.Quantity, duration: pint.Quantity, amount: pint.Quantity) -> Infusion:
    """Constant-rate IV infusion into venous blood."""
    return Infusion(start=start, duration=duration, amount=amount, compartment=VENOUS)


def oral_dose(time: pint.Quantity, amount: pint.Quantity, oral: OralAbsorption) -> DepotDose:
    """Oral dose into the gut lumen; only F_a of it is ever absorbed."""
    return DepotDose(time=time, amount=amount, depot=GUT_LUMEN, bioavailability=oral.fa)


def venous_plasma(result: SimulationResult, drug: DrugDisposition) -> pint.Quantity:
    """Total plasma concentration in venous blood: C_venous_blood / B:P."""
    c = check_quantity_array(result.concentrations[VENOUS], Dimension.MASS_CONCENTRATION)
    return check_quantity_array(c / drug.blood_plasma_ratio, Dimension.MASS_CONCENTRATION)


def unbound_venous_plasma(result: SimulationResult, drug: DrugDisposition) -> pint.Quantity:
    """Unbound plasma concentration in venous blood: fu · C_plasma."""
    return check_quantity_array(venous_plasma(result, drug) * drug.fu, Dimension.MASS_CONCENTRATION)
