"""Extraction notes on parameter records (DES-012 drafts imported into the KB).

A verifier needs what the extractor wrote down: how the value was checked (primary text or
secondary sources), which secondary sources were used, and any note (for example that a value
is derived from a worked example rather than printed). Nullable: older records have none.
Records stay immutable; these columns are set on insert only.

Revision ID: 0004_record_notes
Revises: 0003_kb_snapshot
Create Date: 2026-12-10
"""

from alembic import op

revision = "0004_record_notes"
down_revision = "0003_kb_snapshot"
branch_labels = None
depends_on = None

UPGRADE = r"""
ALTER TABLE evidence.parameter_record
  ADD COLUMN check_basis text CHECK (check_basis IN ('primary_text', 'secondary_sources')),
  ADD COLUMN secondary_sources text[],
  ADD COLUMN note text;
"""

DOWNGRADE = r"""
ALTER TABLE evidence.parameter_record
  DROP COLUMN note,
  DROP COLUMN secondary_sources,
  DROP COLUMN check_basis;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
