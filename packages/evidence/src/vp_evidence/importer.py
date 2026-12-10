"""Import draft bundles into the knowledge base as unverified records (DES-012, SPEC §6).

Drafts enter the database exactly as they are: ``extraction_method`` and ``extracted_by`` come
from the bundle, and nothing is marked verified. Verification happens afterwards, in the
database, by people (two-person rule for dosing-critical records).

Idempotent: each draft record gets a stable id (UUID5 of bundle id and key). Re-importing an
unchanged record does nothing; a changed record becomes a new version with a change note, so
history is kept (records are immutable).

Licences: a draft source has no licence of its own yet. Imported sources point to the licence
row ``LITERATURE_PENDING``, which is left unreviewed on purpose so the licence check keeps
flagging it until someone reads the article's terms (DATA_SOURCES.md, PubMed / Europe PMC row).
"""

import json
import uuid
from dataclasses import dataclass

from sqlalchemy import Connection, text

from vp_core import canonical_hash
from vp_evidence.drafts import DraftBundle, DraftRecord, DraftSource

NAMESPACE = uuid.UUID("6f1c2a8e-4b7d-5e90-9a3c-1d2e3f405162")
"""Fixed namespace for draft record ids. Changing it would duplicate every imported record."""

LITERATURE_PENDING = "literature-citation-pending-review"
LICENCE_TERMS = (
    "Numeric values cited from a published article, with full attribution; the article text "
    "is not stored. The article's own licence has not been reviewed yet."
)


@dataclass(frozen=True)
class ImportSummary:
    bundle_id: str
    inserted: int
    new_versions: int
    unchanged: int


def draft_record_id(bundle_id: str, key: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, f"{bundle_id}/{key}")


def _content(bundle: DraftBundle, r: DraftRecord) -> dict[str, object]:
    return {"bundle_id": bundle.bundle_id, "record": r.model_dump(mode="json")}


def _ensure_licence(c: Connection) -> None:
    c.execute(
        text(
            "INSERT INTO evidence.licence (licence_id, name, url, terms_summary, allows_storage,"
            " allows_redistribution, share_alike) VALUES (:l, 'Literature citation (licence"
            " not yet reviewed)', 'https://www.ncbi.nlm.nih.gov/pmc/about/copyright/', :t,"
            " true, false, false) ON CONFLICT (licence_id) DO NOTHING"
        ),
        {"l": LITERATURE_PENDING, "t": LICENCE_TERMS},
    )


def _source_id(c: Connection, s: DraftSource) -> uuid.UUID:
    found = c.execute(
        text("SELECT source_id FROM evidence.source WHERE kind = :k AND identifier = :i"),
        {"k": s.kind, "i": s.identifier},
    ).scalar_one_or_none()
    if found is not None:
        return uuid.UUID(str(found))
    sid = uuid.uuid4()
    c.execute(
        text(
            "INSERT INTO evidence.source (source_id, kind, identifier, title, year, url,"
            " licence_id) VALUES (:s, :k, :i, :t, :y, :u, :l)"
        ),
        {
            "s": sid,
            "k": s.kind,
            "i": s.identifier,
            "t": s.title,
            "y": s.year,
            "u": s.url,
            "l": LITERATURE_PENDING,
        },
    )
    return sid


def _latest(c: Connection, rid: uuid.UUID) -> tuple[int, str] | None:
    row = c.execute(
        text(
            "SELECT version, content_hash FROM evidence.parameter_record WHERE record_id = :r"
            " ORDER BY version DESC LIMIT 1"
        ),
        {"r": rid},
    ).first()
    return None if row is None else (int(row.version), str(row.content_hash))


def _distribution(r: DraftRecord) -> str | None:
    if r.ci_low is None and r.ci_high is None:
        return None
    return json.dumps(
        {
            "type": "reported_interval",
            "ci_low": r.ci_low,
            "ci_high": r.ci_high,
            "ci_level": r.ci_level,
        }
    )


def import_bundle(c: Connection, bundle: DraftBundle) -> ImportSummary:
    """Insert or version every record of ``bundle``. Runs inside the caller's transaction."""
    _ensure_licence(c)
    sources = {s.key: _source_id(c, s) for s in bundle.sources}
    inserted = new_versions = unchanged = 0
    for r in bundle.records:
        rid = draft_record_id(bundle.bundle_id, r.key)
        digest = canonical_hash(_content(bundle, r))
        latest = _latest(c, rid)
        if latest is not None and latest[1] == digest:
            unchanged += 1
            continue
        version = 1 if latest is None else latest[0] + 1
        entity_ref, _, name = r.key.partition(".")
        dist = _distribution(r)
        c.execute(
            text(
                "INSERT INTO evidence.parameter_record (record_id, version, name, entity_type,"
                " entity_ref, value_kind, value, unit, dimension, distribution, population,"
                " source_id, source_locator, extraction_method, extracted_by, dosing_critical,"
                " is_fixture, change_note, content_hash, check_basis, secondary_sources, note)"
                " VALUES (:rid, :ver, :name, :et, :er, :vk, CAST(:val AS float8), :unit, :dim,"
                " CAST(:dist AS jsonb), CAST(:pop AS jsonb), :sid, :loc, :em, :eb, :dc, false,"
                " :cn, :h, :cb, :sec, :note)"
            ),
            {
                "rid": rid,
                "ver": version,
                "name": name,
                "et": r.entity_type,
                "er": entity_ref,
                "vk": "point" if dist is None else "distribution",
                "val": r.value,
                "unit": r.unit,
                "dim": str(r.dimension),
                "dist": dist,
                "pop": json.dumps(r.population),
                "sid": sources[r.source],
                "loc": r.source_locator,
                "em": bundle.extraction_method,
                "eb": bundle.extracted_by,
                "dc": r.dosing_critical,
                "cn": None
                if version == 1
                else f"re-imported from draft bundle {bundle.bundle_id}@{bundle.hash[:12]}",
                "h": digest,
                "cb": r.check.value,
                "sec": list(r.secondary) or None,
                "note": r.note,
            },
        )
        if version == 1:
            inserted += 1
        else:
            new_versions += 1
    return ImportSummary(bundle.bundle_id, inserted, new_versions, unchanged)
