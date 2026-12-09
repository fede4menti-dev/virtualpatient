"""Database-level integrity tests (P0-07, P0-08, P0-09, P0-12).

These go through raw SQL on purpose: the rules must hold even if application code is buggy.
All records are test fixtures with arbitrary values, not evidence.
"""

import hashlib
import itertools
import json
import uuid
from typing import Any

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from vp_db import downgrade_to_base, upgrade_to_head

LICENCE = "test-fixture-licence"


def seed_source(c: Connection) -> uuid.UUID:
    c.execute(
        text(
            "INSERT INTO evidence.licence (licence_id, name, url, terms_summary, allows_storage,"
            " allows_redistribution, share_alike) VALUES (:l, 'Test', 'https://example.invalid',"
            " 'test only', true, true, false) ON CONFLICT DO NOTHING"
        ),
        {"l": LICENCE},
    )
    sid = uuid.uuid4()
    c.execute(
        text(
            "INSERT INTO evidence.source (source_id, kind, identifier, title, licence_id)"
            " VALUES (:s, 'test_fixture', :i, 'Fixture', :l)"
        ),
        {"s": sid, "i": str(sid), "l": LICENCE},
    )
    return sid


def add_record(
    c: Connection,
    source_id: uuid.UUID,
    *,
    record_id: uuid.UUID | None = None,
    version: int = 1,
    dosing_critical: bool = True,
    extracted_by: str = "alice",
    change_note: str | None = None,
) -> uuid.UUID:
    rid = record_id or uuid.uuid4()
    payload: dict[str, Any] = {"rid": str(rid), "v": version}
    c.execute(
        text(
            "INSERT INTO evidence.parameter_record (record_id, version, name, entity_type,"
            " entity_ref, value_kind, value, unit, dimension, population, source_id,"
            " source_locator, extraction_method, extracted_by, dosing_critical, is_fixture,"
            " change_note, content_hash) VALUES (:r, :v, 'test_param', 'other', 'fixture',"
            " 'point', 1.5, 'mg', '[mass]', '{}'::jsonb, :s, 'Table 1', 'manual', :by, :dc,"
            " true, :note, :h)"
        ),
        {
            "r": rid,
            "v": version,
            "s": source_id,
            "by": extracted_by,
            "dc": dosing_critical,
            "note": change_note,
            "h": hashlib.sha256(json.dumps(payload).encode()).hexdigest(),
        },
    )
    return rid


def act(c: Connection, rid: uuid.UUID, actor: str, action: str, comment: str | None = None) -> None:
    c.execute(
        text(
            "INSERT INTO evidence.verification_event (record_id, version, actor, action, comment)"
            " VALUES (:r, 1, :a, CAST(:act AS evidence.verification_action), :c)"
        ),
        {"r": rid, "a": actor, "act": action, "c": comment},
    )


def status(c: Connection, rid: uuid.UUID, version: int = 1) -> str:
    return str(
        c.execute(
            text("SELECT status FROM evidence.record_status WHERE record_id=:r AND version=:v"),
            {"r": rid, "v": version},
        ).scalar_one()
    )


# ---------------- migrations ----------------


def test_migrations_up_down_up(db_url: str) -> None:
    upgrade_to_head(db_url)
    downgrade_to_base(db_url)
    upgrade_to_head(db_url)


# ---------------- evidence: immutability and versioning ----------------


def test_records_are_immutable(engine: Engine) -> None:
    with engine.begin() as c:
        rid = add_record(c, seed_source(c))
    for sql in (
        "UPDATE evidence.parameter_record SET value = 2 WHERE record_id = :r",
        "DELETE FROM evidence.parameter_record WHERE record_id = :r",
    ):
        with pytest.raises(IntegrityError), engine.begin() as c:
            c.execute(text(sql), {"r": rid})
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(text("TRUNCATE evidence.parameter_record CASCADE"))


