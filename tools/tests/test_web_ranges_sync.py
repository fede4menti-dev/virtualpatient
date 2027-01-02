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
    """Every ``<Num>`` a screen renders, as (file, label, the whole tag)."""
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
