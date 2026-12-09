"""Confidence grades (SPEC §9). Rules that assign them live in vp_uncertainty (DES-031)."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class Grade(StrEnum):
    """A: validated, verified, in domain. B: some extrapolation. C: significant extrapolation or
    partly unverified parameters. D: no validated model (shown behind a warning or blocked)."""

    A = "A"
    B = "B"
    C = "C"
    D = "D"

    @property
    def rank(self) -> int:
        """0 is best. Used to take the worst grade of several outputs."""
        return list(Grade).index(self)

    @staticmethod
    def worst(*grades: "Grade") -> "Grade":
        if not grades:
            raise ValueError("worst() needs at least one grade")
        return max(grades, key=lambda g: g.rank)


class GradeReason(BaseModel):
    """One machine-readable reason contributing to a grade."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: str = Field(min_length=1, pattern=r"^[A-Z][A-Z0-9_]*$")
    message: str = Field(min_length=1)
