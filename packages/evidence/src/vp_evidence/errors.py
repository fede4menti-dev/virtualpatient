"""Evidence resolution errors. None of these may be caught and replaced with a default."""


class EvidenceError(LookupError):
    """Base class."""


class SnapshotNotFoundError(EvidenceError):
    """The requested KB snapshot does not exist."""


class AmbiguousEvidenceError(EvidenceError):
    """More than one equally ranked record matches: a conflict must be resolved first."""


class MalformedRecordError(EvidenceError):
    """A record cannot be used as stored (e.g. missing population, unit/dimension mismatch)."""
