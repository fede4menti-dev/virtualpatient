"""HL7 FHIR R4 Bundle importer (SPEC §5 step 1): structured fields only, nothing inferred.

Reads Patient (administrative gender, birth date), Observation (creatinine, weight, height by
LOINC code), AllergyIntolerance, MedicationStatement / MedicationRequest and Condition. Codes
are kept exactly as given; nothing is looked up in SNOMED CT or dm+d (not shipped, see
docs/DATA_SOURCES.md). Everything else in the bundle is listed as unread.

LOINC codes used here are identifiers only (LOINC licence: free use with the copyright notice
in docs/DATA_SOURCES.md).
"""

import json
from datetime import date
from typing import Any

from vp_ingest.model import Candidate, FieldName, ImportResult, Issue, Severity, SourceLocation

LOINC = "http://loinc.org"
OBSERVATIONS: dict[str, FieldName] = {
    "14682-9": FieldName.CREATININE,  # Creatinine [Moles/volume] in Serum or Plasma
    "2160-0": FieldName.CREATININE,  # Creatinine [Mass/volume] in Serum or Plasma
    "29463-7": FieldName.WEIGHT,  # Body weight
    "3141-9": FieldName.WEIGHT,  # Body weight Measured
    "8302-2": FieldName.HEIGHT,  # Body height
}
GENDER_NOTE = (
    "FHIR Patient.gender is administrative gender, not sex at birth, which the model needs: "
    "confirm before accepting"
)
EXCERPT_MAX = 240  # literal-ok: characters of raw JSON shown to the reviewer


class FhirError(ValueError):
    """The upload is not a FHIR R4 Bundle this importer can read."""


def _excerpt(obj: object) -> str:
    s = json.dumps(obj, separators=(",", ":"), sort_keys=True)
    return s if len(s) <= EXCERPT_MAX else s[: EXCERPT_MAX - 1] + "…"


def _date(s: object) -> date | None:
    if not isinstance(s, str) or len(s) < len("YYYY-MM-DD"):
        return None
    try:
        return date.fromisoformat(s[: len("YYYY-MM-DD")])
    except ValueError:
        return None


def _text(cc: object) -> str | None:
    """Readable name of a CodeableConcept: its text, else the first coding's display."""
    if not isinstance(cc, dict):
        return None
    if isinstance(cc.get("text"), str) and cc["text"].strip():
        return str(cc["text"]).strip()
    for c in cc.get("coding") or []:
        if isinstance(c, dict) and isinstance(c.get("display"), str):
            return str(c["display"])
    return None


def _code(cc: object) -> str | None:
    if not isinstance(cc, dict):
        return None
    for c in cc.get("coding") or []:
        if isinstance(c, dict) and c.get("code"):
            return f"{c.get('system', '?')}|{c['code']}"
    return None


NO_SUBJECT_NOTE = (
    "This resource does not say which patient it belongs to. FHIR R4 allows the subject to be "
    "left out, so the file is not malformed, but nothing in it ties this value to the person "
    "you are about to accept it for. Check it against the report before accepting."
)

FOREIGN_SUBJECT = (
    "names a different patient from the one in this bundle, so it was not offered. A file "
    "holding more than one person's results is not imported as one record."
)


def _subject_id(r: dict[str, Any]) -> str | None:
    """Which patient a resource says it is about, by the id in its reference.

    Observation, Condition, MedicationStatement and MedicationRequest use ``subject``;
    AllergyIntolerance uses ``patient``. A reference is "Patient/123" or a bare id, and either
    form is reduced to the id here so the two can be compared.
    """
    for key in ("subject", "patient"):
        node = r.get(key)
        if isinstance(node, dict):
            reference = node.get("reference")
            if isinstance(reference, str) and reference.strip():
                return reference.strip().rsplit("/", 1)[-1]
    return None


def _belongs_to(b: "_Builder", r: dict[str, Any], ref: str, the_patient: str | None) -> bool:
    """Whether this resource may be offered, and what the reviewer is told about whose it is.

    Sets the issues carried by every candidate the resource produces: none when it names the
    bundle's patient, a warning when it names nobody. Returns False when it names someone else,
    in which case it is listed as not read instead of being offered (F-234).
    """
    b.extra_issues = ()
    if r.get("resourceType") == "Patient":
        return True
    said = _subject_id(r)
    if said is None:
        b.extra_issues = (Issue("NO_SUBJECT", Severity.WARNING, NO_SUBJECT_NOTE),)
        return True
    if the_patient is not None and said != the_patient:
        b.unread.append(f"{ref} {FOREIGN_SUBJECT} (it names Patient/{said})")
        return False
    return True


class _Builder:
    def __init__(self, document: str) -> None:
        self.document = document
        self.out: list[Candidate] = []
        self.unread: list[str] = []
        self.extra_issues: tuple[Issue, ...] = ()
        """Attached to every candidate the current resource produces."""

    def add(  # noqa: PLR0913
        self,
        name: FieldName,
        value: str,
        *,
        unit: str | None,
        when: date | None,
        ref: str,
        path: str,
        raw: object,
        code: str | None = None,
        issues: tuple[Issue, ...] = (),
    ) -> None:
        self.out.append(
            Candidate(
                id=f"c{len(self.out) + 1}",
                name=name,
                value=value,
                unit=unit,
                observed_on=when,
                source=SourceLocation(self.document, f"{ref} {path}", _excerpt(raw)),
                extraction="structured",
                confidence=1,
                code=code,
                issues=issues + self.extra_issues,
            )
        )


