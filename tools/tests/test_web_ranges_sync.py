"""Every range a screen asks for must be one the server publishes.

A screen asks for a field's ranges by name (``ranges.dose_interval``). A name the server does
not serve is not an error anywhere: the hint line simply does not appear, so a box silently
goes back to saying nothing about what it will take. That is the fault this guards
(docs/FAULT_LIST.md F-093).

Covers: REQ-102
"""

import re
from pathlib import Path

from vp_api.ranges import _FIELD_ALIAS, _REFERENCE, ACCEPTED, _request_limits

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "apps/web/src"


def asked_for() -> set[str]:
    """Field names the screens read off the ranges map."""
    names: set[str] = set()
    for p in WEB.rglob("*.tsx"):
        for m in re.finditer(r"\branges\.([a-z][a-z0-9_]*)\b", p.read_text()):
            names.add(m.group(1))
    return names


def served() -> set[str]:
    """Field names the server actually emits, which is not the same as the names it knows.

    The alias KEYS are deliberately not in here. ``_FIELD_ALIAS`` maps an internal reference
    key such as ``serum_creatinine_female`` onto the field the server really serves,
    ``serum_creatinine``, where both sexes' bands sit together under a qualifier. Counting the
    keys as served made this guard vacuous for exactly the names it was most needed for: three
    screens asked for ``ranges.serum_creatinine_female``, got ``undefined``, and showed a woman
    no creatinine range and no upper bound at all, while this test stayed green (F-227).
    """
    aliased = set(_FIELD_ALIAS)
    out = set(ACCEPTED) | set(_request_limits()) | (set(_REFERENCE) - aliased)
    out |= {_FIELD_ALIAS[k] for k in aliased}
    return out


def test_every_range_a_screen_asks_for_is_served() -> None:
    missing = sorted(asked_for() - served())
    assert not missing, f"screens ask for ranges the server does not serve: {missing}"


def test_the_screens_ask_for_something() -> None:
    # Guards the guard: a regex that matched nothing would make the test above vacuous.
    assert len(asked_for()) >= 10


def numeric_boxes() -> list[tuple[str, str, str]]:
    """Every ``<Num>`` a screen renders, as (file, label, the whole tag).

    A regex, so it reads a mention of the tag in a comment as a real box: writing the tag
    name in angle brackets in a docstring once failed this check against a screen that had
    no such box at all. Name the component in prose there, not in brackets.
    """
    out: list[tuple[str, str, str]] = []
    for p in sorted(WEB.rglob("*.tsx")):
        text = p.read_text()
        for m in re.finditer(r"<Num\b(.*?)/>", text, re.S):
            tag = m.group(1)
            label = re.search(r'label=(?:"([^"]*)"|\{`([^`]*)`\})', tag)
            name = (label.group(1) or label.group(2)) if label else "?"
            out.append((p.name, name, tag))
    return out


def test_every_numeric_box_says_what_it_will_take() -> None:
    """A box the reader types a number into shows its range under it.

    Not a style rule: a limit the reader only meets by being refused costs them a run,
    and a box with no stated range invites a value the engine will not accept
    (docs/FAULT_LIST.md F-042, F-093, F-192). The ranges themselves come from the server,
    so this test checks only that each box asks for one.

    A box may say instead, in a ``ranges-ok:`` comment inside its own tag, why no range
    can exist for it: the effect screen lets the reader name what the effect is measured
    in, so no table on the server can hold a range for a number in that unit. The comment
    keeps the reason beside the box rather than in a list somewhere else.
    """
    silent = [
        f"{f}: {label}"
        for f, label, tag in numeric_boxes()
        if "hints=" not in tag and "ranges-ok:" not in tag
    ]
    assert not silent, "numeric boxes with no range under them: " + "; ".join(silent)


def test_there_are_numeric_boxes_to_check() -> None:
    # Guards the guard, as above: an unmatched regex would pass vacuously.
    assert len(numeric_boxes()) >= 40


