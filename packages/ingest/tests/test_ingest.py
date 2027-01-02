"""Document import: FHIR R4 and CSV labs, checks, and the review rules (SPEC §5).

Made-up patient data (no real person).

Covers: REQ-070, REQ-002, REQ-003
"""

import json
from datetime import date
from typing import Any

import pytest

from vp_ingest import (
    Action,
    CsvError,
    Decision,
    FhirError,
    FieldName,
    ReviewError,
    Severity,
    build_patient,
    import_csv,
    import_fhir,
)

REF = date(2026, 12, 11)


def obs(
    rid: str,
    loinc: str,
    value: object,
    unit: str,
    when: str = "2026-12-01",
    *,
    subject: str | None = "Patient/p1",
) -> dict[str, Any]:
    """An Observation, by default about the patient ``bundle`` puts in the bundle.

    ``subject`` was missing from every fixture here, which is legal FHIR but not what a real
    extract looks like, and it hid that nothing read the field at all (F-234). Pass None to
    build one that says nothing about whose it is, or another reference to build one about
    somebody else.
    """
    r: dict[str, Any] = {
        "resourceType": "Observation",
        "id": rid,
        "status": "final",
        "code": {"coding": [{"system": "http://loinc.org", "code": loinc}]},
        "valueQuantity": {"value": value, "unit": unit, "code": unit},
        "effectiveDateTime": when,
    }
    if subject is not None:
        r["subject"] = {"reference": subject}
    return {"resource": r}


def bundle(*entries: dict[str, Any]) -> bytes:
    patient = {
        "resource": {
            "resourceType": "Patient",
            "id": "p1",
            "gender": "female",
            "birthDate": "1980-12-12",
        }
    }
    return json.dumps({"resourceType": "Bundle", "entry": [patient, *entries]}).encode()


def by_name(res: Any, name: FieldName) -> list[Any]:
    return [c for c in res.candidates if c.name is name]


def test_reads_patient_and_labs_with_exact_source_locations() -> None:
    res = import_fhir(bundle(obs("cr", "14682-9", 70, "umol/L")), "file.json", REF, 90)
    sex = by_name(res, FieldName.SEX)[0]
    assert sex.value == "female"
    assert any(i.code == "ADMIN_GENDER" for i in sex.issues)
    cr = by_name(res, FieldName.CREATININE)[0]
    assert (cr.value, cr.unit) == ("70", "umol/L")
    assert cr.source.locator == "Observation/cr .valueQuantity"
    assert cr.code == "http://loinc.org|14682-9"
    assert cr.confidence == 1
    assert res.conflicts == ()


def test_units_are_converted_or_refused_never_assumed() -> None:
    res = import_fhir(
        bundle(
            obs("w", "29463-7", 68000, "g"),
            obs("h", "8302-2", 1.7, "m"),
            obs("cr", "2160-0", 0.8, "mg/dL"),
            obs("x", "8302-2", 170, ""),
        ),
        "f",
        REF,
        90,
    )
    w = by_name(res, FieldName.WEIGHT)[0]
    assert (w.value, w.unit) == ("68", "kg")
    assert any(i.code == "CONVERTED" for i in w.issues)
    hs = by_name(res, FieldName.HEIGHT)
    assert (hs[0].value, hs[0].unit) == ("170", "cm")
    assert any(i.code == "NO_UNIT" for i in hs[1].issues)
    cr = by_name(res, FieldName.CREATININE)[0]
    assert any(i.code == "MASS_CREATININE" for i in cr.issues)


@pytest.mark.parametrize(
    ("value", "unit", "code"),
    [("abc", "kg", "NOT_A_NUMBER"), (-1, "kg", "NOT_A_MEASUREMENT"),
     (70, "furlong", "UNKNOWN_UNIT"), (70, "cm", "WRONG_DIMENSION")],
)  # fmt: skip
def test_impossible_values_are_blocking(value: object, unit: str, code: str) -> None:
    res = import_fhir(bundle(obs("w", "29463-7", value, unit)), "f", REF, 90)
    issues = by_name(res, FieldName.WEIGHT)[0].issues
    assert [i.code for i in issues] == [code]
    assert issues[0].severity == "blocking"