def test_new_version_must_follow_previous(engine: Engine) -> None:
    with engine.begin() as c:
        src = seed_source(c)
        rid = add_record(c, src)
        add_record(c, src, record_id=rid, version=2, change_note="corrected unit")
    with pytest.raises(IntegrityError), engine.begin() as c:
        add_record(c, src, record_id=rid, version=4, change_note="skip")
    with pytest.raises(IntegrityError), engine.begin() as c:
        add_record(c, src, record_id=rid, version=3)  # change note required
    with pytest.raises(IntegrityError), engine.begin() as c:
        add_record(c, src, version=2, change_note="x")  # new record must start at 1


def test_record_requires_source_locator_and_hash(engine: Engine) -> None:
    with engine.begin() as c:
        src = seed_source(c)
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO evidence.parameter_record (record_id, version, name, entity_type,"
                " entity_ref, value_kind, value, unit, dimension, population, source_id,"
                " source_locator, extraction_method, extracted_by, dosing_critical,"
                " content_hash) VALUES (:r, 1, 'x', 'other', 'f', 'point', 1, 'mg', '[mass]',"
                " '{}', :s, '  ', 'manual', 'alice', false, :h)"
            ),
            {"r": uuid.uuid4(), "s": src, "h": "0" * 64},
        )


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-Infinity"])
def test_non_finite_values_rejected(engine: Engine, bad: str) -> None:
    with engine.begin() as c:
        src = seed_source(c)
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO evidence.parameter_record (record_id, version, name, entity_type,"
                " entity_ref, value_kind, value, unit, dimension, population, source_id,"
                " source_locator, extraction_method, extracted_by, dosing_critical,"
                " content_hash) VALUES (:r, 1, 'x', 'other', 'f', 'point', CAST(:v AS float8),"
                " 'mg', '[mass]', '{}', :s, 'T1', 'manual', 'alice', false, :h)"
            ),
            {"r": uuid.uuid4(), "s": src, "v": bad, "h": "0" * 64},
        )


# ---------------- evidence: verification workflow ----------------


def test_two_person_rule_enforced_in_db(engine: Engine) -> None:
    with engine.begin() as c:
        rid = add_record(c, seed_source(c), dosing_critical=True, extracted_by="alice")
    with pytest.raises(IntegrityError, match="two-person rule"), engine.begin() as c:
        act(c, rid, "alice", "verify")
    with engine.begin() as c:
        assert status(c, rid) == "unverified"
        act(c, rid, "bob", "verify")
        assert status(c, rid) == "verified"


def test_non_critical_can_be_self_checked(engine: Engine) -> None:
    with engine.begin() as c:
        rid = add_record(c, seed_source(c), dosing_critical=False, extracted_by="alice")
        act(c, rid, "alice", "verify")
        assert status(c, rid) == "verified"


def test_dispute_resets_verification(engine: Engine) -> None:
    with engine.begin() as c:
        rid = add_record(c, seed_source(c))
        act(c, rid, "bob", "verify")
        act(c, rid, "carol", "dispute", "value looks like the 10 mg arm, not 100 mg")
        assert status(c, rid) == "disputed"
    with pytest.raises(IntegrityError, match="disputed"), engine.begin() as c:
        act(c, rid, "bob", "verify")
    with engine.begin() as c:
        act(c, rid, "bob", "resolve", "checked: correct arm")
        assert status(c, rid) == "unverified"  # must be re-verified after a dispute
        act(c, rid, "dave", "verify")
        assert status(c, rid) == "verified"


def test_comment_required_for_dispute(engine: Engine) -> None:
    with engine.begin() as c:
        rid = add_record(c, seed_source(c))
    with pytest.raises(IntegrityError), engine.begin() as c:
        act(c, rid, "carol", "dispute")


def test_resolve_needs_dispute(engine: Engine) -> None:
    with engine.begin() as c:
        rid = add_record(c, seed_source(c))
    with pytest.raises(IntegrityError, match="not disputed"), engine.begin() as c:
        act(c, rid, "bob", "resolve", "nothing to resolve")


