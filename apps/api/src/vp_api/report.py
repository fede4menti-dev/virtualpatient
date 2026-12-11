"""Turns a finished doctor-screen run into the report the reporting package renders.

Only copies what the run already holds; it works nothing out, so the report can never show a
number the screen did not.
"""

from typing import TYPE_CHECKING

from vp_reporting import Band, Citation, Range, Report

if TYPE_CHECKING:
    from vp_api.clinician import ClinicianRequest, ClinicianResponse

ROUTE_NAMES = {
    "iv_bolus": "Intravenous bolus",
    "iv_infusion": "Intravenous infusion (constant rate)",
    "oral": "Oral",
}


def _q(v: float, unit: str) -> str:  # units-ok: display formatting, unit given alongside
    return f"{v:g} {unit}"


def to_report(req: "ClinicianRequest", res: "ClinicianResponse") -> Report:
    """Map request and response to a report; every value keeps its unit and range."""
    regimen = [
        ("Drug", res.drug),
        ("Route", ROUTE_NAMES.get(req.route, req.route)),
        ("Dose", f"{req.dose:~P}"),
        ("Number of doses", str(req.number_of_doses)),
    ]
    if req.interval is not None:
        regimen.append(("Time between doses", f"{req.interval:~P}"))
    if req.infusion_duration is not None:
        regimen.append(("Infusion duration (each dose)", f"{req.infusion_duration:~P}"))
    k = res.kidney
    patient = [
        ("Sex", req.sex),
        ("Age", f"{req.age:~P}"),
        ("Serum creatinine", f"{req.creatinine:~P}"),
        ("eGFR", f"{_q(round(k.egfr_ml_min_173), 'mL/min/1.73 m²')} ({k.formula})"),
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
        f"Clearance check: predicted {cc.predicted_p50:.3g} L/h "
        f"(5th to 95th percentile {cc.predicted_p05:.3g} to {cc.predicted_p95:.3g}); observed "
        f"{cc.observed_mean:g} ± {cc.observed_sd:g} L/h (mean ± SD) in {cc.observed_source}.",
    ]
    extra: list[tuple[str, list[str]]] = []
    if res.tdm is not None:
        t = res.tdm
        b, a = t.clearance_before, t.clearance_after
        extra.append(
            (
                "Update with measured levels",
                [
                    f"{t.n_levels} measured level(s); method: {t.method}.",
                    f"Clearance before: {b.p50:.3g} L/h ({b.p05:.3g} to {b.p95:.3g}).",
                    f"Clearance after: {a.p50:.3g} L/h ({a.p05:.3g} to {a.p95:.3g}).",
                    *(
                        f"After update, {m.name}: {m.p50:.3g} {m.unit} ({m.p05:.3g} to {m.p95:.3g})"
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
