"""Dosing regimens: IV bolus, zero-order infusion, and doses into absorption depots."""

from typing import Self

import pint
from pydantic import BaseModel, ConfigDict, Field, model_validator

from vp_pk.model import NAME
from vp_units import Dimension
from vp_units.registry import check_quantity


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)


def _time(q: pint.Quantity) -> pint.Quantity:
    q = check_quantity(q, Dimension.TIME)
    if q.magnitude < 0:
        raise ValueError(f"dose times must be >= 0, got {q}")
    return q


def _amount(q: pint.Quantity) -> pint.Quantity:
    q = check_quantity(q, Dimension.MASS)
    if q.magnitude < 0:
        raise ValueError(f"dose amount must be >= 0, got {q}")
    return q


class Bolus(_Frozen):
    """Instantaneous dose into a compartment at ``time``."""

    time: pint.Quantity
    amount: pint.Quantity
    compartment: str = Field(pattern=NAME)

    @model_validator(mode="after")
    def _check(self) -> Self:
        _time(self.time)
        _amount(self.amount)
        return self


class Infusion(_Frozen):
    """Constant-rate infusion of ``amount`` over ``duration`` starting at ``start``."""

    start: pint.Quantity
    duration: pint.Quantity
    amount: pint.Quantity
    compartment: str = Field(pattern=NAME)

    @model_validator(mode="after")
    def _check(self) -> Self:
        _time(self.start)
        d = check_quantity(self.duration, Dimension.TIME)
        if d.magnitude <= 0:
            raise ValueError("infusion duration must be > 0 (use a Bolus for instantaneous)")
        _amount(self.amount)
        return self


class DepotDose(_Frozen):
    """Dose into an absorption depot; only ``bioavailability`` of it ever reaches the depot.

    The remainder is booked as unabsorbed at dose time (mass balance, SPEC §8.1). F here is
    the fraction entering the depot; first-pass extraction is modelled by the PBPK liver/gut
    in later phases, not folded into this number.
    """

    time: pint.Quantity
    amount: pint.Quantity
    depot: str = Field(pattern=NAME)
    bioavailability: pint.Quantity

    @model_validator(mode="after")
    def _check(self) -> Self:
        _time(self.time)
        _amount(self.amount)
        f = check_quantity(self.bioavailability, Dimension.DIMENSIONLESS).to("dimensionless")
        if not 0 <= f.magnitude <= 1:
            raise ValueError(f"bioavailability must be within [0, 1], got {f}")
        return self


Dose = Bolus | Infusion | DepotDose


class Regimen(_Frozen):
    doses: tuple[Dose, ...] = Field(min_length=1)
