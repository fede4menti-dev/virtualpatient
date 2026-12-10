"""Re-export: canonical JSON hashing lives in vp_core (L0) so every layer shares one
implementation (DES-041)."""

from vp_core.canonical import CanonicalisationError, canonical_hash, canonical_json

__all__ = ["CanonicalisationError", "canonical_hash", "canonical_json"]
