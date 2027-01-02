"""Read a text-based lab report PDF into candidate fields for review (SPEC §5 steps 2 and 3).

What it reads, and nothing else: serum creatinine, weight, height, sex at birth and date of
birth. Each value keeps the page and the box it was read from, so the reviewer can compare it
with the page. Rules (rule 6, §14 "no silent defaults"):

* A value is only taken when its label, a number and (for measurements) a unit sit on the same
  line. A missing or unknown unit is passed on as it is, and the checks block it: never assumed.
* Lines that look like creatinine but are not serum creatinine (urine, clearance, ratios, eGFR)
  are listed as not read, never used.
* Dates are read in day/month/year order (UK first, decision Q2). When the day and month could
  be swapped, the value carries a warning saying how it was read. A date that only makes sense
  month-first is not read.
* A value with other numbers on its line (cumulative reports with older results in columns) is
  read with lower confidence and a warning to check it is the current result.
* "Gender" is not sex at birth, so it is not read.
* A PDF with no text layer (a scan) is refused: OCR is not built yet.

Confidence is an ordinal rank for the reviewer (clear line or not), not a calibrated
probability (docs/MODEL_ASSUMPTIONS.md A-0043). Nothing here is sent anywhere: pdfplumber runs
inside this process.
"""

import re
from dataclasses import dataclass, replace
from datetime import date
from io import BytesIO
from typing import Any

import pdfplumber
import pint

from vp_ingest.model import (
    Box,
    Candidate,
    FieldName,
    ImportResult,
    Issue,
    Severity,
    SourceLocation,
)
from vp_ingest.review import finish
from vp_units import UnitsError, quantity

MAX_BYTES = 10_000_000  # literal-ok: upload size guard (resource limit, not clinical)
MAX_PAGES = 20  # literal-ok: page-count guard (resource limit, not clinical)
RENDER_DPI = 150  # literal-ok: page image resolution for the review screen (display only)
LINE_TOLERANCE = 3  # literal-ok: PDF points; words whose tops differ by less share a line

CONFIDENCE_CLEAR = 0.9  # literal-ok: ordinal rank, see A-0043 (not a probability)
CONFIDENCE_UNCLEAR = 0.6  # literal-ok: ordinal rank, see A-0043 (not a probability)


class PdfError(ValueError):
    """The PDF cannot be read; the message says why and what to do instead."""


@dataclass(frozen=True)
class PageImage:
    number: int
    width: float  # units-ok: PDF points
    height: float  # units-ok: PDF points
    png: bytes


@dataclass(frozen=True)
class _Word:
    text: str
    x0: float
    x1: float
    top: float
    bottom: float


@dataclass(frozen=True)
class _Line:
    page: int
    index: int
    words: tuple[_Word, ...]

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)

    def box(self, first: int, last: int) -> Box:
        ws = self.words[first : last + 1]
        return Box(
            self.page,
            round(min(w.x0 for w in ws), 1),
            round(min(w.top for w in ws), 1),
            round(max(w.x1 for w in ws), 1),
            round(max(w.bottom for w in ws), 1),
        )

    def word_span(self, start: int, end: int) -> tuple[int, int]:
        """Indexes of the first and last word overlapping text[start:end]."""
        pos, hits = 0, []
        for i, w in enumerate(self.words):
            if pos < end and start < pos + len(w.text):
                hits.append(i)
            pos += len(w.text) + 1
        return hits[0], hits[-1]


MEASURED_LABELS: dict[str, FieldName] = {
    "creatinine": FieldName.CREATININE,
    "weight": FieldName.WEIGHT,
    "height": FieldName.HEIGHT,
}
EXCLUDE: dict[FieldName, frozenset[str]] = {
    FieldName.CREATININE: frozenset(
        {"urine", "urinary", "clearance", "ratio", "egfr", "gfr", "kinase", "acr", "pcr"}
        | {"24h", "24hr", "24-hour", "fluid"}
    ),
    FieldName.WEIGHT: frozenset(
        {"birth", "molecular", "ideal", "lean", "dry", "target", "change", "loss", "gain"}
    ),
    FieldName.HEIGHT: frozenset({"fundal", "knee"}),
}
"""Words that make a line something else (urine creatinine, birth weight...): not read."""

