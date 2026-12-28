"""Self-contained HTML report of one simulation (SPEC §11.3 screen 10, Phase 7).

The report repeats what the screen showed and adds nothing: every number arrives with its
unit and its 5th to 95th percentile range, the grade and every reason for it, the assumptions,
the full citation list and the reproducibility snapshot. It has no scripts and loads nothing
from the network, so it can be saved, printed or attached to a record as it is.

Every piece of text is HTML-escaped: values come from the user and from the knowledge base.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from html import escape

from vp_core.assumptions import sentence
from vp_reporting.display import number, quantity, span, unit

RESEARCH_BANNER = "Research use only. Not validated for clinical use."
DECISION_SUPPORT = "Decision support only. Not a prescription."


@dataclass(frozen=True)
class Range:
    """A summary value with its 5th to 95th percentile range."""

    name: str
    unit: str
    p05: float  # units-ok: display value, unit given in ``unit``
    p50: float  # units-ok: display value, unit given in ``unit``
    p95: float  # units-ok: display value, unit given in ``unit``
    explanation: str = ""


@dataclass(frozen=True)
class Band:
    """A time course with its band, for the report's chart."""

    time_unit: str
    unit: str
    times: Sequence[float]  # units-ok: display values, unit given in ``time_unit``
    p05: Sequence[float]  # units-ok: display values, unit given in ``unit``
    p50: Sequence[float]  # units-ok: display values, unit given in ``unit``
    p95: Sequence[float]  # units-ok: display values, unit given in ``unit``


@dataclass(frozen=True)
class Citation:
    key: str
    identifier: str
    title: str
    year: int


@dataclass(frozen=True)
class Report:
    """Everything one report shows. Built by the API from a finished run."""

    title: str
    grade: str
    grade_reasons: Sequence[str]
    patient: Sequence[tuple[str, str]]
    regimen: Sequence[tuple[str, str]]
    headline: Sequence[Range]
    plasma: Band
    notes: Sequence[str]
    assumptions: Sequence[str]
    citations: Sequence[Citation]
    snapshot: Sequence[tuple[str, str]]
    extra_sections: Sequence[tuple[str, Sequence[str]]] = field(default_factory=tuple)


def _fmt(x: float) -> str:  # units-ok: display formatting only
    """The screen's own number rules; see vp_reporting.display."""
    return number(x)


def _rows(pairs: Sequence[tuple[str, str]]) -> str:
    return "".join(f"<tr><th>{escape(k)}</th><td>{escape(v)}</td></tr>" for k, v in pairs)


def _chart(b: Band) -> str:
    """Inline SVG: shaded 5th to 95th percentile band and the median line, linear axes."""
    width, height, pad = 640, 260, 48  # literal-ok: chart geometry in pixels
    if not b.times:
        return ""
    t0, t1 = min(b.times), max(b.times)
    top = max(b.p95) or 1
    span = (t1 - t0) or 1

    def x(t: float) -> float:  # units-ok: pixel mapping
        return pad + (t - t0) / span * (width - 2 * pad)

    def y(c: float) -> float:  # units-ok: pixel mapping
        return height - pad - c / top * (height - 2 * pad)

    upper = " ".join(f"{x(t):.1f},{y(c):.1f}" for t, c in zip(b.times, b.p95, strict=True))
    lower = " ".join(
        f"{x(t):.1f},{y(c):.1f}" for t, c in reversed(list(zip(b.times, b.p05, strict=True)))
    )
    median = " ".join(f"{x(t):.1f},{y(c):.1f}" for t, c in zip(b.times, b.p50, strict=True))
    axis_unit = escape(unit(b.unit))
    tu = escape(unit(b.time_unit))
    base = height - pad
    return (
        f'<svg role="img" aria-label="Plasma concentration over time: median and 5th to 95th '
        f'percentile band" viewBox="0 0 {width} {height}" width="100%" '
        f'style="max-width:{width}px">'
        f'<polygon points="{upper} {lower}" fill="#9ec5e8" stroke="none"/>'
        f'<polyline points="{median}" fill="none" stroke="#1f4e79" stroke-width="2"/>'
        f'<line x1="{pad}" y1="{base}" x2="{width - pad}" y2="{base}" stroke="#555"/>'
        f'<line x1="{pad}" y1="{pad}" x2="{pad}" y2="{base}" stroke="#555"/>'
        f'<text x="{pad}" y="{base + 18}" font-size="12">{_fmt(t0)}</text>'
        f'<text x="{width - pad}" y="{base + 18}" font-size="12" text-anchor="end">'
        f"{_fmt(t1)} {tu}</text>"
        f'<text x="{pad - 6}" y="{pad + 4}" font-size="12" text-anchor="end">{_fmt(top)}</text>'
        f'<text x="{pad - 6}" y="{base}" font-size="12" text-anchor="end">0</text>'
        f'<text x="{pad}" y="{pad - 12}" font-size="12">Plasma ({axis_unit}). Line: median. '
        "Shaded: 5th to 95th percentile of simulated patients.</text>"
        "</svg>"
    )


