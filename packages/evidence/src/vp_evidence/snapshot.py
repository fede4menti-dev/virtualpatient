"""KB snapshot creation (P0-11, DES-013).

A snapshot contains the latest version of every record whose status is verified or
unverified; a record whose latest version is disputed or deprecated is excluded entirely
(an older version is never silently used instead). Test fixtures are excluded unless asked.
"""

import hashlib
from collections.abc import Iterable
from uuid import UUID

from sqlalchemy import Connection, text

_MEMBERS_SQL = text(
    """
    SELECT r.record_id, r.version, r.content_hash, s.status::text AS status
    FROM evidence.parameter_record r
    JOIN evidence.record_status s USING (record_id, version)
    WHERE r.version = (SELECT max(r2.version) FROM evidence.parameter_record r2
                       WHERE r2.record_id = r.record_id)
      AND s.status IN ('verified', 'unverified')
      AND (:include_fixtures OR NOT r.is_fixture)
    ORDER BY r.record_id, r.version
    """
)


def compute_snapshot_id(
    members: Iterable[tuple[UUID, int, str, str]], *, include_fixtures: bool
) -> str:
    """SHA-256 over sorted ``record_id:version:content_hash:status`` lines plus the fixture flag.

    Order-independent: the same set of members always gives the same id.
    """
    lines = sorted(f"{rid}:{ver}:{h}:{st}" for rid, ver, h, st in members)
    digest = hashlib.sha256()
    digest.update(f"include_fixtures={include_fixtures}\n".encode())
    for line in lines:
        digest.update(line.encode())
        digest.update(b"\n")
    return digest.hexdigest()


def create_snapshot(
    conn: Connection, *, created_by: str, include_fixtures: bool = False, note: str | None = None
) -> str:
    """Create (or reuse, if identical) a snapshot of the current KB. Returns its id."""
    rows = conn.execute(_MEMBERS_SQL, {"include_fixtures": include_fixtures}).all()
    members = [(r.record_id, r.version, r.content_hash, r.status) for r in rows]
    sid = compute_snapshot_id(members, include_fixtures=include_fixtures)
    inserted = conn.execute(
        text(
            "INSERT INTO evidence.kb_snapshot (snapshot_id, include_fixtures, created_by, note)"
            " VALUES (:s, :f, :by, :n) ON CONFLICT (snapshot_id) DO NOTHING RETURNING 1"
        ),
        {"s": sid, "f": include_fixtures, "by": created_by, "n": note},
    ).first()
    if inserted is not None and members:
        conn.execute(
            text(
                "INSERT INTO evidence.kb_snapshot_member (snapshot_id, record_id, version, status)"
                " VALUES (:s, :r, :v, CAST(:st AS evidence.verification_status))"
            ),
            [{"s": sid, "r": rid, "v": ver, "st": st} for rid, ver, _, st in members],
        )
    return sid
