"""Demo endpoints for document import and review (SPEC §5, Phase 6).

Stateless: the browser sends the document text with every call, and ``/build`` re-imports it
before applying the decisions, so the server never trusts a result it did not produce. Nothing
is stored and the document is never logged. Demo mode only (made-up files): a clinical
deployment must keep PHI inside the hospital (REQ-091) and write review decisions to the audit
log, which this demo does not.
"""

from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from vp_ingest import (
    Action,
    CsvError,
    Decision,
    FhirError,
    ImportResult,
    ReviewError,
    build_patient,
    import_csv,
    import_fhir,
)
from vp_ingest.model import CRITICAL

MAX_DOCUMENT_CHARS = 2_000_000  # literal-ok: request size limit (resource guard, not clinical)


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    kind: Literal["fhir", "csv"]
    content: str = Field(max_length=MAX_DOCUMENT_CHARS)
    reference_date: date
    """Date the patient is being assessed on: ages and staleness are worked out from it."""
    stale_after_days: int = Field(ge=0)
    """Flag dated values older than this. No default: the user chooses (rule 6)."""


class DecisionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    candidate_id: str
    action: Action
    value: str | None = None
    unit: str | None = None
    reason: str = ""


class BuildRequest(ImportRequest):
    decisions: list[DecisionIn]


class IssueOut(BaseModel):
    code: str
    severity: str
    message: str


class CandidateOut(BaseModel):
    id: str
    name: str
    critical: bool
    value: str
    unit: str | None
    observed_on: date | None
    locator: str
    excerpt: str
    extraction: str
    confidence: float  # units-ok: dimensionless 0 to 1
    code: str | None
    issues: list[IssueOut]


class ConflictOut(BaseModel):
    name: str
    candidate_ids: list[str]
    message: str


class ImportResponse(BaseModel):
    document: str
    candidates: list[CandidateOut]
    conflicts: list[ConflictOut]
    unread: list[str]


class LogOut(BaseModel):
    candidate_id: str
    field: str
    action: str
    before: str
    after: str | None
    reason: str


class PatientOut(BaseModel):
    sex: str | None
    birth_date: date | None
    age_years: int | None
    # units-ok: JSON wire boundary, µmol/L named in the field
    creatinine_umol_l: float | None
    # units-ok: JSON wire boundary, kg named in the field
    weight_kg: float | None
    # units-ok: JSON wire boundary, cm named in the field
    height_cm: float | None
    allergies: list[str]
    medications: list[str]
    conditions: list[str]
    missing: list[str]
    log: list[LogOut]
    audit_note: str


def _import(req: ImportRequest) -> ImportResult:
    raw = req.content.encode()
    try:
        if req.kind == "fhir":
            return import_fhir(raw, req.filename, req.reference_date, req.stale_after_days)
        return import_csv(raw, req.filename, req.reference_date, req.stale_after_days)
    except (FhirError, CsvError) as e:
        raise HTTPException(422, str(e)) from e


def _out(res: ImportResult) -> ImportResponse:
    return ImportResponse(
        document=res.document,
        candidates=[
            CandidateOut(
                id=c.id,
                name=c.name.value,
                critical=c.name in CRITICAL,
                value=c.value,
                unit=c.unit,
                observed_on=c.observed_on,
                locator=c.source.locator,
                excerpt=c.source.excerpt,
                extraction=c.extraction,
                confidence=c.confidence,
                code=c.code,
                issues=[
                    IssueOut(code=i.code, severity=i.severity.value, message=i.message)
                    for i in c.issues
                ],
            )
            for c in res.candidates
        ],
        conflicts=[
            ConflictOut(name=x.name.value, candidate_ids=list(x.candidate_ids), message=x.message)
            for x in res.conflicts
        ],
        unread=list(res.unread),
    )


def router() -> APIRouter:
    r = APIRouter(prefix="/api/v1/demo/ingest", tags=["demo"])

    @r.post("/import")
    def do_import(req: ImportRequest) -> ImportResponse:
        return _out(_import(req))

    @r.post("/build")
    def build(req: BuildRequest) -> PatientOut:
        res = _import(req)
        ds = [Decision(d.candidate_id, d.action, d.value, d.unit, d.reason) for d in req.decisions]
        try:
            p = build_patient(res, ds, req.reference_date)
        except ReviewError as e:
            raise HTTPException(422, f"not ready: {e}") from e
        return PatientOut(
            sex=p.sex,
            birth_date=p.birth_date,
            age_years=p.age_years,
            creatinine_umol_l=p.creatinine_umol_l,
            weight_kg=p.weight_kg,
            height_cm=p.height_cm,
            allergies=list(p.allergies),
            medications=list(p.medications),
            conditions=list(p.conditions),
            missing=[m.value for m in p.missing],
            log=[
                LogOut(
                    candidate_id=e.candidate_id,
                    field=e.field.value,
                    action=e.action.value,
                    before=e.before,
                    after=e.after,
                    reason=e.reason,
                )
                for e in p.log
            ],
            audit_note=(
                "Demo mode: these review decisions are returned to you but not written to the "
                "audit log. A clinical deployment must store them (SPEC §5 step 5)."
            ),
        )

    return r
