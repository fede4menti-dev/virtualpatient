"""PDF lab reports: reading creatinine, weight, height, sex and date of birth (SPEC §5).

Every PDF here is made up in the test with reportlab (no real person, no real lab layout).

Covers: REQ-070, REQ-003
"""

from datetime import date
from io import BytesIO

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from vp_ingest import FieldName, PdfError, Severity, import_pdf, render_pages

REF = date(2026, 12, 11)


def make_pdf(*pages: list[str]) -> bytes:
    """One line of text per entry, top to bottom, 20 points apart."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    _, h = A4
    for lines in pages:
        for i, line in enumerate(lines):
            c.drawString(72, h - 72 - 20 * i, line)
        c.showPage()
    c.save()
    return buf.getvalue()


def blank_pdf() -> bytes:
    """A page with no text layer, like a scan."""
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    c.rect(100, 100, 200, 200, fill=1)
    c.showPage()
    c.save()
    return buf.getvalue()


def only(res, name: FieldName):  # type: ignore[no-untyped-def]
    found = [c for c in res.candidates if c.name is name]
    assert len(found) == 1, found
    return found[0]


def codes(c) -> set[str]:  # type: ignore[no-untyped-def]
    return {i.code for i in c.issues}


REPORT = [
    "MADE-UP PATHOLOGY LTD (example only)",
    "Name: Test Patient   Sex: Female   DOB: 25/03/1980",
    "Specimen collected: 01/12/2026",
    "Serum creatinine   80 umol/L   (45 - 84)",
    "Urine creatinine   9.1 mmol/L",
    "eGFR (creatinine based)   78 mL/min/1.73m2",
    "Weight 68 kg",
    "Height 165 cm",
]


def test_reads_lab_values_with_page_and_box() -> None:
    res = import_pdf(make_pdf(REPORT), "labs.pdf", REF, 90)
    cr = only(res, FieldName.CREATININE)
    assert (cr.value, cr.unit) == ("80", "umol/L")
    assert cr.extraction == "text"
    assert 0 < cr.confidence < 1
    assert cr.source.box is not None
    assert cr.source.box.page == 1
    assert cr.source.box.x0 < cr.source.box.x1
    assert cr.source.box.top < cr.source.box.bottom
    assert cr.source.locator.startswith("page 1, box (")
    assert "Serum creatinine" in cr.source.excerpt
    assert cr.observed_on == date(2026, 12, 1)
    wt = only(res, FieldName.WEIGHT)
    assert (wt.value, wt.unit) == ("68", "kg")
    ht = only(res, FieldName.HEIGHT)
    assert (ht.value, ht.unit) == ("165", "cm")


def test_reads_sex_and_unambiguous_birth_date() -> None:
    res = import_pdf(make_pdf(REPORT), "labs.pdf", REF, 90)
    assert only(res, FieldName.SEX).value == "female"
    dob = only(res, FieldName.BIRTH_DATE)
    assert dob.value == "1980-03-25"
    assert "DAY_MONTH_ORDER" not in codes(dob)


def test_urine_and_egfr_lines_are_not_read_as_serum_creatinine() -> None:
    res = import_pdf(make_pdf(REPORT), "labs.pdf", REF, 90)
    assert len([c for c in res.candidates if c.name is FieldName.CREATININE]) == 1
    assert any("Urine creatinine" in u for u in res.unread)
    assert any("eGFR" in u for u in res.unread)


def test_value_without_a_unit_is_blocked_not_guessed() -> None:
    res = import_pdf(make_pdf(["Creatinine 80   (45 - 84)"]), "x.pdf", REF, 90)
    cr = only(res, FieldName.CREATININE)
    assert cr.unit is None
    assert "NO_UNIT" in codes(cr)
    assert any(i.severity is Severity.BLOCKING for i in cr.issues)


def test_unit_in_the_label_is_used() -> None:
    res = import_pdf(make_pdf(["Creatinine (umol/L)   80   45 - 84"]), "x.pdf", REF, 90)
    cr = only(res, FieldName.CREATININE)
    assert (cr.value, cr.unit) == ("80", "umol/L")


def test_mass_unit_creatinine_is_blocked() -> None:
    res = import_pdf(make_pdf(["Creatinine 0.9 mg/dL"]), "x.pdf", REF, 90)
    assert "MASS_CREATININE" in codes(only(res, FieldName.CREATININE))


def test_censored_value_is_blocked() -> None:
    res = import_pdf(make_pdf(["Creatinine <20 umol/L"]), "x.pdf", REF, 90)
    assert "NOT_A_NUMBER" in codes(only(res, FieldName.CREATININE))


def test_glued_unit_and_flag_are_read_and_flag_is_reported() -> None:
    res = import_pdf(make_pdf(["Creatinine 112 H umol/L", "Weight 70kg"]), "x.pdf", REF, 90)
    cr = only(res, FieldName.CREATININE)
    assert (cr.value, cr.unit) == ("112", "umol/L")
    assert "FLAG_SKIPPED" in codes(cr)
    assert (only(res, FieldName.WEIGHT).value, only(res, FieldName.WEIGHT).unit) == ("70", "kg")


def test_upper_case_unit_is_read_with_a_visible_note() -> None:
    res = import_pdf(make_pdf(["Weight 70 KG"]), "x.pdf", REF, 90)
    wt = only(res, FieldName.WEIGHT)
    assert (wt.value, wt.unit) == ("70", "kg")
    assert "UNIT_SPELLING" in codes(wt)


def test_several_results_on_one_line_lowers_confidence_and_warns() -> None:
    clear = only(
        import_pdf(make_pdf(["Creatinine 80 umol/L (45 - 84)"]), "x.pdf", REF, 90),
        FieldName.CREATININE,
    )
    many = only(
        import_pdf(make_pdf(["Creatinine 80 umol/L 95 101"]), "x.pdf", REF, 90),
        FieldName.CREATININE,
    )
    assert many.confidence < clear.confidence
    assert "SEVERAL_NUMBERS" in codes(many)
    assert "SEVERAL_NUMBERS" not in codes(clear)


def test_ambiguous_numeric_birth_date_is_read_day_first_with_a_warning() -> None:
    res = import_pdf(make_pdf(["DOB: 03/04/1980"]), "x.pdf", REF, 90)
    dob = only(res, FieldName.BIRTH_DATE)
    assert dob.value == "1980-04-03"
    assert "DAY_MONTH_ORDER" in codes(dob)
    assert any(i.severity is Severity.WARNING for i in dob.issues)


def test_month_first_date_is_not_read() -> None:
    res = import_pdf(make_pdf(["DOB: 03/25/1980"]), "x.pdf", REF, 90)
    assert not [c for c in res.candidates if c.name is FieldName.BIRTH_DATE]
    assert any("03/25/1980" in u for u in res.unread)


def test_month_name_dates_are_read() -> None:
    res = import_pdf(
        make_pdf(["Date of birth: 3 Apr 1980", "Collected: 1-Dec-2026", "Creatinine 80 umol/L"]),
        "x.pdf",
        REF,
        90,
    )
    assert only(res, FieldName.BIRTH_DATE).value == "1980-04-03"
    assert only(res, FieldName.CREATININE).observed_on == date(2026, 12, 1)


def test_a_result_with_its_own_date_keeps_it_not_the_page_date() -> None:
    res = import_pdf(
        make_pdf(
            [
                "Collected: 01/12/2026",
                "Creatinine 80 umol/L",
                "Previous creatinine (15/06/2026) 92 umol/L",
            ]
        ),
        "x.pdf",
        REF,
        400,
    )
    by_value = {c.value: c for c in res.candidates if c.name is FieldName.CREATININE}
    assert by_value["80"].observed_on == date(2026, 12, 1)
    assert by_value["92"].observed_on == date(2026, 6, 15)
    assert "LINE_DATE" in codes(by_value["92"])
    assert len(res.conflicts) == 1


def test_no_sample_date_leaves_the_value_undated() -> None:
    res = import_pdf(make_pdf(["Creatinine 80 umol/L"]), "x.pdf", REF, 90)
    cr = only(res, FieldName.CREATININE)
    assert cr.observed_on is None
    assert "UNDATED" in codes(cr)


def test_two_different_sample_dates_on_a_page_are_not_guessed() -> None:
    res = import_pdf(
        make_pdf(["Collected: 01/12/2026", "Collected: 15/11/2026", "Creatinine 80 umol/L"]),
        "x.pdf",
        REF,
        90,
    )
    cr = only(res, FieldName.CREATININE)
    assert cr.observed_on is None
    assert "SEVERAL_DATES" in codes(cr)


def test_gender_is_not_read_as_sex_at_birth() -> None:
    res = import_pdf(make_pdf(["Gender: Female", "Creatinine 80 umol/L"]), "x.pdf", REF, 90)
    assert not [c for c in res.candidates if c.name is FieldName.SEX]
    assert any("Gender" in u for u in res.unread)


def test_values_on_two_pages_conflict_and_keep_their_page() -> None:
    res = import_pdf(make_pdf(["Creatinine 80 umol/L"], ["Creatinine 95 umol/L"]), "x.pdf", REF, 90)
    crs = [c for c in res.candidates if c.name is FieldName.CREATININE]
    assert sorted(c.source.box.page for c in crs if c.source.box) == [1, 2]
    assert len(res.conflicts) == 1
    assert len({c.id for c in crs}) == 2


def test_scanned_pdf_says_ocr_is_not_supported() -> None:
    with pytest.raises(PdfError, match="no text"):
        import_pdf(blank_pdf(), "scan.pdf", REF, 90)


def test_not_a_pdf_is_refused() -> None:
    with pytest.raises(PdfError, match="not a PDF"):
        import_pdf(b"hello", "x.pdf", REF, 90)


def test_too_many_pages_is_refused() -> None:
    with pytest.raises(PdfError, match="pages"):
        import_pdf(make_pdf(*[["Creatinine 80 umol/L"]] * 21), "x.pdf", REF, 90)


def test_render_pages_gives_one_png_per_page_with_page_size() -> None:
    pages = render_pages(make_pdf(["a"], ["b"]))
    assert [p.number for p in pages] == [1, 2]
    assert pages[0].png.startswith(b"\x89PNG")
    assert pages[0].width == pytest.approx(A4[0], abs=1)
    assert pages[0].height == pytest.approx(A4[1], abs=1)


def test_the_skipped_line_note_counts_and_says_it() -> None:
    """ "1 other line(s)" was the only place in the app writing a plural that way.

    Everywhere else counts and says it ("1 measured level", "2 measured levels")
    (docs/FAULT_LIST.md F-250). The count itself is right: of the eight lines in this report
    five are read, two are named as the wrong analyte, and the header is the one left.
    """
    res = import_pdf(make_pdf(REPORT), "labs.pdf", REF, 90)
    counted = [u for u in res.unread if "other line" in u]
    assert counted == [
        "page 1: 1 other line not read (this reader only looks for serum creatinine, weight, "
        "height, sex and date of birth)"
    ]


def test_two_skipped_lines_are_counted_as_lines() -> None:
    """Covers: REQ-066"""
    res = import_pdf(
        make_pdf([*REPORT, "Authorised by: Dr Made Up", "Printed 02/12/2026 09:14"]),
        "labs.pdf",
        REF,
        90,
    )
    counted = [u for u in res.unread if "other line" in u]
    assert len(counted) == 1
    assert counted[0].startswith("page 1: 3 other lines not read")
