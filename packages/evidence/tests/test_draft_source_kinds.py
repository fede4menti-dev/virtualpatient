"""Every draft's source kind must be one the database will accept.

Covers: REQ-020, REQ-023

The source table's check constraint lists the kinds it takes. A draft that uses any other
word loads, validates and passes every test that does not touch a database, and then fails
at import with a CheckViolation that names a row rather than a file. `patient_equations`
said "label" where the schema says "fda_label", and that is how it was found: not here, but
in a CI run with Postgres attached, long after the draft landed. This reads both and fails
in the file where the typo is.
"""

import json
import re
import typing
from pathlib import Path

from vp_evidence.drafts import DraftSource

ROOT = Path(__file__).resolve().parents[3]
DRAFTS = ROOT / "kb" / "drafts"
SCHEMA = ROOT / "packages/db/src/vp_db/migrations/versions/0001_evidence.py"

#: Below this, the constraint clearly was not read properly.
LEAST_KINDS = 5


def allowed_kinds() -> set[str]:
    """The kinds the source table takes, read out of the migration that creates it."""
    text = SCHEMA.read_text(encoding="utf-8")
    m = re.search(
        r"CREATE TABLE evidence\.source.*?kind\s+text NOT NULL CHECK \(kind IN\s*\((.*?)\)\)",
        text,
        re.S,
    )
    assert m, "could not find the source table's kind constraint"
    return set(re.findall(r"'([a-z_]+)'", m.group(1)))


def test_the_constraint_is_readable() -> None:
    # Guards the guard: an unreadable constraint would make the check below vacuous.
    kinds = allowed_kinds()
    assert "doi" in kinds
    assert "fda_label" in kinds
    assert len(kinds) >= LEAST_KINDS


def model_kinds() -> set[str]:
    """The kinds the draft model takes."""
    return set(typing.get_args(DraftSource.model_fields["kind"].annotation))


def test_the_draft_model_and_the_database_take_the_same_kinds() -> None:
    """The real fault behind F-200: two vocabularies, neither aware of the other.

    The model said "label" where the database says "fda_label", and had none of the
    database's other four. Either list alone is only half a check, so this compares them
    word for word rather than checking one against the other.
    """
    assert model_kinds() == allowed_kinds(), (
        f"the draft model takes {sorted(model_kinds() - allowed_kinds())} that the database "
        f"refuses, and the database takes {sorted(allowed_kinds() - model_kinds())} that "
        "the model refuses"
    )


def test_every_draft_uses_a_kind_the_database_takes() -> None:
    kinds = allowed_kinds()
    wrong: list[str] = []
    for p in sorted(DRAFTS.glob("*.json")):
        bundle = json.loads(p.read_text(encoding="utf-8"))
        for s in bundle.get("sources", []):
            if s.get("kind") not in kinds:
                wrong.append(f"{p.name}: source {s.get('key')!r} has kind {s.get('kind')!r}")
    assert not wrong, (
        "source kinds the database will refuse: "
        + "; ".join(wrong)
        + (f". It takes only: {sorted(kinds)}")
    )


def test_there_are_drafts_to_check() -> None:
    assert len(list(DRAFTS.glob("*.json"))) >= 3