def test_stale_undated_and_future_values_are_flagged() -> None:
    res = import_fhir(
        bundle(
            obs("old", "29463-7", 68, "kg", "2023-01-01"),
            obs("fut", "8302-2", 170, "cm", "2027-01-01"),
        ),
        "f",
        REF,
        365,
    )
    assert any(i.code == "STALE" for i in by_name(res, FieldName.WEIGHT)[0].issues)
    assert any(i.code == "FUTURE_DATE" for i in by_name(res, FieldName.HEIGHT)[0].issues)


def test_two_weights_conflict_but_equal_ones_after_conversion_do_not() -> None:
    clash = import_fhir(
        bundle(obs("a", "29463-7", 68, "kg"), obs("b", "29463-7", 72, "kg")), "f", REF, 90
    )
    assert [c.name for c in clash.conflicts] == [FieldName.WEIGHT]
    same = import_fhir(
        bundle(obs("a", "29463-7", 68, "kg"), obs("b", "29463-7", 68000, "g")), "f", REF, 90
    )
    assert same.conflicts == ()


def test_no_known_allergies_against_a_listed_one_is_a_conflict() -> None:
    def allergy(rid: str, text: str) -> dict[str, Any]:
        return {
            "resource": {"resourceType": "AllergyIntolerance", "id": rid, "code": {"text": text}}
        }

    res = import_fhir(
        bundle(allergy("a1", "No known allergies"), allergy("a2", "Penicillin")), "f", REF, 90
    )
    assert [c.name for c in res.conflicts] == [FieldName.ALLERGY]


def test_other_resources_are_listed_as_unread() -> None:
    other = {"resource": {"resourceType": "Encounter", "id": "e1"}}
    res = import_fhir(bundle(other, obs("bp", "8480-6", 120, "mm[Hg]")), "f", REF, 90)
    assert "Encounter/e1" in res.unread
    assert any("Observation/bp" in u for u in res.unread)


def test_not_a_bundle_is_refused() -> None:
    with pytest.raises(FhirError):
        import_fhir(b'{"resourceType":"Patient"}', "f", REF, 90)
    with pytest.raises(FhirError):
        import_fhir(b"not json", "f", REF, 90)


def accept_all(res: Any) -> list[Decision]:
    return [Decision(c.id, Action.ACCEPT) for c in res.candidates]


def test_build_needs_every_critical_field_reviewed() -> None:
    res = import_fhir(bundle(obs("cr", "14682-9", 70, "umol/L")), "f", REF, 90)
    with pytest.raises(ReviewError, match="not been reviewed"):
        build_patient(res, [], REF)
    p = build_patient(res, accept_all(res), REF)
    assert (p.sex, p.age_years, p.creatinine_umol_l) == ("female", 45, 70.0)
    assert p.missing == ()
    assert [e.action for e in p.log] == ["accept", "accept", "accept"]


def test_age_is_completed_years() -> None:
    res = import_fhir(bundle(), "f", date(2026, 12, 12), 90)
    p = build_patient(res, accept_all(res), date(2026, 12, 12))
    assert p.age_years == 46
    assert FieldName.CREATININE in p.missing


def test_conflict_must_be_resolved_by_rejecting_one() -> None:
    res = import_fhir(
        bundle(obs("a", "29463-7", 68, "kg"), obs("b", "29463-7", 72, "kg")), "f", REF, 90
    )
    with pytest.raises(ReviewError, match="different values accepted"):
        build_patient(res, accept_all(res), REF)
    ids = {c.source.locator.split()[0]: c.id for c in res.candidates}
    ds = [
        Decision(c.id, Action.REJECT if c.id == ids["Observation/b"] else Action.ACCEPT)
        for c in res.candidates
    ]
    assert build_patient(res, ds, REF).weight_kg == 68


def test_blocking_value_must_be_edited_and_the_edit_is_logged() -> None:
    res = import_fhir(bundle(obs("cr", "2160-0", 0.8, "mg/dL")), "f", REF, 90)
    with pytest.raises(ReviewError, match="cannot be accepted"):
        build_patient(res, accept_all(res), REF)
    cr = by_name(res, FieldName.CREATININE)[0]
    ds = [Decision(c.id, Action.ACCEPT) for c in res.candidates if c.id != cr.id]
    ds.append(Decision(cr.id, Action.EDIT, "71", "umol/L", "from the lab report"))
    p = build_patient(res, ds, REF)
    assert p.creatinine_umol_l == 71
    entry = next(e for e in p.log if e.candidate_id == cr.id)
    assert (entry.before, entry.after, entry.reason) == (
        "0.8 mg/dL",
        "71 umol/L",
        "from the lab report",
    )


