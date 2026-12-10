"""Body-surface-area indexed values (W-4).

"mL/min/1.73 m²" is a normalisation, not a unit. Treating it as a unit hides the reference
BSA and invites using an indexed value where an absolute one is needed (for example a
drug clearance in a small or large patient). An indexed value therefore carries its
reference BSA explicitly, and converting to an absolute value needs the patient's BSA:

    X_absolute = X_indexed · BSA_patient / BSA_reference

The reference BSA is supplied by the equation that produced the value (for example the
CKD-EPI equations report per 1.73 m²); it is never assumed here.
"""

import pint
from pydantic import BaseModel, ConfigDict, field_validator

from vp_units.dimensions import Dimension
from vp_units.registry import check_quantity


class IndexedQuantity(BaseModel):
    """A value normalised to a reference body surface area."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    value: pint.Quantity
    """The indexed value in its absolute unit, e.g. 90 mL/min (meaning per reference BSA)."""
    reference_bsa: pint.Quantity

    @field_validator("value")
    @classmethod
    def _value_quantity(cls, v: pint.Quantity) -> pint.Quantity:
        if not isinstance(v, pint.Quantity):
            raise TypeError("value must be a pint Quantity")
        return v

    @field_validator("reference_bsa")
    @classmethod
    def _bsa_area(cls, v: pint.Quantity) -> pint.Quantity:
        q = check_quantity(v, Dimension.AREA)
        if not q.magnitude > 0:
            raise ValueError("reference_bsa must be > 0")
        return q

    def to_absolute(self, patient_bsa: pint.Quantity) -> pint.Quantity:
        """X_indexed · BSA_patient / BSA_reference. The patient BSA must be given explicitly."""
        bsa = check_quantity(patient_bsa, Dimension.AREA)
        if not bsa.magnitude > 0:
            raise ValueError("patient_bsa must be > 0")
        ratio = (bsa / self.reference_bsa).to("dimensionless")
        return self.value * ratio

    def describe(self) -> str:
        """Human-readable form, e.g. '90 mL/min per 1.73 m²'."""
        return f"{self.value:~P} per {self.reference_bsa:~P}"
