"""Demo endpoint: HLA hypersensitivity check from CPIC tables (vp_immune.hla, A-0041)."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict

from vp_immune import DRUGS, Hla, assess

ALLELES = ("HLA-B*15:02", "HLA-A*31:01")


class HlaRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    drug: str
    genotypes: dict[str, Hla]
    """Allele name to result; an allele left out counts as not tested."""


class RecommendationOut(BaseModel):
    text: str
    classification: str


class HlaResponse(BaseModel):
    drug: str
    status: str
    genotype_row: str | None
    implication: str | None
    recommendations: list[RecommendationOut]
    reactions: list[str]
    hypersensitivity_type: str
    notes: list[str]
    source: str
    source_locator: str
    grade: str
    grade_note: str


def router() -> APIRouter:
    r = APIRouter(prefix="/api/v1/demo/hla", tags=["demo"])

    @r.get("/drugs")
    def drugs() -> dict[str, list[str]]:
        return {"drugs": list(DRUGS), "alleles": list(ALLELES)}

    @r.post("/assess")
    def do_assess(req: HlaRequest) -> HlaResponse:
        unknown = set(req.genotypes) - set(ALLELES)
        if unknown:
            raise HTTPException(422, f"alleles not covered: {sorted(unknown)}")
        try:
            a = assess(req.drug, req.genotypes)
        except KeyError as e:
            raise HTTPException(422, str(e)) from e
        return HlaResponse(
            drug=a.drug,
            status=a.status,
            genotype_row=a.genotype_row,
            implication=a.implication,
            recommendations=[
                RecommendationOut(text=x.text, classification=x.classification)
                for x in a.recommendations
            ],
            reactions=list(a.reactions),
            hypersensitivity_type=a.hypersensitivity_type,
            notes=list(a.notes),
            source=a.source,
            source_locator=a.source_locator,
            grade="D",
            grade_note=(
                "Guideline text copied by one person (draft, unverified); needs a second "
                "person to check it against the guideline before any clinical use."
            ),
        )

    return r
