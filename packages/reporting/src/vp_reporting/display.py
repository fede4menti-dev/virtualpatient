"""How a number and a unit are written in a report, matching the screen exactly.

A tester saved the server's report of a run they had just looked at and found a different
document: "25.6 ug/L" where the screen said "25.6 mcg/L", "Dose 5.0 mg" where the screen said
"Dose 5 mg", "162 ug*h/L" for "162 mcg*h/L". Two formatters, two answers, one of them against
the project's own medication-display rules.

This module is the Python half of the one rule, and apps/web/src/ui/format.ts is the TypeScript
half. ``packages/reporting/tests/test_display.py`` holds the cases both must agree on, so the
two cannot drift apart unnoticed.

The rules (ISMP list of error-prone abbreviations, symbols and dose designations):

* three significant figures, a leading zero, no trailing zero: 0.5, never .5 or 5.0;
* thousands separators: 10,000;
* a space between number and unit, except a percent sign;
* "mcg", never "ug" or the micro sign; "units", never "U" or "IU";
* a middle dot for a product of units, a superscript for a power.
"""

import re
from math import isfinite

import pint

DEFAULT_SIG = 3
"""Significant figures: the precision the engine's summaries carry."""

_SMALL = 1e-4
"""Below this a plain decimal gets too long to read, so powers of ten are used instead."""

_SUPERSCRIPT = {
    "-": "\u207b",
    "0": "\u2070",
    "1": "\u00b9",
    "2": "\u00b2",
    "3": "\u00b3",
    "4": "\u2074",
    "5": "\u2075",
    "6": "\u2076",
    "7": "\u2077",
    "8": "\u2078",
    "9": "\u2079",
}

_UNIT_WORDS: list[tuple[re.Pattern[str], str]] = [
    # mcg, never ug / the micro sign (ISMP).
    (re.compile(r"(^|[^a-zA-Z])(?:\u00b5|\u03bc|u)g(?![a-zA-Z])"), r"\1mcg"),
    # units, never U or IU.
    (re.compile(r"(^|[^a-zA-Z])I?U(?![a-zA-Z])"), r"\1units"),
    # micromol: the wire's ASCII "umol" becomes the micro sign (the UK unit for creatinine).
    (re.compile(r"(^|[^a-zA-Z])umol(?![a-zA-Z])"), "\\1\u00b5mol"),
    # The powers come first: pint writes "kg/m**2", and turning "*" into "·" before them gave
    # "kg/m··2" (docs/FAULT_LIST.md F-117, the same ordering bug as in the web formatter).
    (re.compile(r"\*\*2"), "\u00b2"),
    (re.compile(r"\*\*3"), "\u00b3"),
    (re.compile(r"\^2"), "\u00b2"),
    (re.compile(r"\^3"), "\u00b3"),
    (re.compile(r"\*"), "\u00b7"),
    (re.compile(r"(\d)(m[\u00b2\u00b3])"), r"\1 \2"),
    # pint's short form for a year is "yr"; a clinician reads "years". The plural is right
    # because the unit only ever follows a number, and "1 years" does not appear: an age of
    # one year is shown in months on every screen that can show one.
    (re.compile(r"(^|[^a-zA-Z])yr(?![a-zA-Z])"), r"\1years"),
    (re.compile(r"^percent$"), "%"),
    (re.compile(r"^1/h$"), "/h"),
]


def number(value: float, sig: int = DEFAULT_SIG) -> str:  # units-ok: display formatting
    """``value`` to ``sig`` significant figures, ISMP style. Not-a-number reads plainly."""
    if value != value or value in (float("inf"), float("-inf")):  # noqa: PLR0124
        return "not available"
    if value == 0:
        return "0"
    magnitude = abs(value)
    if magnitude < _SMALL:
        mantissa_text, exponent_text = f"{value:.{sig - 1}e}".split("e")
        exponent = str(int(exponent_text))
        superscript = "".join(_SUPERSCRIPT.get(c, c) for c in exponent)
        return f"{number(float(mantissa_text), sig)} \u00d7 10{superscript}"
    rounded = float(f"{value:.{sig}g}")
    whole = int(abs(rounded))
    digits_before_point = len(str(whole)) if whole else 0
    decimals = max(0, sig - digits_before_point) if digits_before_point else _decimals(rounded, sig)
    text = f"{rounded:,.{decimals}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text


_MAX_DECIMALS = 20
"""A guard against a runaway loop; no display value needs more places than this."""


def _decimals(value: float, sig: int) -> int:  # units-ok: display formatting
    """Decimal places needed for ``sig`` significant figures of a value below 1."""
    places = 0
    magnitude = abs(value)
    while magnitude < 1 and places < _MAX_DECIMALS:
        magnitude *= 10
        places += 1
    return places + sig - 1


def exact(value: float) -> str:  # units-ok: display formatting, no unit involved
    """A stated bound, printed as stated: thousands separated, nothing rounded away.

    ``number`` rounds to significant figures, which is right for a measurement and wrong
    for a bound: a reference interval's 104 is a number someone wrote down, and 5,000 is
    the limit this app accepts, not five thousand-ish. The screen's ``formatExact`` does
    the same, in ``apps/web/src/ui/format.ts``.
    """
    if not isfinite(value):
        return "not available"
    text = f"{value:,.20f}".rstrip("0").rstrip(".")
    return text or "0"


def unit(text: str) -> str:
    """Display form of a unit string from the engine, which uses plain ASCII."""
    out = text.strip()
    for pattern, replacement in _UNIT_WORDS:
        out = pattern.sub(replacement, out)
    return out


def quantity(  # units-ok: display value, its unit is the next argument
    value: float,
    unit_text: str,
    sig: int = DEFAULT_SIG,
) -> str:
    """``"0.5 mg"``, ``"10,000 units"``, ``"12%"``. An empty unit gives the number alone."""
    shown = number(value, sig)
    u = unit(unit_text)
    if not u:
        return shown
    return f"{shown}%" if u == "%" else f"{shown} {u}"


def pint_quantity(value: pint.Quantity) -> str:  # units-ok: reads the unit off its argument
    """A pint quantity in the app's own spelling and rounding.

    Not ``f"{q:~P}"``. pint's short pretty form writes micrograms as "µg" and years as "yr",
    which this module's own rules replace with "mcg" and "years", and it prints the trailing
    zero that ``number`` removes and no thousands separator. A saved report therefore spelled
    the same dose differently from the screen that produced it, under a footer claiming
    micrograms are never written as µg (F-006, F-231).

    The unit is taken in pint's pretty short form, which writes "µmol/L" rather than the
    spaced "µmol / L" of the plain short form, and then normalised here.
    """
    return quantity(float(value.magnitude), f"{value.units:~P}")


def span(  # units-ok: display values, their unit is the next argument
    low: float,
    high: float,
    unit_text: str,
    sig: int = DEFAULT_SIG,
) -> str:
    """``"21 to 57.4 mcg/L"``: a range that carries its unit, because a bare pair does not."""
    u = unit(unit_text)
    text = f"{number(low, sig)} to {number(high, sig)}"
    if not u:
        return text
    return f"{text}%" if u == "%" else f"{text} {u}"


def sentence(text: str) -> str:
    """ISMP unit words inside a sentence from the engine ("Ki 10 ug/L" becomes "Ki 10 mcg/L")."""
    out = re.sub(r"(^|[^a-zA-Z])(?:\u00b5|\u03bc|u)g(?![a-zA-Z])", r"\1mcg", text)
    return re.sub(r"(\d\s?)I?U(?![a-zA-Z])", r"\1units", out)
