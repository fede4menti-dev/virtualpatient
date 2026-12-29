"""Every screen that keeps its run across tab switches must also recover it.

The expert panels are mounted one at a time and their answers are kept in memory, so a
panel showing "Running..." when the reader switches tabs comes back showing "Running..."
for good: the request resolved into a component that no longer existed, so nothing cleared
the state and the button stayed disabled until the page was reloaded (F-197). The browser
tests in apps/web/e2e/interrupted-run.spec.ts drive three of the screens end to end; this
test is the one that cannot be forgotten when a sixth screen is added, because it reads
the source rather than the screen.

Covers: REQ-107
"""

from __future__ import annotations

import re
from pathlib import Path

PAGES = Path(__file__).resolve().parents[2] / "apps" / "web" / "src" / "pages"

#: A screen that keeps its run under a key like useKept<Run>("doctor.run", ...).
KEEPS_A_RUN = re.compile(r"useKept<Run>\(")
RECOVERS = "useInterruptedRun("


def test_every_screen_that_keeps_a_run_can_recover_it() -> None:
    missing: list[str] = []
    checked: list[str] = []
    for page in sorted(PAGES.glob("*.tsx")):
        text = page.read_text(encoding="utf-8")
        if not KEEPS_A_RUN.search(text):
            continue
        checked.append(page.name)
        if RECOVERS not in text:
            missing.append(page.name)
    # The guard needs screens to guard: an empty list would pass vacuously.
    assert len(checked) >= 5, f"expected several screens to keep a run, found {checked}"
    assert not missing, (
        "these screens keep a run across tab switches but never recover one left in "
        f"flight, so their button can stay disabled for good: {missing}. Call "
        "useInterruptedRun(setRun, abort, ...) from src/shell/keptState.ts."
    )
