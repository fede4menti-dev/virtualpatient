"""Checks every import runs: units, values, staleness and conflicts (SPEC §5 step 4).

No physiological plausibility limits are hard-coded (rule 1): a value is only refused here if
it cannot be a measurement at all (not a number, not finite, zero or negative, or a unit of the
wrong kind). Whether a plausible-looking value is inside the model's validity range is checked
later by the model itself, against its sourced range.
"""

import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import replace
from datetime import date

import pint

from vp_ingest.model import (
    SINGLE_VALUED,
    Candidate,
    Conflict,
    FieldName,
    Issue,
    Severity,
)
from vp_units import Dimension, UnitsError, quantity

UNITS: dict[FieldName, tuple[Dimension, str]] = {
    FieldName.CREATININE: (Dimension.MOLAR_CONCENTRATION, "umol/L"),
    FieldName.WEIGHT: (Dimension.MASS, "kg"),
    FieldName.HEIGHT: (Dimension.LENGTH, "cm"),
}
"""Measured fields, the dimension they must have and the unit the screen shows."""

WHAT_IT_IS: dict[FieldName, tuple[str, str]] = {
    FieldName.CREATININE: ("a serum creatinine", "µmol/L"),
    FieldName.WEIGHT: ("a weight", "kg"),
    FieldName.HEIGHT: ("a height", "cm"),
}
"""What each measured field is and the unit it is taken in, for a refusal a reviewer reads.

``Dimension.value`` is pint's own notation, which is right for checking and wrong for a
person: the refusal read "unit 'cm' is not a [substance] / [length] ** 3" in a column a
pharmacist is meant to act on (docs/FAULT_LIST.md F-235).

The unit is spelled here rather than taken from ``UNITS``, whose values are the engine's
ASCII, because vp_ingest and vp_reporting are the same layer and cannot import each other. The
two spellings of one unit are kept in step by a test.
"""

MASS_CREATININE = (
    "Creatinine is given as a mass concentration (for example mg/dL). Converting it to "
    "µmol/L needs creatinine's molar mass, which is not in the knowledge base yet, so the "
    "app will not convert it: enter the µmol/L value from the lab report by hand."
)


def normalise(  # noqa: PLR0911
    name: FieldName, raw: str, unit: str | None
) -> tuple[str, str | None, list[Issue]]:
    """Parse and convert a measured value to the screen's unit, or say why it cannot be used.

    Returns (value, unit, issues). Non-measured fields pass through unchanged.
    """
    if name not in UNITS:
        return raw, unit, []
    dim, target = UNITS[name]
    try:
        x = float(raw)
    except ValueError:
        return raw, unit, [Issue("NOT_A_NUMBER", Severity.BLOCKING, f"{raw!r} is not a number")]
    if not math.isfinite(x) or x <= 0:
        return raw, unit, [Issue("NOT_A_MEASUREMENT", Severity.BLOCKING, f"{raw} is not > 0")]
    if not unit:
        return raw, unit, [Issue("NO_UNIT", Severity.BLOCKING, "no unit given; never assumed")]
    try:
        q = quantity(x, unit)
    except (UnitsError, pint.PintError):
        return (
            raw,
            unit,
            [Issue("UNKNOWN_UNIT", Severity.BLOCKING, f"unit {unit!r} not understood")],
        )
    if name is FieldName.CREATININE and q.check("[mass] / [length] ** 3"):
        return raw, unit, [Issue("MASS_CREATININE", Severity.BLOCKING, MASS_CREATININE)]
    try:
        q = quantity(x, unit, dim)
    except UnitsError:
        what, shown = WHAT_IT_IS.get(name, (name.value, target))
        msg = f"unit {unit!r} cannot be {what}, which this app takes in {shown}"
        return raw, unit, [Issue("WRONG_DIMENSION", Severity.BLOCKING, msg)]
    v = q.to(target).magnitude
    issues = []
    if unit != target:
        issues.append(Issue("CONVERTED", Severity.INFO, f"converted from {raw} {unit}"))
    return f"{v:.6g}", target, issues


DAYS_PER_YEAR = 365.25  # literal-ok: calendar arithmetic, not a clinical value


def _age_words(days: int) -> str:
    """How old a value is, in the unit a reader can picture.

    "2,912,108 days old" told a reader nothing (docs/FAULT_LIST.md F-157). Past two years
    the age is said in years, with a thousands separator either way.
    """
    if days < 2 * DAYS_PER_YEAR:
        return f"{days:,} days"
    return f"{days / DAYS_PER_YEAR:,.1f} years ({days:,} days)"


def staleness(c: Candidate, reference: date, stale_after_days: int) -> Candidate:
    """Flag a dated value older than the user's threshold (no default: the user sets it)."""
    if c.observed_on is None:
        if c.name in UNITS:
            msg = "no date on this measurement: check it is current"
            return replace(c, issues=(*c.issues, Issue("UNDATED", Severity.WARNING, msg)))
        return c
    age = (reference - c.observed_on).days
    if age < 0:
        msg = f"dated {c.observed_on.isoformat()}, after the reference date"
        return replace(c, issues=(*c.issues, Issue("FUTURE_DATE", Severity.BLOCKING, msg)))
    if age > stale_after_days:
        msg = f"{_age_words(age)} old (older than the {stale_after_days} days you set)"
        return replace(c, issues=(*c.issues, Issue("STALE", Severity.WARNING, msg)))
    return c


def conflicts(cands: Iterable[Candidate]) -> list[Conflict]:
    """Different values for a single-valued field are a conflict; equal values are not."""
    by: dict[FieldName, list[Candidate]] = defaultdict(list)
    for c in cands:
        if c.name in SINGLE_VALUED and not any(i.severity is Severity.BLOCKING for i in c.issues):
            by[c.name].append(c)
    out = []
    for name, cs in by.items():
        values = {(c.value, c.unit) for c in cs}
        if len(values) > 1:
            shown = ", ".join(sorted(f"{v} {u or ''}".strip() for v, u in values))
            out.append(
                Conflict(name, tuple(c.id for c in cs), f"{len(values)} different values: {shown}")
            )
    allergy = [c for c in cands if c.name is FieldName.ALLERGY]
    none = [c for c in allergy if c.value == "none"]
    listed = [c for c in allergy if c.value != "none"]
    if none and listed:
        out.append(
            Conflict(
                FieldName.ALLERGY,
                tuple(c.id for c in [*none, *listed]),
                "one entry says no known allergies, another lists an allergy",
            )
        )
    return out
