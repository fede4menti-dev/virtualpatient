"""The parameter record's entity types, made the same list the draft model takes.

The table was created with ten entity types and the draft model with nine, and the two
lists were never the same: the model had ``reference_interval``, which the table did not
take, and the table had ``transporter`` and ``other``, which the model did not. A draft
holding a reference interval loaded, validated and passed every test that did not touch a
database, then failed at import with a row dump naming a UUID (docs/FAULT_LIST.md F-200,
the same fault one column over).

This adds ``reference_interval``, which the app already works in: a usual range for a
healthy adult is a record like any other, with a source and a locator, and the doctor
screen and every numeric box read them. The model gains ``transporter`` and ``other``, so
after this the two lists are identical, and
``packages/evidence/tests/test_draft_vocabularies.py`` fails if they drift again.

Nothing is removed, so every row already in the table stays valid.

Revision ID: 0007_entity_types
Revises: 0006_patient_sim
Create Date: 2026-12-29
"""

from alembic import op

revision = "0007_entity_types"
down_revision = "0006_patient_sim"
branch_labels = None
depends_on = None

UPGRADE = """
ALTER TABLE evidence.parameter_record
  DROP CONSTRAINT parameter_record_entity_type_check;
ALTER TABLE evidence.parameter_record
  ADD CONSTRAINT parameter_record_entity_type_check
  CHECK (entity_type IN
    ('drug', 'enzyme', 'transporter', 'tissue', 'organ', 'population',
     'equation_coefficient', 'plausibility_range', 'reference_interval', 'threshold',
     'other'));
"""

DOWNGRADE = """
DELETE FROM evidence.parameter_record WHERE entity_type = 'reference_interval';
ALTER TABLE evidence.parameter_record
  DROP CONSTRAINT parameter_record_entity_type_check;
ALTER TABLE evidence.parameter_record
  ADD CONSTRAINT parameter_record_entity_type_check
  CHECK (entity_type IN
    ('drug', 'enzyme', 'transporter', 'tissue', 'organ', 'population',
     'equation_coefficient', 'plausibility_range', 'threshold', 'other'));
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
