"""Named physical dimensions used across the project.

Each value is a pint dimensionality expression. These are definitions of *kinds* of
quantity, not values, so they are not evidence records.
"""

from enum import StrEnum


class Dimension(StrEnum):
    """Physical dimensions, as pint dimensionality strings."""

    DIMENSIONLESS = "[]"
    LENGTH = "[length]"
    AREA = "[length] ** 2"
    MASS = "[mass]"
    TIME = "[time]"
    AMOUNT = "[substance]"
    BIOLOGICAL_ACTIVITY = "[biological_activity]"
    VOLUME = "[length] ** 3"
    MASS_CONCENTRATION = "[mass] / [length] ** 3"
    MOLAR_CONCENTRATION = "[substance] / [length] ** 3"
    NUMBER_CONCENTRATION = "1 / [length] ** 3"
    """e.g. a blood cell count in 10^9 cells per litre, which pint reads as 1/nL.

    Cells are counted, not weighed, so a count has no mass or substance in it: the
    dimension is one over a volume. Writing such a count as a mass concentration would make
    it convertible to mg/L, which is how a cell count and a drug level end up compared.
    """
    VOLUMETRIC_FLOW = "[length] ** 3 / [time]"
    MASS_CONCENTRATION_TIME = "[mass] * [time] / [length] ** 3"
    """e.g. an area under the concentration-time curve in mg*h/L."""
    MASS_RATE = "[mass] / [time]"
    AMOUNT_RATE = "[substance] / [time]"
    RATE = "1 / [time]"
    MOLECULAR_WEIGHT = "[mass] / [substance]"
    AMOUNT_PER_MASS = "[substance] / [mass]"
    """e.g. a creatinine conversion factor in (umol/L)/(mg/dL)."""
    AREA_PER_MASS = "[length] ** 2 / [mass]"
    """e.g. a BMI slope coefficient in m²/kg."""
    MASS_PER_AREA = "[mass] / [length] ** 2"
    """e.g. body-mass index in kg/m²."""
    FLOW_PER_AREA = "[length] / [time]"
    """e.g. cardiac index in L/min/m² (volumetric flow per body surface area)."""
    FLOW_PER_MASS = "[length] ** 3 / [time] / [mass]"
    """e.g. unbound intrinsic clearance per kg of liver, in L/min/kg."""
