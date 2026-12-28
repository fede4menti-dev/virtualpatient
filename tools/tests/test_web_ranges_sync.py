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
    out = set(ACCEPTED) | set(_request_limits()) | set(_REFERENCE)
    # A screen reads the aliased name too, e.g. the woman's creatinine range.
    out |= set(_FIELD_ALIAS)
    return out


def test_every_range_a_screen_asks_for_is_served() -> None:
    missing = sorted(asked_for() - served())
    assert not missing, f"screens ask for ranges the server does not serve: {missing}"


def test_the_screens_ask_for_something() -> None:
    # Guards the guard: a regex that matched nothing would make the test above vacuous.
    assert len(asked_for()) >= 10
