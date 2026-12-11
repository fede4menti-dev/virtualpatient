"""CSV lab export importer (SPEC §5 step 1).

Expected header (case-insensitive, any order): ``loinc,value,unit,date``. One row per result.
Rows whose LOINC code is not one this app uses are listed as unread, never guessed at.
"""

import csv
import io
from datetime import date

from vp_ingest.fhir import LOINC, OBSERVATIONS
from vp_ingest.model import Candidate, ImportResult, SourceLocation

REQUIRED = ("loinc", "value", "unit", "date")


class CsvError(ValueError):
    """The upload is not a CSV in the expected layout."""


def read_csv(raw: bytes, document: str) -> tuple[list[Candidate], list[str]]:
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise CsvError(f"not UTF-8 text: {e}") from e
    reader = csv.DictReader(io.StringIO(text))
    header = [h.strip().lower() for h in reader.fieldnames or []]
    missing = [h for h in REQUIRED if h not in header]
    if missing:
        raise CsvError(f"missing column(s): {', '.join(missing)} (need {', '.join(REQUIRED)})")
    out: list[Candidate] = []
    unread: list[str] = []
    for n, row in enumerate(reader, start=2):
        r = {k.strip().lower(): (v or "").strip() for k, v in row.items() if k}
        code = r["loinc"]
        name = OBSERVATIONS.get(code)
        where = f"row {n}"
        if name is None:
            unread.append(f"{where} (LOINC {code or 'missing'})")
            continue
        try:
            when = date.fromisoformat(r["date"]) if r["date"] else None
        except ValueError:
            unread.append(f"{where}: date {r['date']!r} is not YYYY-MM-DD")
            continue
        out.append(
            Candidate(
                id=f"c{len(out) + 1}",
                name=name,
                value=r["value"],
                unit=r["unit"] or None,
                observed_on=when,
                source=SourceLocation(document, where, ",".join(r[h] for h in REQUIRED)),
                extraction="structured",
                confidence=1,
                code=f"{LOINC}|{code}",
            )
        )
    return out, unread


def import_csv(raw: bytes, document: str, reference: date, stale_after_days: int) -> ImportResult:
    from vp_ingest.review import finish  # noqa: PLC0415

    cands, unread = read_csv(raw, document)
    return finish(document, cands, unread, reference, stale_after_days)