WHAT: dict[FieldName, str] = {
    FieldName.CREATININE: "serum creatinine",
    FieldName.WEIGHT: "the patient's current weight",
    FieldName.HEIGHT: "the patient's height",
}

FLAGS = frozenset({"H", "L", "HH", "LL", "*", "HIGH", "LOW", "A", "!"})
"""Lab high/low markers that can sit between a value and its unit."""

UNIT_SPELLINGS: dict[str, str] = {
    "KG": "kg",
    "Kg": "kg",
    "CM": "cm",
    "Cm": "cm",
    "µmol/L": "umol/L",
    "µmol/l": "umol/L",
    "μmol/L": "umol/L",
    "μmol/l": "umol/L",
    "UMOL/L": "umol/L",
    "umol/l": "umol/L",
}
"""Same unit, other spelling. Each use is shown to the reviewer (UNIT_SPELLING), never silent."""

ALL_LABELS = frozenset({*MEASURED_LABELS, "sex", "gender", "dob", "birth"})

NUMBER = re.compile(r"^([<>≤≥]?\d[\d.,]*)([A-Za-zµμ%].*)?$")
RANGE = re.compile(r"[(\[]?\s*\d+(?:\.\d+)?\s*(?:-|–|to)\s*\d+(?:\.\d+)?\s*[)\]]?")  # noqa: RUF001
DOB_LABEL = re.compile(r"\b(?:dob|d\.o\.b\.?|date of birth|birth date)\b", re.IGNORECASE)
SAMPLE_LABEL = re.compile(
    r"\b(?:collected|collection(?: date)?|sample (?:date|taken)|specimen (?:date|taken)"
    r"|date (?:collected|of sample))\b",
    re.IGNORECASE,
)
ISO_DATE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
NUMERIC_DATE = re.compile(r"\b(\d{1,2})[/.](\d{1,2})[/.](\d{4})\b")
NAMED_DATE = re.compile(r"\b(\d{1,2})[ -]([A-Za-z]{3,9})\.?[ -](\d{4})\b")
FULL_MONTHS = (
    "january",
    "february",
    "march",
    "april",
    "may",
    "june",
    "july",
    "august",
    "september",
    "october",
    "november",
    "december",
)
ABBREV = 3  # literal-ok: month abbreviations are the first three letters (jan, feb...)
MONTHS = {m[:ABBREV]: i + 1 for i, m in enumerate(FULL_MONTHS)}
LAST_MONTH = len(FULL_MONTHS)


def _strip(t: str) -> str:
    return t.lower().strip(":;,.()[]")


def _unit(tok: str) -> tuple[str | None, Issue | None]:
    """The unit this token names, or None if it is not a unit."""
    fixed = UNIT_SPELLINGS.get(tok)
    try:
        quantity(1.0, fixed or tok)
    except (UnitsError, pint.PintError, ValueError, TypeError):
        return None, None
    if fixed:
        return fixed, Issue("UNIT_SPELLING", Severity.INFO, f"unit {tok!r} read as {fixed!r}")
    return tok, None


@dataclass(frozen=True)
class _Date:
    value: date | None
    end: int
    """Where the date text ends in the line."""
    issue: Issue | None
    raw: str


def _numeric(m: re.Match[str]) -> tuple[date | None, Issue | None]:
    a, b, y = int(m[1]), int(m[2]), int(m[3])
    if b > LAST_MONTH:
        return None, None
    d = date(y, b, a)
    if a <= LAST_MONTH and a != b:
        return d, Issue(
            "DAY_MONTH_ORDER",
            Severity.WARNING,
            f"{m[0]} read as {d.day} {d:%B %Y} (day/month/year, UK order): check",
        )
    return d, None


def _named(m: re.Match[str]) -> date | None:
    name = m[2].lower()
    month = MONTHS.get(name[:ABBREV])
    if month is None or (len(name) > ABBREV and name not in FULL_MONTHS):
        return None
    return date(int(m[3]), month, int(m[1]))


