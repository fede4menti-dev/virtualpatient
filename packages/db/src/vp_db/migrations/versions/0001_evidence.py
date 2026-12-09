"""Evidence Knowledge Base schema (P0-08, P0-09; ARCHITECTURE §4.1, DES-010).

Integrity rules enforced in the database:
* parameter records are immutable; changes create a new version (version = previous + 1);
* verification events are append-only;
* two-person rule: a dosing-critical record cannot be verified by the person who extracted it;
* dispute/deprecate/resolve need a comment; resolve only applies to a disputed record;
* nothing can be recorded against a deprecated record;
* status is derived from events (view ``evidence.record_status``), never stored as a mutable flag.

Revision ID: 0001_evidence
Revises:
Create Date: 2026-12-09
"""

from alembic import op

revision = "0001_evidence"
down_revision = None
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE SCHEMA evidence;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'vp_app') THEN
    CREATE ROLE vp_app NOLOGIN;
  END IF;
END $$;

CREATE TYPE evidence.verification_status AS ENUM
  ('unverified', 'verified', 'disputed', 'deprecated');
CREATE TYPE evidence.verification_action AS ENUM
  ('verify', 'dispute', 'resolve', 'deprecate');

CREATE TABLE evidence.licence (
  licence_id            text PRIMARY KEY CHECK (licence_id ~ '^[a-z0-9][a-z0-9._-]*$'),
  name                  text NOT NULL CHECK (length(trim(name)) > 0),
  url                   text NOT NULL,
  terms_summary         text NOT NULL,
  allows_storage        boolean NOT NULL,
  allows_redistribution boolean NOT NULL,
  share_alike           boolean NOT NULL,
  reviewed_by           text,
  reviewed_at           timestamptz,
  CHECK ((reviewed_by IS NULL) = (reviewed_at IS NULL))
);

CREATE TABLE evidence.source (
  source_id    uuid PRIMARY KEY,
  kind         text NOT NULL CHECK (kind IN
                 ('doi', 'pmid', 'fda_label', 'ema_epar', 'uk_smpc', 'guideline', 'dataset',
                  'book', 'test_fixture')),
  identifier   text NOT NULL CHECK (length(trim(identifier)) > 0),
  title        text NOT NULL CHECK (length(trim(title)) > 0),
  year         integer CHECK (year BETWEEN 1800 AND 2200),
  url          text,
  licence_id   text NOT NULL REFERENCES evidence.licence(licence_id),
  retrieved_at timestamptz,
  file_sha256  text CHECK (file_sha256 ~ '^[0-9a-f]{64}$'),
  UNIQUE (kind, identifier)
);

CREATE TABLE evidence.parameter_record (
  record_id          uuid NOT NULL,
  version            integer NOT NULL CHECK (version >= 1),
  name               text NOT NULL CHECK (name ~ '^[a-z][a-z0-9_]*$'),
  entity_type        text NOT NULL CHECK (entity_type IN
                       ('drug', 'enzyme', 'transporter', 'tissue', 'organ', 'population',
                        'equation_coefficient', 'plausibility_range', 'threshold', 'other')),
  entity_ref         text NOT NULL CHECK (length(trim(entity_ref)) > 0),
  value_kind         text NOT NULL CHECK (value_kind IN ('point', 'distribution', 'table')),
  value              double precision CHECK (value IS NULL OR value <> 'NaN'::float8),
  unit               text NOT NULL,
  dimension          text NOT NULL,
  distribution       jsonb,
  value_table        jsonb,
  population         jsonb NOT NULL,
  source_id          uuid NOT NULL REFERENCES evidence.source(source_id),
  source_locator     text NOT NULL CHECK (length(trim(source_locator)) > 0),
  extraction_method  text NOT NULL CHECK (extraction_method IN ('manual', 'assisted')),
  extracted_by       text NOT NULL CHECK (length(trim(extracted_by)) > 0),
  dosing_critical    boolean NOT NULL,
  quality_grade      text,
  is_fixture         boolean NOT NULL DEFAULT false,
  change_note        text,
  created_at         timestamptz NOT NULL DEFAULT clock_timestamp(),
  content_hash       text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
  PRIMARY KEY (record_id, version),
  CHECK (value IS NULL OR value NOT IN ('Infinity'::float8, '-Infinity'::float8)),
  CHECK (value_kind <> 'point' OR (value IS NOT NULL AND distribution IS NULL)),
  CHECK (value_kind <> 'distribution' OR distribution IS NOT NULL),
  CHECK (value_kind <> 'table' OR value_table IS NOT NULL),
  CHECK (version = 1 OR change_note IS NOT NULL)
);

CREATE TABLE evidence.verification_event (
  event_id  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  record_id uuid NOT NULL,
  version   integer NOT NULL,
  actor     text NOT NULL CHECK (length(trim(actor)) > 0),
  action    evidence.verification_action NOT NULL,
  comment   text,
  at        timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY (record_id, version) REFERENCES evidence.parameter_record(record_id, version),
  CHECK (action = 'verify' OR length(trim(coalesce(comment, ''))) > 0)
);

CREATE TABLE evidence.conflict (
  conflict_id     bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  record_a_id     uuid NOT NULL,
  record_a_ver    integer NOT NULL,
  record_b_id     uuid NOT NULL,
  record_b_ver    integer NOT NULL,
  kind            text NOT NULL CHECK (kind IN
                    ('ci_non_overlap', 'fold_difference', 'population_overlap', 'unit')),
  detected_at     timestamptz NOT NULL DEFAULT clock_timestamp(),
  FOREIGN KEY (record_a_id, record_a_ver) REFERENCES evidence.parameter_record(record_id, version),
  FOREIGN KEY (record_b_id, record_b_ver) REFERENCES evidence.parameter_record(record_id, version),
  CHECK ((record_a_id, record_a_ver) <> (record_b_id, record_b_ver))
);