def test_deprecated_is_terminal(engine: Engine) -> None:
    with engine.begin() as c:
        rid = add_record(c, seed_source(c))
        act(c, rid, "bob", "verify")
        act(c, rid, "carol", "deprecate", "superseded by newer study")
        assert status(c, rid) == "deprecated"
    with pytest.raises(IntegrityError, match="deprecated"), engine.begin() as c:
        act(c, rid, "bob", "verify")


def test_verification_events_append_only(engine: Engine) -> None:
    with engine.begin() as c:
        rid = add_record(c, seed_source(c))
        act(c, rid, "bob", "verify")
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(text("DELETE FROM evidence.verification_event"))
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(text("UPDATE evidence.verification_event SET actor = 'alice'"))


# ---------------- audit log ----------------


def audit(c: Connection, action: str = "record.create", **payload: object) -> None:
    c.execute(
        text(
            "INSERT INTO audit.log (actor, actor_role, action, object_type, object_id, payload)"
            " VALUES ('alice', 'curator', :a, 'parameter_record', 'x', CAST(:p AS jsonb))"
        ),
        {"a": action, "p": json.dumps(payload)},
    )


def test_audit_chain_built_by_db(engine: Engine) -> None:
    with engine.begin() as c:
        for i in range(5):
            audit(c, n=i)
        rows = c.execute(text("SELECT seq, prev_hash, hash FROM audit.log ORDER BY seq")).all()
        assert [r.seq for r in rows] == [1, 2, 3, 4, 5]
        assert rows[0].prev_hash == "0" * 64
        for a, b in itertools.pairwise(rows):
            assert b.prev_hash == a.hash
        assert c.execute(text("SELECT audit.verify_chain()")).scalar_one() is None


def test_client_cannot_forge_seq_or_hash(engine: Engine) -> None:
    with engine.begin() as c:
        c.execute(
            text(
                "INSERT INTO audit.log (seq, at, actor, actor_role, action, object_type,"
                " object_id, prev_hash, hash) VALUES (99, '2000-01-01', 'mallory', 'admin',"
                " 'x', 'y', 'z', :h, :h)"
            ),
            {"h": "f" * 64},
        )
        row = c.execute(text("SELECT seq, hash, at FROM audit.log")).one()
        assert row.seq == 1
        assert row.hash != "f" * 64
        assert row.at.year > 2000


def test_audit_update_delete_truncate_rejected(engine: Engine) -> None:
    with engine.begin() as c:
        audit(c)
    for sql in (
        "UPDATE audit.log SET actor = 'mallory'",
        "DELETE FROM audit.log",
        "TRUNCATE audit.log",
    ):
        with pytest.raises(DBAPIError, match="append-only"), engine.begin() as c:
            c.execute(text(sql))


def test_tampering_detected(engine: Engine) -> None:
    with engine.begin() as c:
        for i in range(4):
            audit(c, n=i)
    # Simulate an attacker with superuser rights who disables the guard trigger.
    with engine.begin() as c:
        c.execute(text("ALTER TABLE audit.log DISABLE TRIGGER log_immutable"))
        c.execute(text("UPDATE audit.log SET payload = '{\"n\": 999}' WHERE seq = 3"))
        c.execute(text("ALTER TABLE audit.log ENABLE TRIGGER log_immutable"))
        assert c.execute(text("SELECT audit.verify_chain()")).scalar_one() == 3


def test_app_role_privileges(engine: Engine) -> None:
    with engine.begin() as c:
        priv = {
            p: c.execute(
                text("SELECT has_table_privilege('vp_app', 'audit.log', :p)"), {"p": p}
            ).scalar_one()
            for p in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
        }
    assert priv == {
        "SELECT": True,
        "INSERT": True,
        "UPDATE": False,
        "DELETE": False,
        "TRUNCATE": False,
    }
