"""Explicit conversions between mass and amount of substance.

These are the only places where mass and molar quantities meet. The molecular weight is
always passed in by the caller (in production it comes from a verified Evidence KB record),
so there is no hidden default.
"""

import pint

from vp_units.dimensions import Dimension
from vp_units.errors import DimensionError
from vp_units.registry import check_quantity


def _check_positive_mw(molecular_weight: pint.Quantity) -> pint.Quantity:
    mw = check_quantity(molecular_weight, Dimension.MOLECULAR_WEIGHT)
    if mw.magnitude <= 0:
        raise DimensionError(f"molecular weight must be > 0, got {mw}")
    return mw


def mass_to_amount(mass: pint.Quantity, molecular_weight: pint.Quantity) -> pint.Quantity:
    """amount [mol] = mass [g] / MW [g/mol]. Result is in mol."""
    m = check_quantity(mass, Dimension.MASS)
    mw = _check_positive_mw(molecular_weight)
    return check_quantity((m / mw).to("mol"), Dimension.AMOUNT)


def amount_to_mass(amount: pint.Quantity, molecular_weight: pint.Quantity) -> pint.Quantity:
    """mass [g] = amount [mol] * MW [g/mol]. Result is in g."""
    n = check_quantity(amount, Dimension.AMOUNT)
    mw = _check_positive_mw(molecular_weight)
    return check_quantity((n * mw).to("g"), Dimension.MASS)