def _first_date(text: str, start: int) -> _Date | None:
    """The first date in text[start:], read day first (UK order, decision Q2)."""
    found: list[tuple[int, re.Match[str], str]] = []
    for kind, rx in (("iso", ISO_DATE), ("num", NUMERIC_DATE), ("named", NAMED_DATE)):
        m = rx.search(text, start)
        if m:
            found.append((m.start(), m, kind))
    if not found:
        return None
    _, m, kind = min(found, key=lambda f: f[0])
    issue = None
    try:
        if kind == "iso":
            d: date | None = date(int(m[1]), int(m[2]), int(m[3]))
        elif kind == "named":
            d = _named(m)
        else:
            d, issue = _numeric(m)
    except ValueError:
        d, issue = None, None
    return _Date(d, m.end(), issue, m[0])


def _lines(raw: bytes) -> list[list[_Line]]:
    if len(raw) > MAX_BYTES:
        raise PdfError(f"this PDF is larger than {MAX_BYTES // 1_000_000} MB")
    if b"%PDF-" not in raw[:1024]:
        raise PdfError("this file is not a PDF")
    try:
        with pdfplumber.open(BytesIO(raw)) as pdf:
            if len(pdf.pages) > MAX_PAGES:
                raise PdfError(
                    f"this PDF has {len(pdf.pages)} pages; at most {MAX_PAGES} pages are read"
                )
            pages = []
            for pn, page in enumerate(pdf.pages, start=1):
                words: list[dict[str, Any]] = page.extract_words()
                pages.append(_group(pn, words))
    except PdfError:
        raise
    except Exception as e:
        raise PdfError(
            f"could not read this PDF ({type(e).__name__}). If it is password protected, "
            "save an unlocked copy first."
        ) from e
    if not any(pages_lines for pages_lines in pages):
        raise PdfError(
            "this PDF has no text layer (it is probably a scan or a photo). Reading scans "
            "needs OCR, which is not built yet: type the values in on the Simulate page."
        )
    return pages


def _group(page: int, words: list[dict[str, Any]]) -> list[_Line]:
    ws = sorted(
        (_Word(w["text"], w["x0"], w["x1"], w["top"], w["bottom"]) for w in words),
        key=lambda w: (w.top, w.x0),
    )
    rows: list[list[_Word]] = []
    for w in ws:
        if rows and abs(rows[-1][0].top - w.top) < LINE_TOLERANCE:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [
        _Line(page, i, tuple(sorted(r, key=lambda w: w.x0))) for i, r in enumerate(rows, start=1)
    ]


@dataclass
class _Found:
    cands: list[Candidate]
    unread: list[str]


def _value_unit(
    toks: list[str], j: int, bracket_unit: tuple[str | None, Issue | None]
) -> tuple[str, str | None, int, list[Issue]]:
    """The number at toks[j] and its unit: glued, next token (after a flag), or from the label."""
    m = NUMBER.match(toks[j])
    assert m is not None
    value, glued = m[1], m[2]
    issues: list[Issue] = []
    if glued:
        u, note = _unit(glued)
        return value, u or glued, j, [note] if note else []
    k = j + 1
    if k + 1 < len(toks) and toks[k].upper() in FLAGS:
        issues.append(
            Issue(
                "FLAG_SKIPPED",
                Severity.INFO,
                f"{toks[k]!r} after the value was read as the lab's high/low flag",
            )
        )
        k += 1
    u, note = _unit(toks[k]) if k < len(toks) else (None, None)
    if u:
        return value, u, k, [*issues, *([note] if note else [])]
    unit, note = bracket_unit
    return value, unit, j, [*issues, *([note] if note else [])]


def _several_numbers(toks: list[str], last: int) -> bool:
    """Numbers after the unit other than a reference range (e.g. older results in columns)."""
    rest = []
    for t in toks[last + 1 :]:
        if _strip(t) in ALL_LABELS:
            break
        rest.append(t)
    return bool(re.search(r"\d", RANGE.sub("", " ".join(rest))))


