"""Clinician review of imported fields, and building the patient from the decisions (SPEC §5).

Rules, enforced here so no screen can skip them:

* every candidate for a critical field (sex, birth date, creatinine) needs a decision;
* a single-valued field ends with at most one accepted value, so conflicts must be resolved
  by rejecting the other values;
* a value with a blocking issue cannot be accepted as it is: edit it or reject it;
* nothing is imputed: a missing field stays missing and the doctor types it in.

Every decision is returned in ``log`` so the caller can write it to the audit trail.
"""

from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum

from vp_ingest.checks import conflicts, normalise, staleness
from vp_ingest.model import (
    CRITICAL,
    SINGLE_VALUED,
    Candidate,
    FieldName,
    ImportResult,
    Issue,
    Severity,
)


def finish(
    document: str,
    cands: list[Candidate],
    unread: list[str],
    reference: date,
    stale_after_days: int,
) -> ImportResult:
    """Normalise units, flag stale values and find conflicts."""
    if stale_after_days < 0:
        raise ValueError("stale_after_days must be zero or more")
    done = []
    for c in cands:
        value, unit, issues = normalise(c.name, c.value, c.unit)
        c2 = replace(c, value=value, unit=unit, issues=(*c.issues, *issues))
        done.append(staleness(c2, reference, stale_after_days))
    return ImportResult(document, tuple(done), tuple(conflicts(done)), tuple(unread))


class Action(StrEnum):
    ACCEPT = "accept"
    EDIT = "edit"
    REJECT = "reject"


@dataclass(frozen=True)
class Decision:
    candidate_id: str
    action: Action
    value: str | None = None
    """New value for EDIT."""
    unit: str | None = None
    """New unit for EDIT (measured fields)."""
    reason: str = ""


@dataclass(frozen=True)
class LogEntry:
    candidate_id: str
    field: FieldName
    action: Action
    before: str
    after: str | None
    reason: str


@dataclass(frozen=True)
class ReviewedPatient:
    """What the clinician confirmed. Missing fields are None and listed in ``missing``."""

    sex: str | None
    birth_date: date | None
    age_years: int | None
    """Completed years on the reference date."""
    creatinine_umol_l: float | None  # units-ok: µmol/L, named in the field
    weight_kg: float | None  # units-ok: kg, named in the field
    height_cm: float | None  # units-ok: cm, named in the field
    allergies: tuple[str, ...]
    medications: tuple[str, ...]
    conditions: tuple[str, ...]
    missing: tuple[FieldName, ...]
    log: tuple[LogEntry, ...]


class ReviewError(ValueError):
    """The decisions do not yet allow a patient to be built; the message says what is left."""


def _completed_years(born: date, on: date) -> int:
    had_birthday = (on.month, on.day) >= (born.month, born.day)
    return on.year - born.year - (0 if had_birthday else 1)


def _apply(c: Candidate, d: Decision, problems: list[str]) -> Candidate | None:
    if d.action is Action.REJECT:
        return None
    if d.action is Action.EDIT:
        if d.value is None:
            problems.append(f"{c.id}: an edit needs a new value")
            return None
        value, unit, issues = normalise(c.name, d.value, d.unit)
        c = replace(c, value=value, unit=unit, issues=tuple(issues), extraction="edited")
    if any(i.severity is Severity.BLOCKING for i in c.issues):
        msgs = "; ".join(i.message for i in c.issues if i.severity is Severity.BLOCKING)
        problems.append(f"{c.id} ({c.name.value}) cannot be accepted as it is: {msgs}")
        return None
    return c


def build_patient(
    result: ImportResult, decisions: list[Decision], reference: date
) -> ReviewedPatient:
    """Apply the clinician's decisions, or raise ReviewError listing everything still open."""
    by_id = {c.id: c for c in result.candidates}
    seen: set[str] = set()
    problems: list[str] = []
    for d in decisions:
        if d.candidate_id not in by_id:
            problems.append(f"unknown field id {d.candidate_id!r}")
        elif d.candidate_id in seen:
            problems.append(f"{d.candidate_id}: decided twice")
        seen.add(d.candidate_id)
    for c in result.candidates:
        if c.name in CRITICAL and c.id not in seen:
            problems.append(f"{c.id} ({c.name.value}) has not been reviewed")
    decided = {d.candidate_id: d for d in decisions if d.candidate_id in by_id}
    kept: list[Candidate] = []
    log: list[LogEntry] = []
    for cid, d in decided.items():
        c = by_id[cid]
        after = _apply(c, d, problems)
        if after is not None:
            kept.append(after)
        log.append(
            LogEntry(
                cid,
                c.name,
                d.action,
                f"{c.value} {c.unit or ''}".strip(),
                None if after is None else f"{after.value} {after.unit or ''}".strip(),
                d.reason,
            )
        )
    for name in SINGLE_VALUED:
        vals = {(c.value, c.unit) for c in kept if c.name is name}
        if len(vals) > 1:
            problems.append(f"{name.value}: {len(vals)} different values accepted; keep one")
    allergies = [c.value for c in kept if c.name is FieldName.ALLERGY]
    if "none" in allergies and len(set(allergies)) > 1:
        problems.append("allergy: 'no known allergies' accepted together with an allergy")
    if problems:
        raise ReviewError("; ".join(problems))

    def one(name: FieldName) -> Candidate | None:
        return next((c for c in kept if c.name is name), None)

    sex, born, cr, wt, ht = (one(n) for n in SINGLE_VALUED_ORDER)
    born_d = date.fromisoformat(born.value) if born else None
    age = _completed_years(born_d, reference) if born_d else None
    return ReviewedPatient(
        sex=sex.value if sex else None,
        birth_date=born_d,
        age_years=age,
        creatinine_umol_l=float(cr.value) if cr else None,
        weight_kg=float(wt.value) if wt else None,
        height_cm=float(ht.value) if ht else None,
        allergies=tuple(a for a in allergies if a != "none"),
        medications=tuple(c.value for c in kept if c.name is FieldName.MEDICATION),
        conditions=tuple(c.value for c in kept if c.name is FieldName.CONDITION),
        missing=tuple(n for n in SINGLE_VALUED_ORDER if one(n) is None and n in CRITICAL),
        log=tuple(log),
    )


SINGLE_VALUED_ORDER = (
    FieldName.SEX,
    FieldName.BIRTH_DATE,
    FieldName.CREATININE,
    FieldName.WEIGHT,
    FieldName.HEIGHT,
)

__all__ = [
    "Action",
    "Decision",
    "Issue",
    "LogEntry",
    "ReviewError",
    "ReviewedPatient",
    "build_patient",
    "finish",
]
