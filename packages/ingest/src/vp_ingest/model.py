"""What an import produces: candidate fields for a clinician to review (SPEC §5).

Nothing here reaches a simulation by itself. Every field starts as ``pending``; the clinician
accepts, edits or rejects each one, and ``build_patient`` refuses until every critical field
has a decision and every conflict is resolved.
"""

from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum


class FieldName(StrEnum):
    """Patient inputs the doctor screen can take from a document."""

    SEX = "sex"
    BIRTH_DATE = "birth_date"
    CREATININE = "creatinine"
    WEIGHT = "weight"
    HEIGHT = "height"
    ALLERGY = "allergy"
    MEDICATION = "medication"
    CONDITION = "condition"


CRITICAL: frozenset[FieldName] = frozenset(
    {FieldName.SEX, FieldName.BIRTH_DATE, FieldName.CREATININE}
)
"""Fields the doctor screen needs; each must be reviewed before a patient is built."""

SINGLE_VALUED: frozenset[FieldName] = frozenset(
    {FieldName.SEX, FieldName.BIRTH_DATE, FieldName.CREATININE, FieldName.WEIGHT, FieldName.HEIGHT}
)
"""Fields where two different values from the document are a conflict to resolve."""


class Severity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    BLOCKING = "blocking"
    """The field cannot be accepted as it is: it must be edited or rejected."""


@dataclass(frozen=True)
class Issue:
    code: str
    severity: Severity
    message: str


@dataclass(frozen=True)
class Box:
    """Where on a PDF page a value was read: PDF points, origin at the top left of the page."""

    page: int
    """1-based page number."""
    x0: float  # units-ok: PDF points (1/72 inch), a page coordinate, not a clinical value
    top: float  # units-ok: PDF points
    x1: float  # units-ok: PDF points
    bottom: float  # units-ok: PDF points


@dataclass(frozen=True)
class SourceLocation:
    """Exactly where in the document the value came from."""

    document: str
    """File name as uploaded."""
    locator: str
    """FHIR: 'Observation/abc .valueQuantity'; CSV: 'row 4'; PDF: 'page 2, box (x0,y0,x1,y1)'."""
    excerpt: str
    """The raw text or JSON the value was read from, for the reviewer to compare."""
    box: Box | None = None
    """PDF only: the box around the label, value and unit on the page."""


@dataclass(frozen=True)
class Candidate:
    """One value found in a document."""

    id: str
    name: FieldName
    value: str
    """Normalised value as text: a code, a date (ISO), or a magnitude."""
    unit: str | None
    observed_on: date | None
    source: SourceLocation
    extraction: str
    """'structured' (copied from a coded field) or 'text' (read from free text)."""
    confidence: float  # units-ok: dimensionless, 0 to 1
    """1 for a structured copy; below 1 for anything read from free text or OCR."""
    code: str | None = None
    """The code as given in the document (e.g. 'http://loinc.org|14682-9'), never looked up."""
    issues: tuple[Issue, ...] = ()


@dataclass(frozen=True)
class Conflict:
    """Two or more different values for a field that can only have one."""

    name: FieldName
    candidate_ids: tuple[str, ...]
    message: str


@dataclass(frozen=True)
class ImportResult:
    document: str
    candidates: tuple[Candidate, ...]
    conflicts: tuple[Conflict, ...]
    unread: tuple[str, ...] = field(default_factory=tuple)
    """Parts of the document that were not used, named so the reviewer knows they exist."""
