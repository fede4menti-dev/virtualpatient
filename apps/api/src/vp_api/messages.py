"""Turn an engine's words into the screen's words.

The engine speaks in the units it computes in: a fraction unbound between 0 and 1, a
share of liver clearance as 0.7. The screens label those boxes in percent, so a refusal
quoting 1.5 or 1.3 names a number the reader cannot see anywhere, and a pydantic repr with
a library URL names nothing at all (docs/FAULT_LIST.md F-058, F-059).

Everything here is presentation. No value is changed, nothing is clamped, and a message
this module does not recognise is passed through unchanged rather than guessed at: a
mangled sentence the reader can still act on beats a tidy one that hides the cause.
"""

import re
from collections.abc import Mapping, Sequence

from vp_reporting import display

PERCENT = 100  # literal-ok: fraction to percent, for messages that speak the screen's units

_PYDANTIC_NOISE = (
    # "[type=value_error, input_value={...}, input_type=dict]" and the doc link after it.
    re.compile(r"\s*\[type=[^\]]*\]"),
    re.compile(r"\s*For further information visit https://errors\.pydantic\.dev\S*"),
    # "1 validation error for Perpetration" / "2 validation errors for DrugDisposition".
    # Not anchored to the line start: pydantic puts them on their own line, but a wrapper
    # that has already joined the lines leaves them mid-sentence.
    re.compile(r"\s*\d+ validation errors? for \w+\s*"),
    re.compile(r"\s*Value error,\s*"),
)

_FRACTION_FIELDS = (
    # (engine wording, the screen's label, how the sentence is rebuilt)
    ("fu", "Fraction unbound in plasma"),
    ("fm", "Share of liver clearance"),
)

_FU_RANGE = re.compile(r"fu must be within \(0, 1\], got ([0-9.eE+-]+)")


def plain(message: str) -> str:
    """A server-side error as a sentence a clinician can act on.

    Strips the Python library's own apparatus, then restates the fraction fields in the
    percent the screens label them with.
    """
    text = message
    for pattern in _PYDANTIC_NOISE:
        text = pattern.sub("", text)
    text = re.sub(r"\s*\n\s*", " ", text).strip()
    # Stripping the apparatus can leave "simulation failed:" hard against the next word.
    text = re.sub(r":(?=\S)", ": ", text)
    match = _FU_RANGE.search(text)
    if match is not None:
        try:
            typed = float(match.group(1)) * PERCENT
        except ValueError:  # pragma: no cover - the regex already matched a number
            typed = float("nan")
        text = _FU_RANGE.sub(
            "Fraction unbound in plasma must be above 0% and at most 100%; "
            f"you entered {display.number(typed)}%",
            text,
        )
    return display.sentence(text)


def field_path(loc: Sequence[object]) -> str:
    """The field as a reader can find it: "creatinine", "measured levels, level 2, time".

    "body" is the request itself and says nothing to a person, and a list index reads as a
    position starting at one, not at zero.
    """
    parts: list[str] = []
    for item in loc:
        if item == "body":
            continue
        if isinstance(item, int):
            parts.append(f"item {item + 1}")
        else:
            parts.append(str(item).replace("_", " "))
    return ", ".join(parts)


def named(error: Mapping[str, object]) -> str:
    """One validation error as a sentence that says which field it is about.

    Three missing fields used to read "Field required Field required Field required", which
    tells a reader nothing at all (docs/FAULT_LIST.md F-055 follow-up).
    """
    said = plain(str(error.get("msg", "")))
    loc = error.get("loc", ())
    where = field_path(loc) if isinstance(loc, Sequence) else ""
    if not said:
        return ""
    if not where:
        return said
    if said.lower().startswith("field required"):
        return f"{where.capitalize()} is needed."
    return f"{where.capitalize()}: {said}"
