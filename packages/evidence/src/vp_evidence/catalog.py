"""Evidence catalog: the read side of the Evidence Library (SPEC §6, §11.3 item 8; P0-18).

Two stores give the same view of a record:

* ``DatabaseCatalog``: the PostgreSQL knowledge base. Shows the latest version of every record
  with its status from ``evidence.record_status`` (status is derived from verification events,
  never stored). Verification actions are written as events; the integrity rules (two-person
  rule, no action on deprecated records, comments required) are enforced by the database and
  surface here as ``EvidenceRuleViolation``.
* ``DraftCatalog``: the JSON draft bundles in ``kb/drafts`` (DES-012). Read-only. Every draft
  record is ``unverified`` by definition: drafts never become verified without being imported
  into the database and verified there.

Values cross this boundary as strings (no floats at module boundaries), with their unit.
"""

from collections import Counter
from collections.abc import Iterable, Sequence
from enum import StrEnum
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from vp_evidence.drafts import DraftBundle, DraftRecord, load_bundle


class RecordStatus(StrEnum):
    UNVERIFIED = "unverified"
    VERIFIED = "verified"
    DISPUTED = "disputed"
    DEPRECATED = "deprecated"


class VerificationAction(StrEnum):
    VERIFY = "verify"
    DISPUTE = "dispute"
    RESOLVE = "resolve"
    DEPRECATE = "deprecate"