_STYLE = """
body{font-family:system-ui,sans-serif;max-width:900px;margin:0 auto;padding:1rem;color:#111}
.banner{background:#7a4a00;color:#fff;padding:.5rem;font-weight:600}
.grade{border:2px solid #8b0000;padding:.5rem;margin:.75rem 0}
table{border-collapse:collapse;width:100%;margin:.5rem 0}
th,td{border:1px solid #999;padding:.25rem .5rem;text-align:left;vertical-align:top}
footer{border-top:2px solid #111;margin-top:1rem;padding-top:.5rem;font-weight:600}
@media print{.banner{color:#000;background:none;border:2px solid #000}}
"""


def render_report(r: Report) -> str:
    """Return the report as one HTML document (UTF-8, no scripts, no external resources)."""
    headline = "".join(
        f"<tr><td>{escape(m.name)}</td><td>{escape(quantity(m.p50, m.unit))}</td>"
        f"<td>{escape(span(m.p05, m.p95, m.unit))}</td>"
        f"<td>{escape(m.explanation)}</td></tr>"
        for m in r.headline
    )
    reasons = "".join(f"<li>{escape(x)}</li>" for x in r.grade_reasons)
    notes = "".join(f"<li>{escape(x)}</li>" for x in r.notes)
    cites = "".join(
        f"<li>[{escape(c.key)}] {escape(c.title)} ({c.year}). {escape(c.identifier)}</li>"
        for c in r.citations
    )
    extra = "".join(
        f"<h2>{escape(h)}</h2><ul>{''.join(f'<li>{escape(x)}</li>' for x in items)}</ul>"
        for h, items in r.extra_sections
    )
    # Spelled out, not as bare codes: on paper "A-0025, A-0026" tells its reader nothing
    # (docs/FAULT_LIST.md F-055). The text comes from docs/MODEL_ASSUMPTIONS.md through the
    # generated vp_core.assumptions, so the report and the review say the same thing.
    assumptions = "".join(f"<li>{escape(sentence(code))}</li>" for code in r.assumptions)
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en-GB"><head><meta charset="utf-8">'
        f"<title>{escape(r.title)}</title><style>{_STYLE}</style></head><body>"
        f'<div class="banner" role="note">{escape(RESEARCH_BANNER)}</div>'
        f"<h1>{escape(r.title)}</h1>"
        f'<div class="grade"><strong>Confidence grade {escape(r.grade)}</strong>'
        f"<ul>{reasons}</ul></div>"
        f"<h2>Patient</h2><table>{_rows(r.patient)}</table>"
        f"<h2>Regimen</h2><table>{_rows(r.regimen)}</table>"
        "<h2>Results</h2><table><tr><th>Quantity</th><th>Median</th>"
        f"<th>5th to 95th percentile</th><th>How it is worked out</th></tr>{headline}</table>"
        f"{_chart(r.plasma)}"
        f"<h2>Notes</h2><ul>{notes}</ul>"
        f"{extra}"
        f"<h2>Assumptions</h2><ul>{assumptions}</ul>"
        f"<h2>Sources</h2><ol>{cites}</ol>"
        f"<h2>Reproducibility snapshot</h2><table>{_rows(r.snapshot)}</table>"
        f"<footer>{escape(DECISION_SUPPORT)} {escape(RESEARCH_BANNER)}</footer>"
        "</body></html>\n"
    )
