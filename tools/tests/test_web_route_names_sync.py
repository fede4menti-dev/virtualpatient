"""Every route the engine knows has a plain name on the screens.

A route id reaches a screen whenever a drug model blocks that route: the coverage matrix
and the refusal both print it. With no entry in the web's name map the screen falls back to
the raw id, so "intraventricular" appeared as a lowercase column heading beside
"Intravenous bolus" and "By mouth" (docs/FAULT_LIST.md F-195).

The names themselves are not compared: the registry's wording is for a pharmacologist
("Intravenous infusion (constant rate)") and the screens' is for a reader in a hurry
("By mouth"). What must hold is that no id is ever shown raw.

Covers: REQ-040
"""

import re
from pathlib import Path

from vp_routes.registry import ROUTES

ROOT = Path(__file__).resolve().parents[2]
NAMES = ROOT / "apps/web/src/ui/routeNames.ts"


def web_names() -> dict[str, str]:
    text = NAMES.read_text()
    body = text.split("{", 1)[1].split("}", 1)[0]
    return dict(re.findall(r'(\w+):\s*"([^"]*)"', body))


def test_every_route_the_engine_knows_has_a_name_on_screen() -> None:
    missing = sorted({r.id for r in ROUTES} - set(web_names()))
    assert not missing, f"routes with no plain name on the screens: {missing}"


# There is deliberately no test that a name differs from its id. "Rectal", "Inhaled",
# "Vaginal" and "Epidural" are already the words a reader uses, and a test demanding
# something else would only buy worse names.


def test_the_map_was_read() -> None:
    assert len(web_names()) >= len(ROUTES)