class CatalogSource(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: str
    identifier: str
    title: str
    year: int | None
    url: str | None
    pmid: str | None = None
    access_note: str | None = None
    """How the extractor reached the text (e.g. 'PMC6951851, read 2026-12-10')."""


class CatalogEntry(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: str
    store: Literal["draft", "database"]
    name: str
    entity_type: str
    entity_ref: str
    value_kind: str
    value: str | None
    unit: str
    dimension: str
    ci_low: str | None = None
    ci_high: str | None = None
    ci_level: str | None = None
    population: dict[str, Any]
    status: RecordStatus
    dosing_critical: bool
    source: CatalogSource
    source_locator: str
    check_basis: str | None = None
    secondary: tuple[str, ...] = ()
    note: str | None = None
    extraction_method: str
    extracted_by: str
    version: int
    bundle: str | None = None
    quality_grade: str | None = None
    verifiers: int = 0
    """Distinct people whose verification counts (since the last dispute or resolve)."""
    verifiers_needed: int = 1
    """2 for dosing-critical AI-assisted records (the AI is not one of the two people)."""


def verifiers_needed(*, dosing_critical: bool, extraction_method: str) -> int:
    """Mirror of the database rule (migration 0005), for drafts not yet in the database."""
    return 2 if dosing_critical and extraction_method == "assisted" else 1  # literal-ok: rule


class CatalogQuery(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str | None = Field(default=None, max_length=200)
    status: RecordStatus | None = None
    entity_type: str | None = Field(default=None, max_length=64)
    limit: int = Field(default=100, ge=1, le=500)
    offset: int = Field(default=0, ge=0)


class TypeCount(BaseModel):
    """One ``entity_type`` and how many records have it, for the Type filter's options."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    entity_type: str
    count: int


class CatalogPage(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    items: tuple[CatalogEntry, ...]
    total: int
    store: Literal["draft", "database"]


class EvidenceRuleViolation(Exception):  # noqa: N818  (domain name, not an "Error" suffix)
    """A verification action broke an integrity rule enforced by the database."""


def _matches_text(entry: CatalogEntry, needle: str) -> bool:
    hay = " ".join(
        [
            entry.name,
            entry.entity_ref,
            # The key as every screen prints it. Without this, a reader who copies
            # "vancomycin.cl_typical" off a result and pastes it here is told there is no
            # such record, because the two halves only ever matched apart (F-193).
            f"{entry.entity_ref}.{entry.name}",
            entry.entity_type,
            entry.source.title,
            entry.source.identifier,
            entry.note or "",
        ]
    ).lower()
    return all(word in hay for word in needle.lower().split())


def _filter(entries: Iterable[CatalogEntry], query: CatalogQuery) -> list[CatalogEntry]:
    out = []
    for e in entries:
        if query.status is not None and e.status != query.status:
            continue
        if query.entity_type is not None and e.entity_type != query.entity_type:
            continue
        if query.text and not _matches_text(e, query.text):
            continue
        out.append(e)
    return out


# ---------------------------------------------------------------------------- drafts


def _draft_entry(bundle: DraftBundle, record: DraftRecord) -> CatalogEntry:
    entity_ref, _, name = record.key.partition(".")
    src = bundle.source(record.source)
    return CatalogEntry(
        id=f"draft:{bundle.bundle_id}:{record.key}",
        store="draft",
        name=name,
        entity_type=record.entity_type,
        entity_ref=entity_ref,
        value_kind="point",
        value=record.value,
        unit=record.unit,
        dimension=str(record.dimension),
        ci_low=record.ci_low,
        ci_high=record.ci_high,
        ci_level=record.ci_level,
        population=dict(record.population),
        status=RecordStatus.UNVERIFIED,
        dosing_critical=record.dosing_critical,
        source=CatalogSource(
            kind=src.kind,
            identifier=src.identifier,
            title=src.title,
            year=src.year,
            url=src.url,
            pmid=src.pmid,
            access_note=src.full_text_access,
        ),
        source_locator=record.source_locator,
        check_basis=record.check.value,
        secondary=record.secondary,
        note=record.note,
        extraction_method=bundle.extraction_method,
        extracted_by=bundle.extracted_by,
        version=1,
        bundle=f"{bundle.bundle_id}@{bundle.hash[:12]}",
        verifiers_needed=verifiers_needed(
            dosing_critical=record.dosing_critical, extraction_method=bundle.extraction_method
        ),
    )


class DraftCatalog:
    """Read-only catalog over draft bundles. Loaded once; bundles are validated on load."""

    store: Literal["draft"] = "draft"

    def __init__(self, paths: Sequence[Path]) -> None:
        if not paths:
            raise ValueError("DraftCatalog needs at least one bundle path")
        entries: list[CatalogEntry] = []
        for p in paths:
            bundle = load_bundle(p)
            entries.extend(_draft_entry(bundle, r) for r in bundle.records)
        ids = [e.id for e in entries]
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate record id across draft bundles")
        self._entries = tuple(sorted(entries, key=lambda e: (e.entity_ref, e.name)))

    def search(self, query: CatalogQuery) -> CatalogPage:
        hits = _filter(self._entries, query)
        page = hits[query.offset : query.offset + query.limit]
        return CatalogPage(items=tuple(page), total=len(hits), store=self.store)

    def get(self, entry_id: str) -> CatalogEntry | None:
        return next((e for e in self._entries if e.id == entry_id), None)

    def entity_types(self) -> tuple[TypeCount, ...]:
        """Every entity_type present, most records first. The Type filter is built from this,
        so it can neither offer a type no record has nor hide one that records do have."""
        tally = Counter(e.entity_type for e in self._entries)
        return tuple(
            TypeCount(entity_type=t, count=n)
            for t, n in sorted(tally.items(), key=lambda kv: (-kv[1], kv[0]))
        )


# ---------------------------------------------------------------------------- database

_LATEST_SQL = """
WITH latest AS (
  SELECT DISTINCT ON (r.record_id) r.*
  FROM evidence.parameter_record r
  WHERE (:include_fixtures OR NOT r.is_fixture)
  ORDER BY r.record_id, r.version DESC
)
SELECT l.record_id, l.version, l.name, l.entity_type, l.entity_ref, l.value_kind,
       l.value::text AS value_text, l.unit, l.dimension, l.distribution, l.population,
       l.source_locator, l.extraction_method, l.extracted_by, l.dosing_critical,
       l.quality_grade, l.check_basis, l.secondary_sources, l.note,
       s.status::text AS status, v.verifiers, v.verifiers_needed,
       src.kind AS src_kind, src.identifier AS src_identifier, src.title AS src_title,
       src.year AS src_year, src.url AS src_url
FROM latest l
JOIN evidence.record_status s USING (record_id, version)
JOIN evidence.record_verification v USING (record_id, version)
JOIN evidence.source src ON src.source_id = l.source_id
"""


def _ci(distribution: Any, key: str) -> str | None:  # noqa: ANN401  (jsonb)
    """CI bound from the distribution JSON (ARCHITECTURE §4.1: ci_low, ci_high, ci_level)."""
    if not isinstance(distribution, dict) or distribution.get(key) is None:
        return None
    return str(distribution[key])


def _db_entry(row: Any) -> CatalogEntry:  # noqa: ANN401  (SQLAlchemy Row)
    dist = row.distribution
    return CatalogEntry(
        id=f"{row.record_id}@{row.version}",
        store="database",
        name=row.name,
        entity_type=row.entity_type,
        entity_ref=row.entity_ref,
        value_kind=row.value_kind,
        value=row.value_text,
        unit=row.unit,
        dimension=row.dimension,
        ci_low=_ci(dist, "ci_low"),
        ci_high=_ci(dist, "ci_high"),
        ci_level=_ci(dist, "ci_level"),
        population=dict(row.population),
        status=RecordStatus(row.status),
        dosing_critical=row.dosing_critical,
        source=CatalogSource(
            kind=row.src_kind,
            identifier=row.src_identifier,
            title=row.src_title,
            year=row.src_year,
            url=row.src_url,
        ),
        source_locator=row.source_locator,
        check_basis=row.check_basis,
        secondary=tuple(row.secondary_sources or ()),
        note=row.note,
        extraction_method=row.extraction_method,
        extracted_by=row.extracted_by,
        version=row.version,
        quality_grade=row.quality_grade,
        verifiers=row.verifiers,
        verifiers_needed=row.verifiers_needed,
    )


def parse_db_id(entry_id: str) -> tuple[str, int] | None:
    """``'<uuid>@<version>'`` to its parts, or None if malformed."""
    record_id, sep, ver = entry_id.partition("@")
    if (
        not sep
        or not ver.isdigit()
        or len(record_id) != len("00000000-0000-0000-0000-000000000000")
    ):
        return None
    return record_id, int(ver)


class DatabaseCatalog:
    """Catalog over the PostgreSQL knowledge base. Needs an open connection per call."""

    store: Literal["database"] = "database"

    def __init__(self, *, include_fixtures: bool = False) -> None:
        self._include_fixtures = include_fixtures

    def search(self, conn: Connection, query: CatalogQuery) -> CatalogPage:
        clauses = ["TRUE"]
        params: dict[str, Any] = {"include_fixtures": self._include_fixtures}
        if query.status is not None:
            clauses.append("status = :status")
            params["status"] = query.status.value
        if query.entity_type is not None:
            clauses.append("entity_type = :entity_type")
            params["entity_type"] = query.entity_type
        if query.text:
            for i, word in enumerate(query.text.split()):
                key = f"w{i}"
                clauses.append(
                    f"(name ILIKE :{key} OR entity_ref ILIKE :{key} OR src_title ILIKE :{key}"
                    f" OR src_identifier ILIKE :{key}"
                    # The key as the screens print it, so a pasted "entity.name" finds its
                    # one record instead of none (F-193).
                    f" OR entity_ref || '.' || name ILIKE :{key})"
                )
                params[key] = f"%{word}%"
        where = " AND ".join(clauses)
        base = f"SELECT * FROM ({_LATEST_SQL}) q WHERE {where}"  # noqa: S608  (no user text)
        total = conn.execute(text(f"SELECT count(*) FROM ({base}) c"), params).scalar_one()  # noqa: S608
        rows = conn.execute(
            text(f"{base} ORDER BY entity_ref, name LIMIT :limit OFFSET :offset"),
            {**params, "limit": query.limit, "offset": query.offset},
        ).all()
        return CatalogPage(items=tuple(_db_entry(r) for r in rows), total=total, store=self.store)

    def entity_types(self, conn: Connection) -> tuple[TypeCount, ...]:
        """Every entity_type present in the knowledge base, most records first."""
        rows = conn.execute(
            text(
                f"SELECT entity_type, count(*) AS n FROM ({_LATEST_SQL}) q "  # noqa: S608
                "GROUP BY entity_type ORDER BY n DESC, entity_type"
            ),
            {"include_fixtures": self._include_fixtures},
        ).all()
        return tuple(TypeCount(entity_type=r.entity_type, count=r.n) for r in rows)

    def get(self, conn: Connection, entry_id: str) -> CatalogEntry | None:
        parsed = parse_db_id(entry_id)
        if parsed is None:
            return None
        record_id, version = parsed
        sql = _LATEST_SQL.replace(
            "SELECT DISTINCT ON (r.record_id) r.*",
            "SELECT r.*",
        ).replace(
            "WHERE (:include_fixtures OR NOT r.is_fixture)",
            "WHERE (:include_fixtures OR NOT r.is_fixture)"
            " AND r.record_id = CAST(:rid AS uuid) AND r.version = :ver",
        )
        row = conn.execute(
            text(sql),
            {"include_fixtures": self._include_fixtures, "rid": record_id, "ver": version},
        ).first()
        return None if row is None else _db_entry(row)

    def act(
        self,
        conn: Connection,
        *,
        entry_id: str,
        actor: str,
        action: VerificationAction,
        comment: str | None,
    ) -> CatalogEntry:
        """Record a verification event. Integrity rules are the database's; violations raise
        ``EvidenceRuleViolation`` and nothing is written."""
        parsed = parse_db_id(entry_id)
        if parsed is None:
            raise EvidenceRuleViolation(f"malformed record id {entry_id!r}")
        record_id, version = parsed
        try:
            with conn.begin_nested():
                conn.execute(
                    text(
                        "INSERT INTO evidence.verification_event"
                        " (record_id, version, actor, action, comment)"
                        " VALUES (CAST(:rid AS uuid), :ver, :actor,"
                        " CAST(:action AS evidence.verification_action), :comment)"
                    ),
                    {
                        "rid": record_id,
                        "ver": version,
                        "actor": actor,
                        "action": action.value,
                        "comment": comment,
                    },
                )
        except DBAPIError as e:
            raise EvidenceRuleViolation(_db_message(e)) from e
        entry = self.get(conn, entry_id)
        if entry is None:  # pragma: no cover  (the insert's FK guarantees the record exists)
            raise EvidenceRuleViolation(f"record {entry_id} not found")
        return entry


def _db_message(e: DBAPIError) -> str:
    orig = e.orig
    diag = getattr(orig, "diag", None)
    primary = getattr(diag, "message_primary", None)
    return str(primary or orig or e).strip()
