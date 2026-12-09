"""Knowledge-base snapshots (P0-11; ARCHITECTURE §4.3, DES-013).

A snapshot pins the exact set of record versions a simulation may use, with the verification
status each had at snapshot time. Verified and unverified records are included (unverified
ones cap the grade at C downstream); disputed and deprecated ones are excluded.
Snapshots are immutable.

Revision ID: 0003_kb_snapshot
Revises: 0002_audit
Create Date: 2026-12-09
"""

from alembic import op

revision = "0003_kb_snapshot"
down_revision = "0002_audit"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE TABLE evidence.kb_snapshot (
  snapshot_id      text PRIMARY KEY CHECK (snapshot_id ~ '^[0-9a-f]{64}$'),
  include_fixtures boolean NOT NULL,
  created_by       text NOT NULL CHECK (length(trim(created_by)) > 0),
  note             text,
  created_at       timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE evidence.kb_snapshot_member (
  snapshot_id  text NOT NULL REFERENCES evidence.kb_snapshot(snapshot_id),
  record_id    uuid NOT NULL,
  version      integer NOT NULL,
  status       evidence.verification_status NOT NULL
                 CHECK (status IN ('verified', 'unverified')),
  PRIMARY KEY (snapshot_id, record_id, version),
  FOREIGN KEY (record_id, version) REFERENCES evidence.parameter_record(record_id, version)
);

CREATE TRIGGER kb_snapshot_immutable BEFORE UPDATE OR DELETE ON evidence.kb_snapshot
  FOR EACH ROW EXECUTE FUNCTION evidence.reject_change();
CREATE TRIGGER kb_snapshot_member_immutable BEFORE UPDATE OR DELETE
  ON evidence.kb_snapshot_member FOR EACH ROW EXECUTE FUNCTION evidence.reject_change();

GRANT SELECT, INSERT ON evidence.kb_snapshot, evidence.kb_snapshot_member TO vp_app;
"""

DOWNGRADE = r"""
DROP TABLE evidence.kb_snapshot_member;
DROP TABLE evidence.kb_snapshot;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
