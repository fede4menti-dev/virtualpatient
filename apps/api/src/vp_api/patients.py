"""Saved patients and saved runs (SPEC §3 reproducibility, §11.3 Home, Patients, Reports).

Database deployments only, always behind login (never in the hosted demo: H-022).

* A patient is a local reference label plus versioned clinical inputs. The label is not an
  identifier store: names, NHS or hospital numbers, dates and e-mail addresses are refused
  (data minimisation, W-57). Direct identifiers stay in the hospital's own record.
* A new version is made for every change, with a change note. Nothing is edited or deleted
  through the API; the database rejects UPDATE and DELETE.
* A saved run stores the exact request, the full result and its reproducibility snapshot.
  ``replay`` re-runs the stored request and reports whether the numbers are identical
  (REQ-014).
* Every write is in one transaction with an audit-log row. Audit payloads hold ids and hashes
  only, never the inputs themselves.
"""

import json
import re
import uuid
from collections.abc import Callable, Iterator
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import Connection, Engine, text
from sqlalchemy.exc import IntegrityError

from vp_api.auth import Permission, Principal, require
from vp_api.clinician import (
    ClinicianEngine,
    ClinicianRequest,
    Exclusion,
)
from vp_api.demo import MAX_DOSES
from vp_api.tdm import TdmInput
from vp_core.canonical import canonical_hash
from vp_units.pydantic_types import Mass, MolarConcentration, Time

PREFIX = "/api/v1/patients"
LIST_LIMIT = 50  # literal-ok: patients shown on one page of the list
LABEL_MAX = 40  # literal-ok: matches the database check on patient.label
NOTE_MAX = 500  # literal-ok: change notes are a sentence or two

LABEL_HELP = (
    "Use a local reference such as 'Bed 4 test'. Names, NHS or hospital numbers, dates and "
    "e-mail addresses are not stored here: keep them in the hospital record."
)
# Six or more digits in a row (NHS and most hospital numbers), anything shaped like a date,
# or an e-mail address. A heuristic: it cannot spot a name, so the help text asks for none.
_IDENTIFIER = re.compile(
    r"\d(?:[\s-]?\d){5,}"  # literal-ok: six digits, spaces or dashes allowed between them
    r"|\b\d{1,4}[/.-]\d{1,2}[/.-]\d{1,4}\b"  # literal-ok: day, month and year field widths
    r"|@"
)


class PatientInputs(BaseModel):
    """What the doctor screen asks about the patient (same fields and units as the request)."""

    model_config = ConfigDict(extra="forbid")

    sex: Literal["female", "male"]
    age: Time
    creatinine: MolarConcentration
    exclusions: list[Exclusion]
    confirmed_none: bool


class RegimenInput(BaseModel):
    """The regimen part of a doctor-screen request."""

    model_config = ConfigDict(extra="forbid")

    drug: str = Field(min_length=1)
    route: Literal["iv_bolus", "iv_infusion", "oral"]
    infusion_duration: Time | None = None
    dose: Mass
    number_of_doses: Annotated[int, Field(ge=1, le=MAX_DOSES)]
    interval: Time | None = None
    tdm: TdmInput | None = None