-- Resolution of a conflict (ARCHITECTURE §4.6): append-only, with written appraisal.
CREATE TABLE evidence.conflict_resolution (
  resolution_id   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  conflict_id     bigint NOT NULL REFERENCES evidence.conflict(conflict_id),
  outcome         text NOT NULL CHECK (outcome IN
                    ('not_a_conflict', 'prefer_a', 'prefer_b', 'pooled', 'widened_uncertainty')),
  appraisal       jsonb NOT NULL,
  rationale       text NOT NULL CHECK (length(trim(rationale)) > 0),
  decided_by      text NOT NULL CHECK (length(trim(decided_by)) > 0),
  decided_at      timestamptz NOT NULL DEFAULT clock_timestamp()
);

-- ---------- immutability ----------
CREATE FUNCTION evidence.reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% on %.% is not allowed: evidence history is immutable',
    TG_OP, TG_TABLE_SCHEMA, TG_TABLE_NAME USING ERRCODE = 'integrity_constraint_violation';
END $$;

CREATE TRIGGER parameter_record_immutable BEFORE UPDATE OR DELETE ON evidence.parameter_record
  FOR EACH ROW EXECUTE FUNCTION evidence.reject_change();
CREATE TRIGGER verification_event_immutable BEFORE UPDATE OR DELETE ON evidence.verification_event
  FOR EACH ROW EXECUTE FUNCTION evidence.reject_change();
CREATE TRIGGER conflict_immutable BEFORE UPDATE OR DELETE ON evidence.conflict
  FOR EACH ROW EXECUTE FUNCTION evidence.reject_change();
CREATE TRIGGER conflict_resolution_immutable BEFORE UPDATE OR DELETE
  ON evidence.conflict_resolution FOR EACH ROW EXECUTE FUNCTION evidence.reject_change();
CREATE TRIGGER no_truncate_records BEFORE TRUNCATE ON evidence.parameter_record
  FOR EACH STATEMENT EXECUTE FUNCTION evidence.reject_change();
CREATE TRIGGER no_truncate_events BEFORE TRUNCATE ON evidence.verification_event
  FOR EACH STATEMENT EXECUTE FUNCTION evidence.reject_change();

-- ---------- versioning: new version must be previous + 1 ----------
CREATE FUNCTION evidence.check_version() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE latest integer;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('evidence.record:' || NEW.record_id::text));
  SELECT max(version) INTO latest FROM evidence.parameter_record WHERE record_id = NEW.record_id;
  IF NEW.version <> coalesce(latest, 0) + 1 THEN
    RAISE EXCEPTION 'record % version must be %, got %',
      NEW.record_id, coalesce(latest, 0) + 1, NEW.version
      USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER parameter_record_version BEFORE INSERT ON evidence.parameter_record
  FOR EACH ROW EXECUTE FUNCTION evidence.check_version();

-- ---------- derived status ----------
CREATE VIEW evidence.record_status AS
WITH agg AS (
  SELECT record_id, version,
         bool_or(action = 'deprecate')                          AS deprecated,
         max(event_id) FILTER (WHERE action = 'dispute')        AS last_dispute,
         max(event_id) FILTER (WHERE action = 'resolve')        AS last_resolve,
         max(event_id) FILTER (WHERE action IN ('dispute', 'resolve')) AS last_reset
  FROM evidence.verification_event
  GROUP BY record_id, version
)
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

-- ---------- verification rules ----------
CREATE FUNCTION evidence.check_verification_event() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE rec evidence.parameter_record%ROWTYPE; current_status evidence.verification_status;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('evidence.record:' || NEW.record_id::text));
  SELECT * INTO rec FROM evidence.parameter_record
    WHERE record_id = NEW.record_id AND version = NEW.version;
  SELECT status INTO current_status FROM evidence.record_status
    WHERE record_id = NEW.record_id AND version = NEW.version;
  IF current_status = 'deprecated' THEN
    RAISE EXCEPTION 'record %/% is deprecated; no further verification actions',
      NEW.record_id, NEW.version USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF NEW.action = 'verify' AND rec.dosing_critical AND NEW.actor = rec.extracted_by THEN
    RAISE EXCEPTION
      'two-person rule: dosing-critical record %/% cannot be verified by its extractor %',
      NEW.record_id, NEW.version, NEW.actor USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF NEW.action = 'resolve' AND current_status <> 'disputed' THEN
    RAISE EXCEPTION 'record %/% is not disputed (status %)', NEW.record_id, NEW.version,
      current_status USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  IF NEW.action = 'verify' AND current_status = 'disputed' THEN
    RAISE EXCEPTION 'record %/% is disputed; resolve the dispute before verifying',
      NEW.record_id, NEW.version USING ERRCODE = 'integrity_constraint_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER verification_event_rules BEFORE INSERT ON evidence.verification_event
  FOR EACH ROW EXECUTE FUNCTION evidence.check_verification_event();

-- ---------- privileges for the application role ----------
GRANT USAGE ON SCHEMA evidence TO vp_app;
GRANT SELECT ON ALL TABLES IN SCHEMA evidence TO vp_app;
GRANT INSERT ON evidence.parameter_record, evidence.verification_event, evidence.source,
  evidence.conflict, evidence.conflict_resolution TO vp_app;
"""

DOWNGRADE = r"""
REVOKE ALL ON ALL TABLES IN SCHEMA evidence FROM vp_app;
REVOKE ALL ON SCHEMA evidence FROM vp_app;
DROP SCHEMA evidence CASCADE;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
