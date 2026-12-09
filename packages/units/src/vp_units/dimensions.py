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
    VOLUMETRIC_FLOW = "[length] ** 3 / [time]"
    MASS_RATE = "[mass] / [time]"
    AMOUNT_RATE = "[substance] / [time]"
    RATE = "1 / [time]"
    MOLECULAR_WEIGHT = "[mass] / [substance]"