class NewPatient(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(min_length=1, max_length=LABEL_MAX)
    inputs: PatientInputs

    @field_validator("label")
    @classmethod
    def _no_identifiers(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("the label is empty")
        if _IDENTIFIER.search(v):
            raise ValueError(f"the label looks like it holds an identifier. {LABEL_HELP}")
        return v


class NewVersion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    inputs: PatientInputs
    change_note: str = Field(min_length=1, max_length=NOTE_MAX)


class NewRun(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)
    regimen: RegimenInput


class PatientVersion(BaseModel):
    version: int
    inputs: dict[str, Any]
    inputs_hash: str
    change_note: str | None
    created_at: datetime
    created_by: str


class RunSummary(BaseModel):
    run_id: uuid.UUID
    patient_version: int
    drug: str
    route: str
    grade: str
    snapshot_id: str
    created_at: datetime
    created_by: str


class PatientSummary(BaseModel):
    patient_id: uuid.UUID
    label: str
    created_at: datetime
    created_by: str
    latest_version: int
    runs: int


class PatientDetail(BaseModel):
    patient_id: uuid.UUID
    label: str
    created_at: datetime
    created_by: str
    versions: list[PatientVersion]
    runs: list[RunSummary]


class SavedRun(BaseModel):
    run_id: uuid.UUID
    patient_id: uuid.UUID
    patient_version: int
    created_at: datetime
    created_by: str
    request: dict[str, Any]
    result: dict[str, Any]
    """Exactly as stored, in the result format of the version that saved it. Not re-validated
    against today's format, so older runs stay readable as the format grows."""


class InputsHash(BaseModel):
    inputs_hash: str
    """Canonical hash of the inputs, as stored on a version: equal hashes mean equal inputs."""


class Replay(BaseModel):
    run_id: uuid.UUID
    identical: bool
    """True when every number in the replayed result equals the stored one."""
    stored_snapshot_id: str
    replay_snapshot_id: str
    differences: list[str]
    """Top-level result fields that differ (empty when identical). The snapshot differs on its
    own when only the code version changed."""


def _role(p: Principal) -> str:
    return ",".join(sorted(r.value for r in p.roles))


def _audit(c: Connection, p: Principal, action: str, otype: str, oid: str, **payload: Any) -> None:  # noqa: ANN401
    c.execute(
        text(
            "INSERT INTO audit.log (actor, actor_role, action, object_type, object_id, payload)"
            " VALUES (:a, :r, :act, :ot, :oid, CAST(:p AS jsonb))"
        ),
        {
            "a": p.username,
            "r": _role(p),
            "act": action,
            "ot": otype,
            "oid": oid,
            "p": _json(payload),
        },
    )


def _json(v: object) -> str:
    return json.dumps(v, sort_keys=True, default=str, allow_nan=False)


def _inputs_json(i: PatientInputs) -> dict[str, Any]:
    return i.model_dump(mode="json")


def _versions(c: Connection, pid: uuid.UUID) -> list[PatientVersion]:
    rows = c.execute(
        text(
            "SELECT version, inputs, inputs_hash, change_note, created_at, created_by"
            " FROM patient.version WHERE patient_id = :p ORDER BY version"
        ),
        {"p": pid},
    ).mappings()
    return [PatientVersion(**r) for r in rows]


def _runs(c: Connection, pid: uuid.UUID) -> list[RunSummary]:
    rows = c.execute(
        text(
            "SELECT run_id, patient_version, request->>'drug' AS drug, request->>'route' AS route,"
            " grade, snapshot_id, created_at, created_by FROM sim.run WHERE patient_id = :p"
            " ORDER BY created_at DESC"
        ),
        {"p": pid},
    ).mappings()
    return [RunSummary(**r) for r in rows]


def _detail(c: Connection, pid: uuid.UUID) -> PatientDetail:
    row = (
        c.execute(
            text(
                "SELECT patient_id, label, created_at, created_by FROM patient.patient"
                " WHERE patient_id = :p"
            ),
            {"p": pid},
        )
        .mappings()
        .first()
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no such patient")
    return PatientDetail(**row, versions=_versions(c, pid), runs=_runs(c, pid))


def _result_differences(stored: dict[str, Any], replay: dict[str, Any]) -> list[str]:
    keys = sorted(set(stored) | set(replay))
    return [k for k in keys if k != "snapshot" and stored.get(k) != replay.get(k)]


def router(engine: Engine, clinician: ClinicianEngine | None) -> APIRouter:
    r = APIRouter(prefix=PREFIX, tags=["patients"])

    def conn() -> Iterator[Connection]:
        with engine.begin() as c:
            yield c

    reader: Callable[[Principal], Principal] = require(Permission.PATIENT_READ)
    writer: Callable[[Principal], Principal] = require(Permission.PATIENT_WRITE)

    @r.get("")
    def list_patients(
        _: Annotated[Principal, Depends(reader)], c: Annotated[Connection, Depends(conn)]
    ) -> list[PatientSummary]:
        rows = c.execute(
            text(
                "SELECT p.patient_id, p.label, p.created_at, p.created_by,"
                " (SELECT max(version) FROM patient.version v WHERE v.patient_id = p.patient_id)"
                " AS latest_version,"
                " (SELECT count(*) FROM sim.run s WHERE s.patient_id = p.patient_id) AS runs"
                " FROM patient.patient p ORDER BY p.created_at DESC LIMIT :n"
            ),
            {"n": LIST_LIMIT},
        ).mappings()
        return [PatientSummary(**row) for row in rows]

    @r.post("", status_code=status.HTTP_201_CREATED)
    def create_patient(
        body: NewPatient,
        p: Annotated[Principal, Depends(writer)],
        c: Annotated[Connection, Depends(conn)],
    ) -> PatientDetail:
        pid = uuid.uuid4()
        inputs = _inputs_json(body.inputs)
        h = canonical_hash(inputs)
        c.execute(
            text("INSERT INTO patient.patient (patient_id, label, created_by) VALUES (:p, :l, :b)"),
            {"p": pid, "l": body.label, "b": p.username},
        )
        c.execute(
            text(
                "INSERT INTO patient.version (patient_id, version, inputs, inputs_hash, created_by)"
                " VALUES (:p, 1, CAST(:i AS jsonb), :h, :b)"
            ),
            {"p": pid, "i": _json(inputs), "h": h, "b": p.username},
        )
        _audit(c, p, "patient.create", "patient", str(pid), version=1, inputs_hash=h)
        return _detail(c, pid)

    @r.post("/inputs-hash")
    def inputs_hash(body: PatientInputs, _: Annotated[Principal, Depends(reader)]) -> InputsHash:
        """Lets the screen tell whether its inputs match a saved version, without saving."""
        return InputsHash(inputs_hash=canonical_hash(_inputs_json(body)))

    @r.get("/{patient_id}")
    def get_patient(
        patient_id: uuid.UUID,
        _: Annotated[Principal, Depends(reader)],
        c: Annotated[Connection, Depends(conn)],
    ) -> PatientDetail:
        return _detail(c, patient_id)

    @r.post("/{patient_id}/versions", status_code=status.HTTP_201_CREATED)
    def new_version(
        patient_id: uuid.UUID,
        body: NewVersion,
        p: Annotated[Principal, Depends(writer)],
        c: Annotated[Connection, Depends(conn)],
    ) -> PatientDetail:
        current = _detail(c, patient_id)
        inputs = _inputs_json(body.inputs)
        h = canonical_hash(inputs)
        latest = current.versions[-1]
        if h == latest.inputs_hash:
            raise HTTPException(status.HTTP_409_CONFLICT, "nothing changed from the latest version")
        nxt = latest.version + 1
        try:
            c.execute(
                text(
                    "INSERT INTO patient.version (patient_id, version, inputs, inputs_hash,"
                    " change_note, created_by) VALUES (:p, :v, CAST(:i AS jsonb), :h, :n, :b)"
                ),
                {
                    "p": patient_id,
                    "v": nxt,
                    "i": _json(inputs),
                    "h": h,
                    "n": body.change_note.strip(),
                    "b": p.username,
                },
            )
        except IntegrityError as e:  # two people saving at once: the database keeps the order
            raise HTTPException(status.HTTP_409_CONFLICT, "someone saved a version first") from e
        _audit(c, p, "patient.version", "patient", str(patient_id), version=nxt, inputs_hash=h)
        return _detail(c, patient_id)

    _add_run_routes(r, conn, clinician)
    return r


ConnDep = Callable[[], Iterator[Connection]]


def _add_run_routes(r: APIRouter, conn: ConnDep, clinician: ClinicianEngine | None) -> None:
    """Saving, reading and replaying runs."""
    reader: Callable[[Principal], Principal] = require(Permission.PATIENT_READ)
    writer: Callable[[Principal], Principal] = require(Permission.PATIENT_WRITE)
    runner: Callable[[Principal], Principal] = require(Permission.SIMULATION_RUN)

    def need_engine() -> ClinicianEngine:
        if clinician is None:
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                "the simulation engine is not configured on this server (drug, physiology and "
                "equation bundles)",
            )
        return clinician

    @r.post("/{patient_id}/runs", status_code=status.HTTP_201_CREATED)
    def save_run(
        patient_id: uuid.UUID,
        body: NewRun,
        p: Annotated[Principal, Depends(writer)],
        _r: Annotated[Principal, Depends(runner)],
        c: Annotated[Connection, Depends(conn)],
    ) -> SavedRun:
        eng = need_engine()
        current = _detail(c, patient_id)
        match = [v for v in current.versions if v.version == body.version]
        if not match:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no such patient version")
        # The patient part comes from the stored version, never from the client.
        req = ClinicianRequest.model_validate(
            {**match[0].inputs, **body.regimen.model_dump(mode="json")}
        )
        result = eng.run(req)
        request_json = req.model_dump(mode="json")
        result_json = result.model_dump(mode="json")
        rid = uuid.uuid4()
        c.execute(
            text(
                "INSERT INTO sim.run (run_id, patient_id, patient_version, kind, request,"
                " request_hash, snapshot_id, grade, result, created_by) VALUES (:r, :p, :v,"
                " 'clinician', CAST(:q AS jsonb), :qh, :s, :g, CAST(:res AS jsonb), :b)"
            ),
            {
                "r": rid,
                "p": patient_id,
                "v": body.version,
                "q": _json(request_json),
                "qh": result.snapshot.request_hash,
                "s": result.snapshot.snapshot_id,
                "g": result.grade.value,
                "res": _json(result_json),
                "b": p.username,
            },
        )
        _audit(
            c,
            p,
            "sim.run.save",
            "run",
            str(rid),
            patient_id=str(patient_id),
            patient_version=body.version,
            snapshot_id=result.snapshot.snapshot_id,
        )
        return _saved(c, rid)

    def _saved(c: Connection, rid: uuid.UUID) -> SavedRun:
        row = (
            c.execute(
                text(
                    "SELECT run_id, patient_id, patient_version, created_at, created_by, request,"
                    " result FROM sim.run WHERE run_id = :r"
                ),
                {"r": rid},
            )
            .mappings()
            .first()
        )
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no such run")
        return SavedRun(**row)

    @r.get("/runs/{run_id}")
    def get_run(
        run_id: uuid.UUID,
        _: Annotated[Principal, Depends(reader)],
        c: Annotated[Connection, Depends(conn)],
    ) -> SavedRun:
        return _saved(c, run_id)

    @r.post("/runs/{run_id}/replay")
    def replay(
        run_id: uuid.UUID,
        p: Annotated[Principal, Depends(runner)],
        _r: Annotated[Principal, Depends(reader)],
        c: Annotated[Connection, Depends(conn)],
    ) -> Replay:
        eng = need_engine()
        row = (
            c.execute(text("SELECT request, result FROM sim.run WHERE run_id = :r"), {"r": run_id})
            .mappings()
            .first()
        )
        if row is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "no such run")
        again = eng.run(ClinicianRequest.model_validate(row["request"])).model_dump(mode="json")
        stored: dict[str, Any] = row["result"]
        diff = _result_differences(stored, again)
        out = Replay(
            run_id=run_id,
            identical=not diff,
            stored_snapshot_id=stored["snapshot"]["snapshot_id"],
            replay_snapshot_id=again["snapshot"]["snapshot_id"],
            differences=diff,
        )
        _audit(c, p, "sim.run.replay", "run", str(run_id), identical=out.identical)
        return out
