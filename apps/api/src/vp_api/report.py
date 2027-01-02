"""Turns a finished doctor-screen run into the report the reporting package renders.

Only copies what the run already holds; it works nothing out, so the report can never show a
number the screen did not.
"""

from datetime import UTC, datetime
from typing import TYPE_CHECKING

import pint

from vp_api.ranges import RangesResponse, outside_notes
from vp_reporting import Band, Citation, Range, Report
from vp_reporting.display import number, pint_quantity, quantity, span

if TYPE_CHECKING:
    from vp_api.clinician import ClinicianRequest, ClinicianResponse

ROUTE_NAMES = {
    "iv_bolus": "Intravenous bolus",
    "iv_infusion": "Intravenous infusion (constant rate)",
    "oral": "Oral",
}


# Said on the screen's own report sheet, and missing from the saved file until a tester
# compared the two. An alert section that lists nothing reads as "nothing to worry about".
NO_SAFETY_CHECKS = (
    "No safety checks for this drug yet: QT, organ toxicity and dose-limit checks are not "
    "built, so no safety alert does not mean the regimen is safe."
)


def _q(v: float, unit: str) -> str:  # units-ok: display formatting, unit given alongside
    return quantity(v, unit)


def _pq(value: "pint.Quantity") -> str:  # units-ok: reads the unit off its argument
    return pint_quantity(value)


def _out_of_range(req: "ClinicianRequest", ranges: RangesResponse | None) -> list[str]:
    """What the screen says beside a box, for the inputs the report prints (F-205).

    A saved report is read away from the form that produced it, so an input far outside
    the usual range has to say so on the page itself. The sentences come from the same
    ranges the screen was given and are worded the same way.
    """
    if ranges is None:
        return []
    by_field = {f.field: f.ranges for f in ranges.fields}
    qualifier = "women" if req.sex == "female" else "men"
    notes: list[str] = []
    for field, value, unit in (
        ("age", float(req.age.to("year").magnitude), "years"),
        ("serum_creatinine", float(req.creatinine.to("umol/L").magnitude), "umol/L"),
        ("dose", float(req.dose.to("mg").magnitude), "mg"),
    ):
        notes.extend(
            f"{_FIELD_NAMES[field]}: {note}"
            for note in outside_notes(by_field.get(field, ()), value, unit, qualifier=qualifier)
        )
    return notes


_FIELD_NAMES = {
    "age": "Age",
    "serum_creatinine": "Serum creatinine",
    "dose": "Dose",
}


def to_report(
    req: "ClinicianRequest", res: "ClinicianResponse", ranges: RangesResponse | None = None
) -> Report:
    """Map request and response to a report; every value keeps its unit and range."""
    regimen = [
        ("Drug", res.drug),
        ("Route", ROUTE_NAMES.get(req.route, req.route)),
        ("Dose", _pq(req.dose)),
        ("Number of doses", str(req.number_of_doses)),
    ]
    if req.interval is not None:
        regimen.append(("Time between doses", _pq(req.interval)))
    if req.infusion_duration is not None:
        regimen.append(("Infusion duration (each dose)", _pq(req.infusion_duration)))
    k = res.kidney
    patient = [
        ("Sex", req.sex),
        ("Age", _pq(req.age)),
        ("Serum creatinine", _pq(req.creatinine)),
        ("eGFR", f"{_q(k.egfr_ml_min_173, 'mL/min/1.73m^2')} ({k.formula})"),
        ("Checklist", "none of the exclusions apply (confirmed by the user)"),
        ("Body used", res.body_note),
    ]
    headline = [Range(m.name, m.unit, m.p05, m.p50, m.p95, m.explanation) for m in res.headline]
    cc = res.clearance_check
    notes = [
        res.peak_note,
        res.variability,
        res.renal_note,
        k.note,
        *k.flags,
        f"Clearance check: predicted {_q(cc.predicted_p50, 'L/h')} "
        f"(5th to 95th percentile {span(cc.predicted_p05, cc.predicted_p95, 'L/h')}); observed "
        f"{number(cc.observed_mean)} ± {_q(cc.observed_sd, 'L/h')} (mean ± SD) in "
        f"{cc.observed_source}.",
    ]
    alerts = [
        f"Check this result: {w}"
        for w in (*_out_of_range(req, ranges), *k.flags, *(res.tdm.warnings if res.tdm else ()))
    ]
    extra: list[tuple[str, list[str]]] = [("Alerts", [*alerts, NO_SAFETY_CHECKS])]
    if res.tdm is not None:
        t = res.tdm
        b, a = t.clearance_before, t.clearance_after
        extra.append(
            (
                "Update with measured levels",
                [
                    f"{t.n_levels} measured level(s); method: {t.method}.",
                    f"Clearance before: {_q(b.p50, 'L/h')} ({span(b.p05, b.p95, 'L/h')}).",
                    f"Clearance after: {_q(a.p50, 'L/h')} ({span(a.p05, a.p95, 'L/h')}).",
                    *(
                        f"After update, {m.name}: {_q(m.p50, m.unit)} "
                        f"({span(m.p05, m.p95, m.unit)})"
                        for m in t.headline_after
                    ),
                    *t.warnings,
                ],
            )
        )
    s = res.snapshot
    snap = [
        ("Snapshot ID", s.snapshot_id),
        ("Request hash", s.request_hash),
        ("Drug evidence bundle", s.drug_bundle),
        ("Physiology bundle", s.physiology_bundle),
        ("Equations bundle", s.equations_bundle),
        ("Code version", s.code_commit),
        ("Solver", s.solver),
        ("Random seed", str(s.seed)),
        ("Simulated patients", str(s.samples)),
        # When the file was made. A saved report with no date cannot be placed in time later.
        ("Report written", datetime.now(UTC).strftime("%d %B %Y, %H:%M UTC")),
    ]
    return Report(
        title=f"VirtualPatient simulation: {res.drug}",
        grade=res.grade.value,
        grade_reasons=[r.message for r in res.grade_reasons],
        patient=patient,
        regimen=regimen,
        headline=headline,
        plasma=Band(
            res.times_unit,
            res.plasma.unit,
            res.times,
            res.plasma.p05,
            res.plasma.p50,
            res.plasma.p95,
        ),
        notes=[n for n in notes if n],
        assumptions=res.assumptions,
        citations=[Citation(c.key, c.identifier, c.title, c.year) for c in res.citations],
        snapshot=snap,
        extra_sections=extra,
    )
