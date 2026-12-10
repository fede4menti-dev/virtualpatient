"""Two people for AI-assisted dosing-critical records (fixes M-14).

Before: a dosing-critical record was verified by one verify event from anyone other than the
extractor. For an AI-assisted draft the "extractor" is the AI, so one person's check was
enough: the two-person rule was not met (the AI cannot be one of the two people; SPEC §6).

Now, counting distinct verifiers since the last dispute or resolve:

| Record                                   | Verifiers needed | Who counts                   |
|------------------------------------------|------------------|------------------------------|
| dosing-critical, extracted by hand        | 1                | anyone but the extractor     |
| dosing-critical, AI-assisted extraction   | 2 different      | people (not the extractor id)|
| not dosing-critical                       | 1                | anyone                       |

``evidence.record_verification`` exposes the count and the number needed, so the UI can say
"1 of 2". Status stays derived, never stored.

Revision ID: 0005_assisted_two_person
Revises: 0004_record_notes
Create Date: 2026-12-10
"""

from alembic import op

revision = "0005_assisted_two_person"
down_revision = "0004_record_notes"
branch_labels = None
depends_on = None

_AGG = """
WITH agg AS (
  SELECT record_id, version,
         bool_or(action = 'deprecate')                          AS deprecated,
         max(event_id) FILTER (WHERE action = 'dispute')        AS last_dispute,
         max(event_id) FILTER (WHERE action = 'resolve')        AS last_resolve,
         max(event_id) FILTER (WHERE action IN ('dispute', 'resolve')) AS last_reset
  FROM evidence.verification_event
  GROUP BY record_id, version
)
"""

UPGRADE = f"""CREATE VIEW evidence.record_verification AS
{_AGG}
SELECT r.record_id, r.version,
  (SELECT count(DISTINCT e.actor) FROM evidence.verification_event e
    WHERE e.record_id = r.record_id AND e.version = r.version AND e.action = 'verify'
      AND e.event_id > coalesce(a.last_reset, 0)
      AND (NOT r.dosing_critical OR e.actor <> r.extracted_by))::integer AS verifiers,
  (CASE WHEN r.dosing_critical AND r.extraction_method = 'assisted' THEN 2 ELSE 1 END)::integer
    AS verifiers_needed,
  coalesce(a.deprecated, false) AS deprecated,
  (a.last_dispute IS NOT NULL
    AND (a.last_resolve IS NULL OR a.last_dispute > a.last_resolve)) AS disputed
FROM evidence.parameter_record r
LEFT JOIN agg a USING (record_id, version);

CREATE OR REPLACE VIEW evidence.record_status AS
SELECT v.record_id, v.version,
  (CASE
    WHEN v.deprecated THEN 'deprecated'
    WHEN v.disputed THEN 'disputed'
    WHEN v.verifiers >= v.verifiers_needed THEN 'verified'
    ELSE 'unverified'
  END)::evidence.verification_status AS status
FROM evidence.record_verification v;

GRANT SELECT ON evidence.record_verification TO vp_app;
"""

DOWNGRADE = f"""CREATE OR REPLACE VIEW evidence.record_status AS
{_AGG}
SELECT r.record_id, r.version,
  (CASE
    WHEN coalesce(a.deprecated, false) THEN 'deprecated'
    WHEN a.last_dispute IS NOT NULL
         AND (a.last_resolve IS NULL OR a.last_dispute > a.last_resolve) THEN 'disputed'
    WHEN EXISTS (
      SELECT 1 FROM evidence.verification_event e
      WHERE e.record_id = r.record_id AND e.version = r.version AND e.action = 'verify'
        AND e.event_id > coalesce(a.last_reset, 0)
        AND (NOT r.dosing_critical OR e.actor <> r.extracted_by)
    ) THEN 'verified'
    ELSE 'unverified'
  END)::evidence.verification_status AS status
FROM evidence.parameter_record r
LEFT JOIN agg a USING (record_id, version);

DROP VIEW evidence.record_verification;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
