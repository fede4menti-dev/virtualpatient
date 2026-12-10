"""Shared result types: Estimate, DomainVerdict, Grade, Provenance, placeholders.

Architecture layer L0 (see docs/ARCHITECTURE.md §2.1).
"""

from vp_core.canonical import CanonicalisationError, canonical_hash, canonical_json
from vp_core.domain import DomainStatus, DomainVerdict
from vp_core.domain_rules import UNLISTED_GAP_REASON, DomainRule, DomainRuleTable
from vp_core.estimate import Blocked, BoundsKind, Estimate, Outcome
from vp_core.grade import Grade, GradeReason
from vp_core.grading import GradeCeiling, grade_ceiling
from vp_core.placeholder import (
    UNSOURCED_PLACEHOLDER,
    PendingDecision,
    PlaceholderUsedError,
    UnsourcedPlaceholder,
)
from vp_core.provenance import ModelRef, Provenance, RecordRef

__all__ = [
    "UNLISTED_GAP_REASON",
    "UNSOURCED_PLACEHOLDER",
    "Blocked",
    "BoundsKind",
    "CanonicalisationError",
    "DomainRule",
    "DomainRuleTable",
    "DomainStatus",
    "DomainVerdict",
    "Estimate",
    "Grade",
    "GradeCeiling",
    "GradeReason",
    "ModelRef",
    "Outcome",
    "PendingDecision",
    "PlaceholderUsedError",
    "Provenance",
    "RecordRef",
    "UnsourcedPlaceholder",
    "canonical_hash",
    "canonical_json",
    "grade_ceiling",
]
