"""Saved patients and saved simulation runs (SPEC §3 reproducibility, §11.3 Home and Reports).

* ``patient.patient``: a local reference label only (no name, no NHS number; data
  minimisation, W-57). The label is checked for length here; the API also refuses labels that
  look like an NHS number or an e-mail address.
* ``patient.version``: the clinical inputs, one immutable row per version (1, 2, 3...). A change
  makes a new version, so every saved run points at exactly the inputs it used.
* ``sim.run``: the request, the full result, its reproducibility snapshot id and grade.
  Immutable; a replay re-runs the stored request and compares (REQ-014).
* UPDATE, DELETE and TRUNCATE are rejected by triggers on all three tables, even for the
  owner. Retention and erasure need an owner-level purge that writes to the audit log (REQ-092,
  planned); the app role cannot delete.
* The application role gets SELECT and INSERT only.

Revision ID: 0006_patient_sim
Revises: 0005_assisted_two_person
Create Date: 2026-12-13
"""

from alembic import op

revision = "0006_patient_sim"
down_revision = "0005_assisted_two_person"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE SCHEMA patient;
CREATE SCHEMA sim;

CREATE TABLE patient.patient (
  patient_id  uuid PRIMARY KEY,
  label       text NOT NULL CHECK (length(trim(label)) BETWEEN 1 AND 40),
  created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  created_by  text NOT NULL CHECK (length(trim(created_by)) > 0)
);

CREATE TABLE patient.version (
  patient_id  uuid NOT NULL REFERENCES patient.patient (patient_id),
  version     integer NOT NULL CHECK (version >= 1),
  inputs      jsonb NOT NULL CHECK (jsonb_typeof(inputs) = 'object'),
  inputs_hash text NOT NULL CHECK (inputs_hash ~ '^[0-9a-f]{64}$'),
  change_note text CHECK (change_note IS NULL OR length(trim(change_note)) > 0),
  created_at  timestamptz NOT NULL DEFAULT clock_timestamp(),
  created_by  text NOT NULL CHECK (length(trim(created_by)) > 0),
  PRIMARY KEY (patient_id, version)
);

CREATE FUNCTION patient.version_follows() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE last integer;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('patient.version:' || NEW.patient_id::text));
  SELECT max(version) INTO last FROM patient.version WHERE patient_id = NEW.patient_id;
  IF NEW.version <> coalesce(last, 0) + 1 THEN
    RAISE EXCEPTION 'patient version % must follow %', NEW.version, coalesce(last, 0)
      USING ERRCODE = 'check_violation';
  END IF;
  IF NEW.version > 1 AND NEW.change_note IS NULL THEN
    RAISE EXCEPTION 'a new patient version needs a change note' USING ERRCODE = 'check_violation';
  END IF;
  RETURN NEW;
END $$;

CREATE TRIGGER version_follows BEFORE INSERT ON patient.version
  FOR EACH ROW EXECUTE FUNCTION patient.version_follows();

CREATE TABLE sim.run (
  run_id          uuid PRIMARY KEY,
  patient_id      uuid NOT NULL,
  patient_version integer NOT NULL,
  kind            text NOT NULL CHECK (kind IN ('clinician')),
  request         jsonb NOT NULL CHECK (jsonb_typeof(request) = 'object'),
  request_hash    text NOT NULL CHECK (request_hash ~ '^[0-9a-f]{64}$'),
  snapshot_id     text NOT NULL CHECK (snapshot_id ~ '^[0-9a-f]{64}$'),
  grade           text NOT NULL CHECK (grade IN ('A', 'B', 'C', 'D')),
  result          jsonb NOT NULL CHECK (jsonb_typeof(result) = 'object'),
  created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
  created_by      text NOT NULL CHECK (length(trim(created_by)) > 0),
  FOREIGN KEY (patient_id, patient_version) REFERENCES patient.version (patient_id, version)
);
CREATE INDEX run_by_patient ON sim.run (patient_id, created_at DESC);

CREATE FUNCTION patient.reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% on %.% is not allowed: saved patients and runs are immutable',
    TG_OP, TG_TABLE_SCHEMA, TG_TABLE_NAME USING ERRCODE = 'integrity_constraint_violation';
END $$;

CREATE TRIGGER patient_immutable BEFORE UPDATE OR DELETE ON patient.patient
  FOR EACH ROW EXECUTE FUNCTION patient.reject_change();
CREATE TRIGGER version_immutable BEFORE UPDATE OR DELETE ON patient.version
  FOR EACH ROW EXECUTE FUNCTION patient.reject_change();
CREATE TRIGGER run_immutable BEFORE UPDATE OR DELETE ON sim.run
  FOR EACH ROW EXECUTE FUNCTION patient.reject_change();
CREATE TRIGGER patient_no_truncate BEFORE TRUNCATE ON patient.patient
  FOR EACH STATEMENT EXECUTE FUNCTION patient.reject_change();
CREATE TRIGGER version_no_truncate BEFORE TRUNCATE ON patient.version
  FOR EACH STATEMENT EXECUTE FUNCTION patient.reject_change();
CREATE TRIGGER run_no_truncate BEFORE TRUNCATE ON sim.run
  FOR EACH STATEMENT EXECUTE FUNCTION patient.reject_change();

GRANT USAGE ON SCHEMA patient, sim TO vp_app;
GRANT SELECT, INSERT ON patient.patient, patient.version, sim.run TO vp_app;
"""

DOWNGRADE = r"""
REVOKE ALL ON ALL TABLES IN SCHEMA patient FROM vp_app;
REVOKE ALL ON ALL TABLES IN SCHEMA sim FROM vp_app;
REVOKE ALL ON SCHEMA patient, sim FROM vp_app;
DROP SCHEMA sim CASCADE;
DROP SCHEMA patient CASCADE;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
