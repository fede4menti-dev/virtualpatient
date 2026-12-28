"""HTML report: complete, escaped, offline, and never a bare number.

Covers: REQ-071, REQ-003, REQ-005, REQ-004
"""

import re

from vp_reporting import Band, Citation, Range, Report, render_report


def report(**over: object) -> Report:
    base: dict[str, object] = {
        "title": "Midazolam simulation",
        "grade": "D",
        "grade_reasons": ["Drug model unverified", "Model not validated"],
        "patient": [("Sex", "female"), ("Age", "45 year")],
        "regimen": [("Drug", "Midazolam"), ("Dose", "2 mg")],
        "headline": [Range("Plasma level 1 h after", "ug/L", 10, 15, 22, "median of 300")],
        "plasma": Band("h", "ug/L", [0, 1, 2], [1, 2, 1], [2, 3, 2], [3, 5, 3]),
        "notes": ["No peak is shown."],
        "assumptions": ["A-0028", "A-0035"],
        "citations": [Citation("bjorkman2005", "doi:10.1111/x", "Prediction of PK", 2005)],
        "snapshot": [("Snapshot ID", "abc123"), ("Seed", "1")],
    }
    base.update(over)
    return Report(**base)  # type: ignore[arg-type]


def test_has_banners_grade_ranges_sources_and_snapshot() -> None:
    html = render_report(report())
    assert "Research use only" in html
    assert "Decision support only. Not a prescription." in html
    assert "Confidence grade D" in html
    assert "Drug model unverified" in html
    # The report writes micrograms as mcg, exactly as the screen does (ISMP).
    assert "15 mcg/L" in html
    assert "ug/L" not in html
    assert "10 to 22 mcg/L" in html
    assert "doi:10.1111/x" in html
    assert "abc123" in html
    # Each assumption is a sentence, not a bare code: a code alone means nothing on paper.
    assert "A-0028: " in html
    assert "A-0035: " in html
    assert "A-0028, A-0035" not in html


def test_every_value_and_name_is_escaped() -> None:
    html = render_report(report(title="<script>alert(1)</script>", notes=['"&<b>']))
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "&quot;&amp;&lt;b&gt;" in html


def test_offline_and_script_free() -> None:
    html = render_report(report())
    assert "<script" not in html.lower()
    assert not re.search(r"(src|href)\s*=\s*\"?https?://", html)


def test_chart_has_band_and_median_and_a_text_alternative() -> None:
    html = render_report(report())
    assert "<polygon" in html
    assert "<polyline" in html
    assert 'role="img"' in html
    assert "5th to 95th percentile" in html


def test_an_empty_time_course_draws_no_chart() -> None:
    html = render_report(report(plasma=Band("h", "ug/L", [], [], [], [])))
    assert "<svg" not in html