def _patient(b: _Builder, r: dict[str, Any], ref: str) -> None:
    g = r.get("gender")
    if g in ("female", "male"):
        b.add(
            FieldName.SEX, g, unit=None, when=None, ref=ref, path=".gender", raw={"gender": g},
            issues=(Issue("ADMIN_GENDER", Severity.WARNING, GENDER_NOTE),),
        )  # fmt: skip
    elif g is not None:
        b.unread.append(f"{ref} .gender = {g!r} (the model covers female and male only)")
    bd = _date(r.get("birthDate"))
    if bd is not None:
        b.add(
            FieldName.BIRTH_DATE, bd.isoformat(), unit=None, when=None, ref=ref,
            path=".birthDate", raw={"birthDate": r.get("birthDate")},
        )  # fmt: skip


def _observation(b: _Builder, r: dict[str, Any], ref: str) -> None:
    loinc = [
        c.get("code")
        for c in (r.get("code") or {}).get("coding") or []
        if isinstance(c, dict) and c.get("system") == LOINC
    ]
    name = next((OBSERVATIONS[c] for c in loinc if c in OBSERVATIONS), None)
    if name is None:
        b.unread.append(f"{ref} ({_text(r.get('code')) or 'uncoded'})")
        return
    if r.get("status") in ("entered-in-error", "cancelled"):
        b.unread.append(f"{ref} status {r['status']}")
        return
    vq = r.get("valueQuantity")
    if not isinstance(vq, dict) or "value" not in vq:
        b.unread.append(f"{ref} has no valueQuantity")
        return
    unit = vq.get("code") or vq.get("unit")
    when = _date(r.get("effectiveDateTime") or r.get("issued"))
    code = next(f"{LOINC}|{c}" for c in loinc if c in OBSERVATIONS)
    b.add(
        name, str(vq["value"]), unit=unit, when=when, ref=ref, path=".valueQuantity",
        raw=vq, code=code,
    )  # fmt: skip


def _allergy(b: _Builder, r: dict[str, Any], ref: str) -> None:
    text = _text(r.get("code"))
    statuses = {c.get("code") for c in (r.get("verificationStatus") or {}).get("coding") or []}
    if "entered-in-error" in statuses or "refuted" in statuses:
        b.unread.append(f"{ref} verification {sorted(s for s in statuses if s)}")
        return
    none = text is not None and "no known" in text.lower()
    issues: tuple[Issue, ...] = ()
    if "unconfirmed" in statuses:
        issues = (Issue("UNCONFIRMED", Severity.WARNING, "recorded as unconfirmed"),)
    b.add(
        FieldName.ALLERGY, "none" if none else (text or "uncoded allergy"), unit=None,
        when=_date(r.get("recordedDate")), ref=ref, path=".code", raw=r.get("code"),
        code=_code(r.get("code")), issues=issues,
    )  # fmt: skip


def _named(b: _Builder, r: dict[str, Any], ref: str, name: FieldName, key: str) -> None:
    cc = r.get(key)
    b.add(
        name, _text(cc) or "uncoded", unit=None,
        when=_date(r.get("effectiveDateTime") or r.get("recordedDate") or r.get("authoredOn")),
        ref=ref, path=f".{key}", raw=cc, code=_code(cc),
    )  # fmt: skip


def read_bundle(raw: bytes, document: str) -> tuple[list[Candidate], list[str]]:
    """Parse a FHIR R4 Bundle into candidates and a list of what was not read."""
    try:
        bundle = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise FhirError(f"not JSON: {e}") from e
    if not isinstance(bundle, dict) or bundle.get("resourceType") != "Bundle":
        raise FhirError("not a FHIR Bundle (resourceType must be 'Bundle')")
    resources = [
        entry.get("resource") if isinstance(entry, dict) else None
        for entry in (bundle.get("entry") or [])
    ]
    # Whose record this is, before reading a single value out of it. Nothing here used to look
    # at Observation.subject in either direction, so a bundle holding two people's results, or
    # a result belonging to someone not in the bundle at all, was read as one patient's record
    # and offered for acceptance unchecked (docs/FAULT_LIST.md F-234).
    patient_ids = {
        str(r["id"])
        for r in resources
        if isinstance(r, dict) and r.get("resourceType") == "Patient" and r.get("id") is not None
    }
    if len(patient_ids) > 1:
        raise FhirError(
            f"this bundle holds {len(patient_ids)} patients ({', '.join(sorted(patient_ids))}). "
            "A record is imported for one person at a time, and nothing in the file says which "
            "of them you meant. Split it and import each patient separately."
        )
    the_patient = next(iter(patient_ids), None)

    b = _Builder(document)
    for i, r in enumerate(resources):
        if not isinstance(r, dict):
            b.unread.append(f"entry {i}: no resource")
            continue
        rt = r.get("resourceType")
        ref = f"{rt}/{r.get('id', f'entry{i}')}"
        if not _belongs_to(b, r, ref, the_patient):
            continue
        if rt == "Patient":
            _patient(b, r, ref)
        elif rt == "Observation":
            _observation(b, r, ref)
        elif rt == "AllergyIntolerance":
            _allergy(b, r, ref)
        elif rt in ("MedicationStatement", "MedicationRequest"):
            _named(b, r, ref, FieldName.MEDICATION, "medicationCodeableConcept")
        elif rt == "Condition":
            _named(b, r, ref, FieldName.CONDITION, "code")
        else:
            b.unread.append(ref)
    return b.out, b.unread


def import_fhir(raw: bytes, document: str, reference: date, stale_after_days: int) -> ImportResult:
    """Read a bundle and run the checks; see ``vp_ingest.review.finish``."""
    from vp_ingest.review import finish  # noqa: PLC0415

    cands, unread = read_bundle(raw, document)
    return finish(document, cands, unread, reference, stale_after_days)
