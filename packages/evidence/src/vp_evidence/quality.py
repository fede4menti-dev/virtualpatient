"""Evidence quality grade for a KB record (Q7, decided 2026-12-10, expert review pending).

A small ordinal scale on three axes, each scored 1 (strongest) to 4 (weakest). The record's
overall grade is the WORST axis, so one weak link cannot be averaged away. This also gives
the conflict appraisal in ARCHITECTURE §4.6 a written, repeatable basis.

Study design: 1 regulatory review, meta-analysis or RCT; 2 prospective clinical PK study;
3 retrospective or small study; 4 in vitro, animal or case report.
Population match: 1 same population; 2 close (e.g. adjacent age band); 3 partial (healthy
vs mild impairment); 4 different population used as a proxy.
Extraction precision: 1 value stated in text or table; 2 derived by a stated calculation;
3 digitised from a figure; 4 estimated or inferred.
"""

from enum import IntEnum

from pydantic import BaseModel, ConfigDict


class Score(IntEnum):
    STRONG = 1
    GOOD = 2
    LIMITED = 3
    WEAK = 4


class QualityGrade(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    study_design: Score
    population_match: Score
    extraction_precision: Score

    @property
    def overall(self) -> Score:
        """Worst axis wins."""
        return max(self.study_design, self.population_match, self.extraction_precision)

    @property
    def code(self) -> str:
        """Stored form, e.g. 'Q2 (D1-P2-E1)': overall, then each axis."""
        return (
            f"Q{int(self.overall)} (D{int(self.study_design)}-P{int(self.population_match)}"
            f"-E{int(self.extraction_precision)})"
        )
