"""The Evidence screen names every source kind the server can send.

Covers: REQ-025

The screen keeps its own table of reader-facing names for source kinds. A kind the server
sends and the table does not hold falls through to the raw wire id, so a record quoted from
a regulator's product information read "fda_label" where the reader should see which
regulator approved it. The table held four entries against the server's nine, and one of
its four ("label") was not a server kind at all (docs/FAULT_LIST.md F-232).

This is the same guard as packages/evidence/tests/test_draft_vocabularies.py, which keeps
the draft model and the database's check constraint in step, applied to the third copy of
the list: the one on the screen.
"""

from __future__ import annotations

import re
from pathlib import Path

from vp_evidence.drafts import DraftSource

ROOT = Path(__file__).resolve().parents[2]
SCREEN = ROOT / "apps" / "web" / "src" / "pages" / "Evidence.tsx"


def server_kinds() -> set[str]:
    """The kinds the server's own model allows, read off the model rather than copied."""
    field = DraftSource.model_fields["kind"]
    return set(field.annotation.__args__)  # type: ignore[union-attr]


def screen_kinds() -> set[str]:
    """The keys of the screen's SOURCE_KIND table."""
    text = SCREEN.read_text(encoding="utf-8")
    start = text.index("const SOURCE_KIND: Record<string, string> = {")
    body = text[start : text.index("};", start)]
    return set(re.findall(r"^\s{2}([a-z][a-z0-9_]*):", body, flags=re.MULTILINE))


def test_the_screen_names_every_kind_the_server_can_send() -> None:
    missing = sorted(server_kinds() - screen_kinds())
    assert not missing, f"these kinds would show as a raw wire id: {missing}"


def test_the_screen_invents_no_kind_the_server_cannot_send() -> None:
    """A name for a kind that does not exist is dead code that reads as coverage."""
    extra = sorted(screen_kinds() - server_kinds())
    assert not extra, f"the screen names kinds the server has no word for: {extra}"
