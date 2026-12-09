"""Evidence Knowledge Base: snapshots, resolver, and (later) ingestion and verification services.

Architecture layer L1 (see docs/ARCHITECTURE.md §2.1, §4).
"""

from vp_evidence.checks import (
    CheckFinding,
    CheckSeverity,
    Interval,
    check_plausibility,
    check_unit,
    intervals_conflict,
)
from vp_evidence.errors import (
    AmbiguousEvidenceError,
    EvidenceError,
    MalformedRecordError,
    SnapshotNotFoundError,
)
from vp_evidence.resolver import (
    EvidenceResolver,
    MissingEvidence,
    ParameterQuery,
    ResolvedParameter,
)
from vp_evidence.snapshot import compute_snapshot_id, create_snapshot

__all__ = [
    "AmbiguousEvidenceError",
    "CheckFinding",
    "CheckSeverity",
    "EvidenceError",
    "EvidenceResolver",
    "Interval",
    "MalformedRecordError",
    "MissingEvidence",
    "ParameterQuery",
    "ResolvedParameter",
    "SnapshotNotFoundError",
    "check_plausibility",
    "check_unit",
    "compute_snapshot_id",
    "create_snapshot",
    "intervals_conflict",
]
