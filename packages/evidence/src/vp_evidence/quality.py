"""Evidence quality grade for a KB record (Q7, product owner 2026-12-10; expert review pending).

Each axis is scored 1 (strongest) to 4 (weakest). The overall grade is the WORST axis, so one
weak link cannot be averaged away. Some integrity findings exclude a source outright.

Methodology (product owner, Q4 2026-12-09: method and limitations decide conflicts):
  study_design          1 regulatory review, meta-analysis or RCT; 2 prospective clinical PK
                        study; 3 retrospective or small study; 4 in vitro, animal, case report.
  population_match      1 same population; 2 close (e.g. adjacent age band); 3 partial
                        (healthy vs mild impairment); 4 different population used as proxy.
  extraction_precision  1 value stated in text or table; 2 derived by a stated calculation;
                        3 digitised from a figure; 4 estimated or inferred.

Standing in the wider literature (product owner, Q7 2026-12-10):
  corroboration         1 replicated by independent groups; 2 consistent with other sources
                        (intervals overlap); 3 isolated (no comparable source); 4 contradicts
                        the body of evidence without an explained reason (e.g. population).
  independence          1 confirmed by an independent group/institution; 2 confirmed only by the
                        same group; 3 not yet confirmed; 4 only confirmed by studies sharing
                        authors and funding with it.

Trustworthiness, from checkable signals (not author or institution prestige):
  * retracted                 -> source EXCLUDED (cannot be used at all)
  * expression of concern     -> trust score 4
  * not peer reviewed (preprint, conference abstract) -> trust score at best 3
  * conflict of interest undisclosed where one exists -> trust score at best 3
  * reviewed by a regulator (FDA/EMA/MHRA review)     -> trust score 1
"""

from enum import IntEnum, StrEnum

from pydantic import BaseModel, ConfigDict


class Score(IntEnum):
    STRONG = 1
    GOOD = 2
    LIMITED = 3
    WEAK = 4


class PublicationStatus(StrEnum):
    REGULATORY_REVIEW = "regulatory_review"
    PEER_REVIEWED = "peer_reviewed"
    NOT_PEER_REVIEWED = "not_peer_reviewed"
    EXPRESSION_OF_CONCERN = "expression_of_concern"
    RETRACTED = "retracted"


class SourceExcludedError(ValueError):
    """The source must not be used (e.g. retracted)."""


class Integrity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: PublicationStatus
    conflict_of_interest_disclosed: bool
    """False only when a conflict exists and was not disclosed."""
    checked_on: str
    """ISO date the retraction / correction databases were checked; re-checked on a schedule."""

    @property
    def score(self) -> Score:
        if self.status is PublicationStatus.RETRACTED:
            raise SourceExcludedError("retracted source: excluded from the knowledge base")
        if self.status is PublicationStatus.EXPRESSION_OF_CONCERN:
            return Score.WEAK
        base = {
            PublicationStatus.REGULATORY_REVIEW: Score.STRONG,
            PublicationStatus.PEER_REVIEWED: Score.GOOD,
            PublicationStatus.NOT_PEER_REVIEWED: Score.LIMITED,
        }[self.status]
        if not self.conflict_of_interest_disclosed:
            base = max(base, Score.LIMITED)
        return base


class QualityGrade(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    study_design: Score
    population_match: Score
    extraction_precision: Score
    corroboration: Score
    independence: Score
    integrity: Integrity

    @property
    def overall(self) -> Score:
        """Worst axis wins. Raises SourceExcludedError for a retracted source."""
        return max(
            self.study_design,
            self.population_match,
            self.extraction_precision,
            self.corroboration,
            self.independence,
            self.integrity.score,
        )

    @property
    def code(self) -> str:
        """Stored form, e.g. 'Q2 (D1-P2-E1-C2-I1-T2)'."""
        axes = (
            ("D", self.study_design),
            ("P", self.population_match),
            ("E", self.extraction_precision),
            ("C", self.corroboration),
            ("I", self.independence),
            ("T", self.integrity.score),
        )
        return f"Q{int(self.overall)} (" + "-".join(f"{k}{int(v)}" for k, v in axes) + ")"
