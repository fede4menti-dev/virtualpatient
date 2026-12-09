"""The single project unit registry.

All quantities in VirtualPatient must come from ``ureg``. Quantities from any other pint
registry cannot be combined with ours (pint raises), which is what we want.
"""

import hashlib
import math
from importlib import resources

import pint

from vp_units.dimensions import Dimension
from vp_units.errors import DimensionError, NonFiniteQuantityError, UnitParseError

_DEFINITIONS_NAME = "definitions.txt"


def _definitions_path() -> str:
    return str(resources.files("vp_units").joinpath(_DEFINITIONS_NAME))


ureg: pint.UnitRegistry = pint.UnitRegistry(
    _definitions_path(),
    on_redefinition="raise",
    autoconvert_offset_to_baseunit=False,
    case_sensitive=True,
    cache_folder=None,
)

Quantity = ureg.Quantity
"""The project's Quantity class. Use :func:`quantity` to construct checked instances."""


def registry_fingerprint() -> str:
    """SHA-256 over the definitions file plus the pint version.

    Recorded in every reproducibility snapshot (DES-041): if either changes, unit parsing
    may change, so the snapshot must show it.
    """
    data = resources.files("vp_units").joinpath(_DEFINITIONS_NAME).read_bytes()
    h = hashlib.sha256()
    h.update(data)
    h.update(b"\0pint=")
    h.update(pint.__version__.encode())
    return h.hexdigest()


def _parse_units(unit: str) -> pint.Unit:
    if not isinstance(unit, str) or not unit.strip():
        raise UnitParseError(f"unit must be a non-empty string, got {unit!r}")
    try:
        return ureg.parse_units(unit)
    except (pint.errors.UndefinedUnitError, pint.errors.DefinitionSyntaxError, ValueError) as e:
        raise UnitParseError(f"cannot parse unit {unit!r}: {e}") from e
    except Exception as e:  # pint's tokenizer can raise other errors on garbage input
        raise UnitParseError(f"cannot parse unit {unit!r}: {e}") from e


def check_quantity(q: object, dimension: Dimension | None = None) -> pint.Quantity:
    """Validate that ``q`` is a finite scalar quantity of our registry, with ``dimension``.

    Raises instead of converting or clamping (SPEC §14: no silent conversions).
    """
    if not isinstance(q, Quantity):
        raise DimensionError(
            f"expected a vp_units Quantity, got {type(q).__name__}; bare numbers are not "
            "allowed for physical values"
        )
    mag = q.magnitude
    if isinstance(mag, bool) or not isinstance(mag, int | float):
        raise DimensionError(
            f"only scalar int/float magnitudes are supported, got {type(mag).__name__}"
        )
    if not math.isfinite(mag):
        raise NonFiniteQuantityError(f"quantity magnitude must be finite, got {mag!r}")
    if dimension is None:
        return q
    ok = q.dimensionless if dimension is Dimension.DIMENSIONLESS else q.check(dimension.value)
    if not ok:
        raise DimensionError(
            f"expected dimension {dimension.name} ({dimension.value}), got {q.dimensionality} "
            f"from unit {q.units}"
        )
    return q


# units-ok: this is the constructor that attaches units to a number
def quantity(value: float, unit: str, dimension: Dimension | None = None) -> pint.Quantity:
    """Construct a checked quantity. The only sanctioned way to turn a number into a quantity.

    Args:
        value: finite magnitude (bool is rejected).
        unit: unit string parsed against the project registry.
        dimension: if given, the quantity must have this dimension.
    """
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise DimensionError(f"value must be int or float, got {type(value).__name__}")
    units = _parse_units(unit)
    return check_quantity(Quantity(float(value), units), dimension)
