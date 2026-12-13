"""Saved patients and runs: database rules (migration 0006).

Raw SQL on purpose: the rules must hold even if the API is buggy. Inputs and results are
arbitrary fixture JSON, not clinical data.

Covers: REQ-096, REQ-014
"""

import json
import uuid

import pytest
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

HASH = "a" * 64


def add_patient(c: Connection, label: str = "Bed 4 test") -> uuid.UUID:
    pid = uuid.uuid4()
    c.execute(
        text("INSERT INTO patient.patient (patient_id, label, created_by) VALUES (:p, :l, 'u')"),
        {"p": pid, "l": label},
    )
    return pid


def add_version(c: Connection, pid: uuid.UUID, version: int, note: str | None = None) -> None:
    c.execute(
        text(
            "INSERT INTO patient.version (patient_id, version, inputs, inputs_hash, change_note,"
            " created_by) VALUES (:p, :v, CAST(:i AS jsonb), :h, :n, 'u')"
        ),
        {"p": pid, "v": version, "i": json.dumps({"k": version}), "h": HASH, "n": note},
    )


def add_run(c: Connection, pid: uuid.UUID, version: int, grade: str = "D") -> uuid.UUID:
    rid = uuid.uuid4()
    c.execute(
        text(
            "INSERT INTO sim.run (run_id, patient_id, patient_version, kind, request, request_hash,"
            " snapshot_id, grade, result, created_by) VALUES (:r, :p, :v, 'clinician',"
            " '{}'::jsonb, :h, :h, :g, '{}'::jsonb, 'u')"
        ),
        {"r": rid, "p": pid, "v": version, "h": HASH, "g": grade},
    )
    return rid


def test_versions_must_follow_and_need_a_note(engine: Engine) -> None:
    with engine.begin() as c:
        pid = add_patient(c)
        add_version(c, pid, 1)
        add_version(c, pid, 2, "creatinine repeated")
    with pytest.raises(IntegrityError), engine.begin() as c:
        add_version(c, pid, 4, "skips 3")
    with pytest.raises(IntegrityError), engine.begin() as c:
        add_version(c, pid, 3)  # no change note
    with pytest.raises(IntegrityError), engine.begin() as c:
        add_version(c, add_patient(c), 2, "a new patient starts at 1")


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE patient.patient SET label = 'x'",
        "DELETE FROM patient.patient",
        "UPDATE patient.version SET change_note = 'x'",
        "DELETE FROM patient.version",
        "UPDATE sim.run SET grade = 'A'",
        "DELETE FROM sim.run",
        "TRUNCATE patient.patient CASCADE",
        "TRUNCATE patient.version CASCADE",
        "TRUNCATE sim.run",
    ],
)
def test_saved_data_is_immutable(engine: Engine, sql: str) -> None:
    with engine.begin() as c:
        pid = add_patient(c)
        add_version(c, pid, 1)
        add_run(c, pid, 1)
    with pytest.raises(IntegrityError), engine.begin() as c:
        c.execute(text(sql))


@pytest.mark.parametrize("label", ["", "   ", "x" * 41])
def test_label_length_checked(engine: Engine, label: str) -> None:
    with pytest.raises(IntegrityError), engine.begin() as c:
        add_patient(c, label)


def test_run_must_point_at_an_existing_version(engine: Engine) -> None:
    with engine.begin() as c:
        pid = add_patient(c)
        add_version(c, pid, 1)
    with pytest.raises(IntegrityError), engine.begin() as c:
        add_run(c, pid, 2)
    with pytest.raises(IntegrityError), engine.begin() as c:
        add_run(c, pid, 1, grade="E")


def test_app_role_can_only_read_and_add(engine: Engine) -> None:
    with engine.begin() as c:
        for table in ("patient.patient", "patient.version", "sim.run"):
            priv = {
                p: c.execute(
                    text("SELECT has_table_privilege('vp_app', :t, :p)"), {"t": table, "p": p}
                ).scalar_one()
                for p in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE")
            }
            assert priv == {
                "SELECT": True,
                "INSERT": True,
                "UPDATE": False,
                "DELETE": False,
                "TRUNCATE": False,
            }, table
