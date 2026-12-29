"""Every word list the draft model and the database share must be the same list.

Covers: REQ-020, REQ-023

The importer passes these values through untouched, so a word one side takes and the other
refuses is a draft that loads, validates and passes every test that does not touch a
database, then fails at import with a row dump naming a UUID rather than a file. It
happened twice in one evening, one column apart: `source.kind` said "label" where the
database says "fda_label", and `parameter_record.entity_type` had "reference_interval" in
the model and not in the table (docs/FAULT_LIST.md F-200). Checking one column would have
found the first and missed the second, so this walks every shared list.

The database's lists are read out of the migrations, so there is one copy of each, not two.
"""

import json
import re
import typing
from pathlib import Path

from vp_evidence.drafts import DraftBundle, DraftRecord, DraftSource

ROOT = Path(__file__).resolve().parents[3]
DRAFTS = ROOT / "kb" / "drafts"
MIGRATIONS = ROOT / "packages/db/src/vp_db/migrations/versions"

#: Below this, a list clearly was not read properly and the check would be vacuous.
LEAST_WORDS = 3

#: (table it belongs to, column, the model it lives on, the field on that model).
#: The table matters: `kind` is a column on three different tables, and one of them takes
#: only 'clinician'.
SHARED: tuple[tuple[str, str, type, str], ...] = (
    ("evidence.source", "kind", DraftSource, "kind"),
    ("evidence.parameter_record", "entity_type", DraftRecord, "entity_type"),
    ("evidence.parameter_record", "extraction_method", DraftBundle, "extraction_method"),
)


def db_words(table: str, column: str) -> set[str]:
    """What the database takes in one table's column, read out of the migrations.

    A later migration can replace an earlier constraint, so the last match wins: that is
    what Postgres is left with once they have all run. The search is anchored on the
    table, because the same column name appears on tables with different vocabularies.
    """
    found: set[str] | None = None
    create = rf"CREATE TABLE {re.escape(table)}\b.*?CHECK \({column} IN\s*\((.*?)\)\)"
    alter = (
        rf"ALTER TABLE\s+{re.escape(table)}\s+ADD CONSTRAINT[^;]*?"
        rf"CHECK \({column} IN\s*\((.*?)\)\)"
    )
    for p in sorted(MIGRATIONS.glob("0*.py")):
        # Only the upgrade: a migration's DOWNGRADE holds the list it is undoing, and
        # reading that would take the database back to the state being fixed.
        text = p.read_text(encoding="utf-8").split("DOWNGRADE")[0]
        for pattern in (create, alter):
            for m in re.finditer(pattern, text, re.S):
                found = set(re.findall(r"'([a-z_]+)'", m.group(1)))
    assert found is not None, f"no CHECK constraint for {table}.{column} in any migration"
    return found


def model_words(model: type, field: str) -> set[str]:
    return set(typing.get_args(model.model_fields[field].annotation))


def test_the_lists_are_readable() -> None:
    # Guards the guard: an unreadable migration would make every check below vacuous.
    for table, column, model, field in SHARED:
        assert len(db_words(table, column)) >= 2, f"{table}.{column}"
        assert len(model_words(model, field)) >= 2, field


def test_every_shared_list_is_the_same_on_both_sides() -> None:
    wrong: list[str] = []
    for table, column, model, field in SHARED:
        db, mine = db_words(table, column), model_words(model, field)
        if db == mine:
            continue
        wrong.append(
            f"{table}.{column}: the model takes {sorted(mine - db)} that the database "
            f"refuses, "
            f"and the database takes {sorted(db - mine)} that the model refuses"
        )
    assert not wrong, "; ".join(wrong)


def test_every_draft_uses_words_both_sides_take() -> None:
    bad: list[str] = []
    for p in sorted(DRAFTS.glob("*.json")):
        bundle = json.loads(p.read_text(encoding="utf-8"))
        for s in bundle.get("sources", []):
            if s.get("kind") not in db_words("evidence.source", "kind"):
                bad.append(f"{p.name}: source {s.get('key')!r} has kind {s.get('kind')!r}")
        for r in bundle.get("records", []):
            if r.get("entity_type") not in db_words("evidence.parameter_record", "entity_type"):
                bad.append(
                    f"{p.name}: record {r.get('key')!r} has entity_type {r.get('entity_type')!r}"
                )
    assert not bad, "words the database will refuse: " + "; ".join(bad)


def test_there_are_drafts_to_check() -> None:
    assert len(list(DRAFTS.glob("*.json"))) >= LEAST_WORDS
