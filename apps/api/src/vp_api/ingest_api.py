"""Demo endpoints for document import and review (SPEC §5, Phase 6).

Stateless: the browser sends the document text with every call, and ``/build`` re-imports it
before applying the decisions, so the server never trusts a result it did not produce. Nothing
is stored and the document is never logged. Demo mode only (made-up files): a clinical
deployment must keep PHI inside the hospital (REQ-091) and write review decisions to the audit
log, which this demo does not.
"""

import base64
import binascii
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
    PdfError,
    ReviewError,
    build_patient,
    import_csv,
    import_fhir,
    import_pdf,
    render_pages,
)
from vp_ingest.model import CRITICAL
from vp_ingest.pdf_text import MAX_BYTES

MAX_DOCUMENT_CHARS = 4 * MAX_BYTES // 3 + 4  # base64 of the largest PDF read (resource guard)
# How many values one person can actually review in one sitting. A 20,000-observation bundle
# built a page two million pixels tall where a single click took thirteen seconds, and the
# review could never be finished (docs/FAULT_LIST.md F-070). Not a clinical number: it is the
# point past which this screen stops being a review.
MAX_CANDIDATES = 200  # literal-ok: review-size limit, not a clinical value


class ImportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    filename: str = Field(min_length=1, max_length=255)
    kind: Literal["fhir", "csv", "pdf"]
    content: str = Field(max_length=MAX_DOCUMENT_CHARS)
    """The file's text for FHIR and CSV; the file's bytes as base64 for PDF."""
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


class BoxOut(BaseModel):
    """Where on a PDF page the value was read, in PDF points from the page's top left."""

    page: int
    x0: float  # units-ok: PDF points (page coordinate)
    top: float  # units-ok: PDF points
    x1: float  # units-ok: PDF points
    bottom: float  # units-ok: PDF points


class PageOut(BaseModel):
    number: int
    width: float  # units-ok: PDF points
    height: float  # units-ok: PDF points
    image: str
    """PNG as a data URL, for the review screen. Never stored or logged."""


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
    box: BoxOut | None = None


class ConflictOut(BaseModel):
    name: str
    candidate_ids: list[str]
    message: str


class ImportResponse(BaseModel):
    document: str
    candidates: list[CandidateOut]
    conflicts: list[ConflictOut]
    unread: list[str]
    pages: list[PageOut] = []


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


def _bytes(req: ImportRequest) -> bytes:
    if req.kind != "pdf":
        return req.content.encode()
    try:
        return base64.b64decode(req.content, validate=True)
    except (binascii.Error, ValueError) as e:
        raise HTTPException(422, "the PDF was not sent as base64") from e


def _import(req: ImportRequest) -> ImportResult:
    raw = _bytes(req)
    try:
        if req.kind == "pdf":
            return import_pdf(raw, req.filename, req.reference_date, req.stale_after_days)
        if req.kind == "fhir":
            return import_fhir(raw, req.filename, req.reference_date, req.stale_after_days)
        return import_csv(raw, req.filename, req.reference_date, req.stale_after_days)
    except (FhirError, CsvError, PdfError) as e:
        raise HTTPException(422, str(e)) from e


def _check_size(res: ImportResult) -> None:
    """Refuse a file that cannot be reviewed, before a page is built from it."""
    found = len(res.candidates)
    if found > MAX_CANDIDATES:
        raise HTTPException(
            422,
            f"this file holds {found:,} values to review. This screen takes up to "
            f"{MAX_CANDIDATES} at a time, so that every one of them can be looked at. "
            "Split the file, or narrow it to the values you need.",
        )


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
                box=None
                if c.source.box is None
                else BoxOut(
                    page=c.source.box.page,
                    x0=c.source.box.x0,
                    top=c.source.box.top,
                    x1=c.source.box.x1,
                    bottom=c.source.box.bottom,
                ),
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
        res = _import(req)
        _check_size(res)
        out = _out(res)
        if req.kind == "pdf":
            out.pages = [
                PageOut(
                    number=p.number,
                    width=p.width,
                    height=p.height,
                    image="data:image/png;base64," + base64.b64encode(p.png).decode(),
                )
                for p in render_pages(_bytes(req))
            ]
        return out

    @r.post("/build")
    def build(req: BuildRequest) -> PatientOut:
        res = _import(req)
        _check_size(res)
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