def _measured(line: _Line, i: int, name: FieldName, found: _Found) -> Candidate | None:
    """Read label at word i, then a number and unit after it on the same line."""
    toks = [w.text for w in line.words]
    if {_strip(t) for t in toks} & EXCLUDE[name]:
        found.unread.append(
            f"page {line.page}, line {line.index}: {line.text!r} is not {WHAT[name]}; not read"
        )
        return None
    bracket_unit: tuple[str | None, Issue | None] = (None, None)
    j = i + 1
    while j < len(toks) and not NUMBER.match(toks[j]):
        if _strip(toks[j]) in ALL_LABELS:
            return None
        if toks[j].startswith("(") and toks[j].endswith(")") and _unit(toks[j][1:-1])[0]:
            bracket_unit = _unit(toks[j][1:-1])
        j += 1
    if j >= len(toks):
        found.unread.append(
            f"page {line.page}, line {line.index}: {line.text!r} has no number after the label"
        )
        return None
    value, unit, last, issues = _value_unit(toks, j, bracket_unit)
    unclear = _several_numbers(toks, last)
    if unclear:
        issues.append(
            Issue(
                "SEVERAL_NUMBERS",
                Severity.WARNING,
                "other numbers on this line (older results?): check this is the current one",
            )
        )
    own = _first_date(line.text, 0)
    when = None
    if own is not None:
        when = own.value
        issues.append(
            own.issue
            or Issue(
                "LINE_DATE",
                Severity.INFO,
                f"dated {own.raw} on its own line, so the page's sample date is not used",
            )
            if own.value
            else Issue(
                "DATE_NOT_READ",
                Severity.WARNING,
                f"this line has a date {own.raw!r} that is not a day/month/year date: "
                "enter the date",
            )
        )
    return Candidate(
        id=f"p{line.page}-l{line.index}-{name.value}",
        name=name,
        value=value,
        unit=unit,
        observed_on=when,
        source=_source(line, line.box(i, last)),
        extraction="text",
        confidence=CONFIDENCE_UNCLEAR if unclear else CONFIDENCE_CLEAR,
        issues=tuple(issues),
    )


def _source(line: _Line, box: Box) -> SourceLocation:
    where = f"page {box.page}, box ({box.x0:.0f},{box.top:.0f},{box.x1:.0f},{box.bottom:.0f})"
    return SourceLocation("", where, line.text[:200], box)  # literal-ok: excerpt length cap


def _sex(line: _Line, i: int, found: _Found) -> Candidate | None:
    toks = line.words
    if i + 1 >= len(toks):
        return None
    v = _strip(toks[i + 1].text)
    sex = {"female": "female", "f": "female", "male": "male", "m": "male"}.get(v)
    if sex is None:
        found.unread.append(
            f"page {line.page}, line {line.index}: sex {toks[i + 1].text!r} not understood "
            "(the model covers female and male only)"
        )
        return None
    box = line.box(i, i + 1)
    return Candidate(
        id=f"p{line.page}-l{line.index}-sex",
        name=FieldName.SEX,
        value=sex,
        unit=None,
        observed_on=None,
        source=_source(line, box),
        extraction="text",
        confidence=CONFIDENCE_CLEAR,
    )


def _dob(line: _Line, found: _Found) -> Candidate | None:
    m = DOB_LABEL.search(line.text)
    if m is None:
        return None
    d = _first_date(line.text, m.end())
    if d is None:
        return None
    if d.value is None:
        found.unread.append(
            f"page {line.page}, line {line.index}: date of birth {d.raw!r} is not a "
            "day/month/year date; not read"
        )
        return None
    first, last = line.word_span(m.start(), d.end)
    box = line.box(first, last)
    return Candidate(
        id=f"p{line.page}-l{line.index}-birth_date",
        name=FieldName.BIRTH_DATE,
        value=d.value.isoformat(),
        unit=None,
        observed_on=None,
        source=_source(line, box),
        extraction="text",
        confidence=CONFIDENCE_CLEAR,
        issues=(d.issue,) if d.issue else (),
    )


