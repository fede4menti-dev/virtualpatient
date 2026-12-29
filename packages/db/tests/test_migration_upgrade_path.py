"""A migration must work on a database that already holds rows, not only on a fresh one.

Covers: REQ-020

Every other database test builds its database by running every migration in order, so a
migration that only works from empty passes them all. A real deployment upgrades a
populated database: the constraint it drops has to be the name Postgres actually gave it,
and the rows already there have to survive. 0007 widens a check constraint, which is the
kind that goes wrong quietly, so this walks the upgrade the way a deployment does.
"""

import hashlib
import uuid
from collections.abc import Iterator

import pytest
from alembic import command
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import IntegrityError

from vp_db.migrate import _config

#: The revision before the one under test, so the "already holds rows" part is real.
BEFORE = "0006_patient_sim"

_LICENCE = (
    "insert into evidence.licence (licence_id, name, url, terms_summary, allows_storage,"
    " allows_redistribution, share_alike) values (gen_random_uuid(), 'T', 'https://example',"
    " 'test fixture', true, true, false) returning licence_id"
)
_SOURCE = (
    "insert into evidence.source (source_id, kind, identifier, title, year, licence_id)"
    " values (gen_random_uuid(), 'doi', :i, 'T', 2020, :l) returning source_id"
)
_RECORD = (
    "insert into evidence.parameter_record (record_id, version, name, entity_type,"
    " entity_ref, value_kind, value, unit, dimension, population, source_id, source_locator,"
    " extraction_method, extracted_by, dosing_critical, content_hash)"
    " values (gen_random_uuid(), 1, :n, :t, 'e', 'point', 1, 'mg', '[mass]', '{}', :s,"
    " 'Table 1', 'manual', 'tests', false, :h)"
)


def _hash(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _upgrade(url: str, revision: str) -> None:
    """Run the migrations to a revision.

    The URL must be the one the fixture gives, not `str(engine.url)`: SQLAlchemy masks the
    password as `***` when it renders a URL, so a test built that way connects only where
    there is no password to mask. It passed on a local trust-auth server and failed in CI.
    """
    command.upgrade(_config(url), revision)


@pytest.fixture
def part_migrated(db_url: str) -> Iterator[Engine]:
    """A database at the revision before 0007, holding one record and its source."""
    _upgrade(db_url, BEFORE)
    eng = create_engine(db_url)
    with eng.begin() as c:
        lid = c.execute(text(_LICENCE)).scalar()
        sid = c.execute(text(_SOURCE), {"i": f"10.0/{uuid.uuid4().hex[:8]}", "l": lid}).scalar()
        c.execute(text(_RECORD), {"n": "before", "t": "drug", "s": sid, "h": _hash("before")})
    try:
        yield eng
    finally:
        eng.dispose()


def _one_source(eng: Engine) -> uuid.UUID:
    with eng.begin() as c:
        got = c.execute(text("select source_id from evidence.source limit 1")).scalar()
    assert got is not None
    return got  # type: ignore[return-value]


def test_the_old_word_list_is_what_it_was(part_migrated: Engine) -> None:
    """Before 0007, a reference interval cannot be stored: the fault F-200 describes."""
    sid = _one_source(part_migrated)
    with pytest.raises(IntegrityError), part_migrated.begin() as c:
        c.execute(
            text(_RECORD),
            {"n": "x", "t": "reference_interval", "s": sid, "h": _hash("x")},
        )


def test_the_upgrade_keeps_the_rows_and_takes_the_new_word(
    part_migrated: Engine, db_url: str
) -> None:
    with part_migrated.begin() as c:
        before = c.execute(text("select count(*) from evidence.parameter_record")).scalar()
    assert before == 1

    _upgrade(db_url, "head")

    with part_migrated.begin() as c:
        after = c.execute(text("select count(*) from evidence.parameter_record")).scalar()
    assert after == before, "the upgrade dropped a row it should have kept"

    sid = _one_source(part_migrated)
    with part_migrated.begin() as c:
        c.execute(
            text(_RECORD),
            {"n": "after", "t": "reference_interval", "s": sid, "h": _hash("after")},
        )


def test_the_upgrade_does_not_open_the_column_to_anything(
    part_migrated: Engine, db_url: str
) -> None:
    _upgrade(db_url, "head")
    sid = _one_source(part_migrated)
    with pytest.raises(IntegrityError), part_migrated.begin() as c:
        c.execute(text(_RECORD), {"n": "junk", "t": "nonsense", "s": sid, "h": _hash("junk")})
