"""Audit support: canonical hashing and reproducibility snapshots.

Architecture layer L1. The audit log itself is enforced in PostgreSQL (vp_db migration 0002).
"""

from vp_audit.canonical import CanonicalisationError, canonical_hash, canonical_json
from vp_audit.sim_snapshot import (
    CodeIdentity,
    PlatformIdentity,
    RngSettings,
    SamplingDesign,
    SimSnapshotContent,
    SolverMethod,
    SolverSettings,
)

__all__ = [
    "CanonicalisationError",
    "CodeIdentity",
    "PlatformIdentity",
    "RngSettings",
    "SamplingDesign",
    "SimSnapshotContent",
    "SolverMethod",
    "SolverSettings",
    "canonical_hash",
    "canonical_json",
]