def _sample_dates(lines: list[_Line], found: _Found) -> list[_Date]:
    out: list[_Date] = []
    for line in lines:
        m = SAMPLE_LABEL.search(line.text)
        if m is None:
            continue
        d = _first_date(line.text, m.end())
        if d is None:
            continue
        if d.value is None:
            found.unread.append(
                f"page {line.page}, line {line.index}: sample date {d.raw!r} is not a "
                "day/month/year date; not read"
            )
            continue
        if all(d.value != o.value for o in out):
            out.append(d)
    return out


def _read_line(line: _Line, found: _Found) -> list[Candidate]:
    out: list[Candidate] = []
    low = [_strip(w.text) for w in line.words]
    for i, t in enumerate(low):
        c = None
        if t in MEASURED_LABELS:
            c = _measured(line, i, MEASURED_LABELS[t], found)
        elif t == "sex":
            c = _sex(line, i, found)
        if c:
            out.append(c)
    if "gender" in low and "sex" not in low:
        found.unread.append(
            f"page {line.page}, line {line.index}: {line.text!r} gives gender, not sex at "
            "birth; not read"
        )
    dob = _dob(line, found)
    return [*out, dob] if dob else out


MEASURED = frozenset({FieldName.CREATININE, FieldName.WEIGHT, FieldName.HEIGHT})


def _date_values(cands: list[Candidate], dates: list[_Date]) -> list[Candidate]:
    """Give lab values the page's sample date, or say why not."""
    if not dates:
        return cands
    if len(dates) == 1:
        d = dates[0]
        extra: tuple[Issue, ...] = (d.issue,) if d.issue else ()
        when = d.value
    else:
        shown = ", ".join(d.raw for d in dates)
        msg = f"several sample dates on this page ({shown}): enter the right one"
        extra, when = (Issue("SEVERAL_DATES", Severity.WARNING, msg),), None
    return [_with(c, when, extra) if c.name in MEASURED and not _own_date(c) else c for c in cands]


def _own_date(c: Candidate) -> bool:
    """The value's line carried its own date (read or not): the page date must not replace it."""
    return any(i.code in {"LINE_DATE", "DATE_NOT_READ", "DAY_MONTH_ORDER"} for i in c.issues)


def _page(lines: list[_Line], found: _Found) -> None:
    page_cands: list[Candidate] = []
    quiet = 0
    for line in lines:
        unread_before = len(found.unread)
        got = _read_line(line, found)
        page_cands.extend(got)
        if not got and len(found.unread) == unread_before and not SAMPLE_LABEL.search(line.text):
            quiet += 1
    found.cands.extend(_date_values(page_cands, _sample_dates(lines, found)))
    if quiet and lines:
        found.unread.append(
            f"page {lines[0].page}: {quiet} other line{'' if quiet == 1 else 's'} not "
            "read (this reader only looks for serum creatinine, weight, height, sex and date "
            "of birth)"
        )


def _with(c: Candidate, when: date | None, extra: tuple[Issue, ...]) -> Candidate:
    return replace(c, observed_on=when, issues=(*c.issues, *extra))


def import_pdf(raw: bytes, document: str, reference: date, stale_after_days: int) -> ImportResult:
    """Read a text-based lab report PDF. Raises PdfError if it cannot be read at all."""
    found = _Found([], [])
    for lines in _lines(raw):
        _page(lines, found)
    cands = [replace(c, source=replace(c.source, document=document)) for c in found.cands]
    return finish(document, cands, found.unread, reference, stale_after_days)


def render_pages(raw: bytes) -> list[PageImage]:
    """PNG images of each page for the review screen, with each page's size in PDF points."""
    _lines(raw)  # same size, type and page checks as import_pdf
    out = []
    with pdfplumber.open(BytesIO(raw)) as pdf:
        for pn, page in enumerate(pdf.pages, start=1):
            img = page.to_image(resolution=RENDER_DPI).original
            buf = BytesIO()
            img.save(buf, format="PNG", optimize=True)
            out.append(PageImage(pn, float(page.width), float(page.height), buf.getvalue()))
    return out


__all__ = ["PageImage", "PdfError", "import_pdf", "render_pages"]
