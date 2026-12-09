"""Unit errors. A unit error is a patient-safety bug, so every one is a hard failure."""


class UnitsError(ValueError):
    """Base class for all unit-system errors."""


class UnitParseError(UnitsError):
    """A unit string could not be parsed by the project registry."""


class DimensionError(UnitsError):
    """A quantity has the wrong physical dimension for where it is used."""


class NonFiniteQuantityError(UnitsError):
    """A quantity's magnitude is NaN or infinite."""
