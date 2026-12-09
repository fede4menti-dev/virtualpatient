"""Shared result types: Estimate, DomainVerdict, Grade, Provenance, placeholders.

Architecture layer L0 (see docs/ARCHITECTURE.md §2.1).
"""

from vp_core.domain import DomainStatus, DomainVerdict
from vp_core.estimate import Blocked, BoundsKind, Estimate, Outcome
from vp_core.grade import Grade, GradeReason
from vp_core.placeholder import (
    UNSOURCED_PLACEHOLDER,
    PendingDecision,
    PlaceholderUsedError,
    UnsourcedPlaceholder,
)
from vp_core.provenance import ModelRef, Provenance, RecordRef

__all__ = [
    "UNSOURCED_PLACEHOLDER",
    "Blocked",
    "BoundsKind",
    "DomainStatus",
    "DomainVerdict",
    "Estimate",
    "Grade",
    "GradeReason",
    "ModelRef",
    "Outcome",
    "PendingDecision",
    "PlaceholderUsedError",
    "Provenance",
    "RecordRef",
    "UnsourcedPlaceholder",
]