# --- The unit on the box must be the unit of the band under it ----------------------------
#
# F-228: three boxes printed a range in a different unit from their own label. "Assay SD at low
# levels (mcg/L)" was handed the mg/L band, so the limit beneath it was a thousandfold out and
# the bound it enforced was the wrong quantity. The interactions screen's Ki, KI and EC50 boxes
# are labelled mg/L and sent as mg/L, but printed the µmol/L band: a molar range under a mass
# unit, which is not a conversion error but a different physical quantity. And the box asking
# when a blood level was drawn borrowed the simulation-window band, whose floor is 1 hour, so a
# level drawn half an hour after the dose was refused as "physically impossible".
#
# None of this was caught by the test above, which only asks whether a box has SOME range.

_SAME_UNIT = {
    # The screens write units for a reader; the server writes them for pint. These pairs are
    # the same unit spelled for the two audiences, and nothing else is.
    "µmol/L": "umol/L",
    "µg/L": "mcg/L",
    "hours": "h",
    "years": "years",
    "percent": "%",
}


# A counted thing has no unit, so its box leaves the unit blank (or writes "none" for a
# dimensionless factor) while the server names what is being counted. That is not a unit
# disagreement, and listing the nouns here keeps it from becoming a loophole: any server unit
# NOT in this set must match the box's unit exactly.
_COUNTED = frozenset({"", "doses", "patients", "times"})
_NO_UNIT_ON_THE_BOX = frozenset({"", "none"})


def _canonical(unit: str) -> str:
    u = unit.strip()
    return _SAME_UNIT.get(u, u)


def served_units() -> dict[str, set[str]]:
    """The unit of every band the server serves, by field name."""
    units: dict[str, set[str]] = {}
    for field, (_low, _high, unit) in ACCEPTED.items():
        units.setdefault(field, set()).add(_canonical(unit))
    for field, (_low, _high, unit) in _request_limits().items():
        units.setdefault(field, set()).add(_canonical(unit))
    return units


def direct_range_boxes() -> list[tuple[str, str, str, str]]:
    """Boxes whose hints are exactly ``ranges.<field>``, as (file, label, unit, field).

    Only the direct form. A box that composes, filters or concatenates its bands is counted
    by the companion test below rather than skipped silently.
    """
    out: list[tuple[str, str, str, str]] = []
    for f, label, tag in numeric_boxes():
        unit = re.search(r'unit="([^"]*)"', tag)
        hints = re.search(r"hints=\{ranges\.([a-z][a-z0-9_]*)\}\s*$", tag.strip(), re.M)
        if unit is None or hints is None:
            continue
        out.append((f, label, unit.group(1), hints.group(1)))
    return out


def test_each_box_prints_a_range_in_its_own_unit() -> None:
    wrong = []
    units = served_units()
    for f, label, unit, field in direct_range_boxes():
        band = units.get(field)
        if band is None:  # a reference-only field has no accepted band; nothing to compare
            continue
        if _canonical(unit) in band:
            continue
        if unit.strip() in _NO_UNIT_ON_THE_BOX and band <= _COUNTED:
            continue  # a count, not a unit: the server names the thing, the box names nothing
        wrong.append(f"{f}: {label!r} is in {unit!r} but {field} is in {sorted(band)}")
    assert not wrong, "boxes printing a range in the wrong unit: " + "; ".join(wrong)


def test_there_are_direct_range_boxes_to_check() -> None:
    # Guards the guard: if the regex stopped matching, the test above would pass vacuously.
    assert len(direct_range_boxes()) >= 15


def test_the_level_time_box_does_not_borrow_the_simulation_window() -> None:
    """When a level was drawn is not the same quantity as how long to simulate (F-228).

    Both are in hours, so the unit check above cannot see this one: the fault was the FLOOR.
    The simulation window starts at 1 hour, because simulating less than an hour is pointless;
    a blood level drawn half an hour after an intravenous bolus is ordinary practice, and a
    pre-dose trough is recorded at the moment of the dose. Borrowing that band refused both as
    "outside what is physically possible", which is untrue of a measurement that was taken.
    """
    low, _high, unit = ACCEPTED["level_time_h"]
    assert low == 0, "a level drawn at the moment of the dose must be accepted"
    assert unit == "h"
    # The binding, not any mention of the name: the comment beside this box explains which
    # band it must NOT use, and a plain substring check fails on that comment.
    box = next(
        (u, field)
        for f, label, u, field in direct_range_boxes()
        if f == "Doctor.tsx" and "time after first dose" in label
    )
    assert box[1] == "level_time_h", f"the level-time box is bound to {box[1]}, not its own band"
