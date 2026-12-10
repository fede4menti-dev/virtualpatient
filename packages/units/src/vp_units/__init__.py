"""Project pint registry and dimension-typed quantities.

Architecture layer L0 (see docs/ARCHITECTURE.md §2.1), design item DES-001.

Rules enforced here:
* One registry, built only from the checked-in ``definitions.txt``.
* Every quantity is checked for dimension on construction and must be finite.
* Bare numbers are never accepted where a physical quantity is expected.
* Mass <-> amount conversion needs an explicit molecular weight (no implicit conversion).
"""

from vp_units.arrays import check_quantity_array, quantity_array
from vp_units.conversions import amount_to_mass, mass_to_amount
from vp_units.dimensions import Dimension
from vp_units.errors import DimensionError, NonFiniteQuantityError, UnitParseError, UnitsError
from vp_units.indexed import IndexedQuantity
from vp_units.pydantic_types import (
    Amount,
    AmountRate,
    Area,
    BiologicalActivity,
    Dimensionless,
    Length,
    Mass,
    MassConcentration,
    MassRate,
    MolarConcentration,
    MolecularWeight,
    QuantityField,
    Rate,
    Time,
    Volume,
    VolumetricFlow,
)
from vp_units.registry import Quantity, check_quantity, quantity, registry_fingerprint, ureg

__all__ = [
    "Amount",
    "AmountRate",
    "Area",
    "BiologicalActivity",
    "Dimension",
    "DimensionError",
    "Dimensionless",
    "IndexedQuantity",
    "Length",
    "Mass",
    "MassConcentration",
    "MassRate",
    "MolarConcentration",
    "MolecularWeight",
    "NonFiniteQuantityError",
    "Quantity",
    "QuantityField",
    "Rate",
    "Time",
    "UnitParseError",
    "UnitsError",
    "Volume",
    "VolumetricFlow",
    "amount_to_mass",
    "check_quantity",
    "check_quantity_array",
    "mass_to_amount",
    "quantity",
    "quantity_array",
    "registry_fingerprint",
    "ureg",
]
