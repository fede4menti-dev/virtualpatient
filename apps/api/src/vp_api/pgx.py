"""CYP2D6 phenotype preview: POST /api/v1/demo/pgx/cyp2d6 (demo mode only).

Takes a diplotype typed into the Patient Builder (no identifiers, nothing stored) and returns
the activity score, phenotype and working from the CPIC/DPWG 2020 consensus draft records.
Every answer is at best grade C until those records are verified by two people.

``status`` is ``ok``, ``unknown_allele`` (no activity value on record: no phenotype, never a
guess) or ``invalid`` (the text is not a diplotype the translator accepts).
"""

from pathlib import Path
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field

from vp_core import Grade, GradeReason
from vp_evidence.drafts import load_bundle
from vp_patient.coefficients import DraftBundleSource
from vp_patient.pgx import CITATION, UnknownAlleleError, cyp2d6_phenotype

MAX_DIPLOTYPE_LENGTH = 40  # literal-ok: request-size limit


class PgxRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    diplotype: str = Field(min_length=1, max_length=MAX_DIPLOTYPE_LENGTH)


class PgxRecord(BaseModel):
    key: str
    check: str
    source_locator: str
    citation_doi: str
    note: str | None


class PgxResponse(BaseModel):
    status: Literal["ok", "unknown_allele", "invalid"]
    message: str | None = None
    diplotype: str | None = None
    activity_score: str | None = None
    score_is_exact: bool | None = None
    phenotype: str | None = None
    possible: list[str] = []
    working: str | None = None
    grade: Grade | None = None
    grade_reasons: list[GradeReason] = []
    citation: str = CITATION
    records: list[PgxRecord] = []
    bundle_id: str
    bundle_hash: str


def router(bundle_path: Path) -> APIRouter:
    bundle = load_bundle(bundle_path)
    src = DraftBundleSource(bundle)
    by_id = {r.record_id: r for r in bundle.records}
    r = APIRouter(prefix="/api/v1/demo/pgx", tags=["demo"])

    @r.post("/cyp2d6")
    def cyp2d6(req: PgxRequest) -> PgxResponse:
        bid, bhash = bundle.bundle_id, bundle.hash
        try:
            res = cyp2d6_phenotype(req.diplotype, src)
        except UnknownAlleleError as e:
            return PgxResponse(
                status="unknown_allele", message=str(e), bundle_id=bid, bundle_hash=bhash
            )
        except ValueError as e:
            return PgxResponse(status="invalid", message=str(e), bundle_id=bid, bundle_hash=bhash)
        recs = [by_id[ref.record_id] for ref in res.records]
        return PgxResponse(
            status="ok",
            diplotype=res.diplotype,
            activity_score=res.activity_score,
            score_is_exact=res.score_is_exact,
            phenotype=res.phenotype.value if res.phenotype else None,
            possible=[p.value for p in res.possible],
            working=res.working,
            grade=res.ceiling.grade,
            grade_reasons=list(res.ceiling.reasons),
            records=[
                PgxRecord(
                    key=x.key,
                    check=x.check.value,
                    source_locator=x.source_locator,
                    citation_doi=bundle.source(x.source).identifier,
                    note=x.note,
                )
                for x in recs
            ],
            bundle_id=bid,
            bundle_hash=bhash,
        )

    return r
