"""Helpers for tests that need evidence fixtures in a real database.

Everything inserted here is marked ``is_fixture`` and uses source kind ``test_fixture``, so it
can never enter a non-test KB snapshot. Values are arbitrary, not evidence.
"""

import hashlib
import json
import uuid
from typing import Any

from sqlalchemy import Connection, text

FIXTURE_LICENCE = "test-fixture-licence"


def seed_source(c: Connection) -> uuid.UUID:
    c.execute(
        text(
            "INSERT INTO evidence.licence (licence_id, name, url, terms_summary, allows_storage,"
            " allows_redistribution, share_alike) VALUES (:l, 'Test', 'https://example.invalid',"
            " 'test only', true, true, false) ON CONFLICT DO NOTHING"
        ),
        {"l": FIXTURE_LICENCE},
    )
    sid = uuid.uuid4()
    c.execute(
        text(
            "INSERT INTO evidence.source (source_id, kind, identifier, title, licence_id)"
            " VALUES (:s, 'test_fixture', :i, 'Fixture', :l)"
        ),
        {"s": sid, "i": str(sid), "l": FIXTURE_LICENCE},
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
    name: str = "test_param",
    entity_type: str = "other",
    entity_ref: str = "fixture",
    value: str = "1.5",
    unit: str = "mg",
    dimension: str = "[mass]",
    population: dict[str, Any] | None = None,
    is_fixture: bool = True,
    extraction_method: str = "manual",
) -> uuid.UUID:
    """Insert a point-value record. ``value`` is passed as text to keep floats out of the API."""
    rid = record_id or uuid.uuid4()
    pop = {"scope": "fixture"} if population is None else population
    content = {"rid": str(rid), "v": version, "value": value, "unit": unit, "pop": pop}
    c.execute(
        text(
            "INSERT INTO evidence.parameter_record (record_id, version, name, entity_type,"
            " entity_ref, value_kind, value, unit, dimension, population, source_id,"
            " source_locator, extraction_method, extracted_by, dosing_critical, is_fixture,"
            " change_note, content_hash) VALUES (:r, :v, :name, :et, :er, 'point',"
            " CAST(:val AS float8), :unit, :dim, CAST(:pop AS jsonb), :s, 'Table 1', :em,"
            " :by, :dc, :fx, :note, :h)"
        ),
        {
            "r": rid,
            "v": version,
            "name": name,
            "et": entity_type,
            "er": entity_ref,
            "val": value,
            "unit": unit,
            "dim": dimension,
            "pop": json.dumps(pop),
            "s": source_id,
            "by": extracted_by,
            "em": extraction_method,
            "dc": dosing_critical,
            "fx": is_fixture,
            "note": change_note,
            "h": hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest(),
        },
    )
    return rid


def act(
    c: Connection,
    rid: uuid.UUID,
    actor: str,
    action: str,
    comment: str | None = None,
    *,
    version: int = 1,
) -> None:
    c.execute(
        text(
            "INSERT INTO evidence.verification_event (record_id, version, actor, action, comment)"
            " VALUES (:r, :v, :a, CAST(:act AS evidence.verification_action), :c)"
        ),
        {"r": rid, "v": version, "a": actor, "act": action, "c": comment},
    )