def test_unknown_or_repeated_decisions_are_refused() -> None:
    res = import_fhir(bundle(), "f", REF, 90)
    d = accept_all(res)
    with pytest.raises(ReviewError, match="decided twice"):
        build_patient(res, [*d, d[0]], REF)
    with pytest.raises(ReviewError, match="unknown field id"):
        build_patient(res, [*d, Decision("zz", Action.ACCEPT)], REF)


def test_csv_labs() -> None:
    raw = (
        b"LOINC,value,unit,date\n14682-9,70,umol/L,2026-12-01\n"
        b"1234-5,1,x,2026-12-01\n29463-7,68,kg,\n"
    )
    res = import_csv(raw, "labs.csv", REF, 90)
    cr = by_name(res, FieldName.CREATININE)[0]
    assert (cr.value, cr.source.locator) == ("70", "row 2")
    assert res.unread == ("row 3 (LOINC 1234-5)",)
    assert any(i.code == "UNDATED" for i in by_name(res, FieldName.WEIGHT)[0].issues)
    with pytest.raises(CsvError, match="missing column"):
        import_csv(b"code,value\n1,2\n", "x.csv", REF, 90)


def test_a_result_about_someone_else_is_not_offered() -> None:
    """Covers: REQ-031

    Nothing read Observation.subject in either direction, so a bundle holding two people's
    results was read as one record and another patient's creatinine was offered for
    acceptance with no hint that it was not theirs (docs/FAULT_LIST.md F-234).
    """
    res = import_fhir(
        bundle(
            obs("mine", "14682-9", 70, "umol/L"),
            obs("theirs", "14682-9", 310, "umol/L", subject="Patient/p2"),
        ),
        "file.json",
        REF,
        90,
    )
    creatinines = by_name(res, FieldName.CREATININE)
    assert [c.value for c in creatinines] == ["70"], "another patient's value was offered"
    assert any("Patient/p2" in u for u in res.unread), "and nothing said why it was left out"
    assert any("different patient" in u for u in res.unread)


def test_a_bundle_holding_two_patients_is_refused_whole() -> None:
    """Covers: REQ-031

    Not "take the first one": nothing in the file says which of them the reader meant, and
    guessing is the fault this prevents.
    """
    second = {"resource": {"resourceType": "Patient", "id": "p2", "gender": "male"}}
    with pytest.raises(FhirError, match="2 patients"):
        import_fhir(
            bundle(second, obs("cr", "14682-9", 70, "umol/L")),
            "file.json",
            REF,
            90,
        )


def test_a_result_that_names_nobody_is_offered_with_a_warning() -> None:
    """Covers: REQ-031

    R4 allows the subject to be left out, so the file is not malformed and refusing it would
    reject legal FHIR. What must not happen is accepting it silently.
    """
    res = import_fhir(
        bundle(obs("cr", "14682-9", 70, "umol/L", subject=None)), "file.json", REF, 90
    )
    cand = by_name(res, FieldName.CREATININE)[0]
    codes = [i.code for i in cand.issues]
    assert "NO_SUBJECT" in codes, "a value with no stated owner was accepted silently"
    assert all(i.severity is not Severity.BLOCKING for i in cand.issues if i.code == "NO_SUBJECT")


def test_a_result_about_the_bundles_own_patient_carries_no_such_warning() -> None:
    """Covers: REQ-031

    The warning must be about the fault and not about every import.
    """
    res = import_fhir(bundle(obs("cr", "14682-9", 70, "umol/L")), "file.json", REF, 90)
    cand = by_name(res, FieldName.CREATININE)[0]
    assert "NO_SUBJECT" not in [i.code for i in cand.issues]


def test_a_bare_id_reference_counts_as_the_same_patient() -> None:
    """Covers: REQ-031

    "p1" and "Patient/p1" are the same patient, and reading only the second would have pushed
    every bundle written the first way into the warning path.
    """
    res = import_fhir(
        bundle(obs("cr", "14682-9", 70, "umol/L", subject="p1")), "file.json", REF, 90
    )
    cand = by_name(res, FieldName.CREATININE)[0]
    assert "NO_SUBJECT" not in [i.code for i in cand.issues]
    assert not [u for u in res.unread if "different patient" in u]
