"""PDF/OCR/FHIR/DOCX to structured patient, with review.

Architecture layer L6 (see docs/ARCHITECTURE.md §2.1)."""

from vp_ingest.csv_labs import CsvError, import_csv
from vp_ingest.fhir import FhirError, import_fhir
from vp_ingest.model import Candidate, Conflict, FieldName, ImportResult, Issue, Severity
from vp_ingest.pdf_text import PageImage, PdfError, import_pdf, render_pages
from vp_ingest.review import Action, Decision, ReviewedPatient, ReviewError, build_patient

__all__ = [
    "Action",
    "Candidate",
    "Conflict",
    "CsvError",
    "Decision",
    "FhirError",
    "FieldName",
    "ImportResult",
    "Issue",
    "PageImage",
    "PdfError",
    "ReviewError",
    "ReviewedPatient",
    "Severity",
    "build_patient",
    "import_csv",
    "import_fhir",
    "import_pdf",
    "render_pages",
]
