"""Append-only, hash-chained audit log (P0-12; ARCHITECTURE §6.1, DES-040).

* seq, prev_hash, hash and timestamp are set by the database, never trusted from the client.
* UPDATE, DELETE and TRUNCATE are rejected by triggers (even for the table owner).
* ``audit.verify_chain()`` recomputes every hash and returns the first broken seq, or NULL.
* The application role gets INSERT and SELECT only.

Hash input (UTF-8, fields joined by U+001F): prev_hash, seq, at (UTC, microseconds), actor,
actor_role, action, object_type, object_id, payload::text (jsonb text form is canonical:
keys sorted by jsonb's internal ordering, no insignificant whitespace variation).

Revision ID: 0002_audit
Revises: 0001_evidence
Create Date: 2026-12-09
"""

from alembic import op

revision = "0002_audit"
down_revision = "0001_evidence"
branch_labels = None
depends_on = None

UPGRADE = r"""
CREATE SCHEMA audit;

CREATE TABLE audit.log (
  seq         bigint PRIMARY KEY,
  at          timestamptz NOT NULL,
  actor       text NOT NULL CHECK (length(trim(actor)) > 0),
  actor_role  text NOT NULL CHECK (length(trim(actor_role)) > 0),
  action      text NOT NULL CHECK (action ~ '^[a-z][a-z0-9_.]*$'),
  object_type text NOT NULL CHECK (length(trim(object_type)) > 0),
  object_id   text NOT NULL,
  payload     jsonb NOT NULL DEFAULT '{}'::jsonb,
  prev_hash   text NOT NULL CHECK (prev_hash ~ '^[0-9a-f]{64}$'),
  hash        text NOT NULL UNIQUE CHECK (hash ~ '^[0-9a-f]{64}$')
);

CREATE FUNCTION audit.row_hash(
  p_prev text, p_seq bigint, p_at timestamptz, p_actor text, p_role text, p_action text,
  p_otype text, p_oid text, p_payload jsonb
) RETURNS text LANGUAGE sql IMMUTABLE STRICT AS $$
  SELECT encode(sha256(convert_to(concat_ws(chr(31),
    p_prev, p_seq::text,
    to_char(p_at AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.US"Z"'),
    p_actor, p_role, p_action, p_otype, p_oid, p_payload::text), 'UTF8')), 'hex')
$$;

CREATE FUNCTION audit.chain_insert() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE last_seq bigint; last_hash text;
BEGIN
  PERFORM pg_advisory_xact_lock(hashtext('audit.log'));
  SELECT seq, hash INTO last_seq, last_hash FROM audit.log ORDER BY seq DESC LIMIT 1;
  NEW.seq := coalesce(last_seq, 0) + 1;
  NEW.prev_hash := coalesce(last_hash, repeat('0', 64));
  NEW.at := date_trunc('microseconds', clock_timestamp());
  NEW.hash := audit.row_hash(NEW.prev_hash, NEW.seq, NEW.at, NEW.actor, NEW.actor_role,
                             NEW.action, NEW.object_type, NEW.object_id, NEW.payload);
  RETURN NEW;
END $$;

CREATE FUNCTION audit.reject_change() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  RAISE EXCEPTION '% on audit.log is not allowed: the audit log is append-only', TG_OP
    USING ERRCODE = 'insufficient_privilege';
END $$;

CREATE TRIGGER log_chain BEFORE INSERT ON audit.log
  FOR EACH ROW EXECUTE FUNCTION audit.chain_insert();
CREATE TRIGGER log_immutable BEFORE UPDATE OR DELETE ON audit.log
  FOR EACH ROW EXECUTE FUNCTION audit.reject_change();
CREATE TRIGGER log_no_truncate BEFORE TRUNCATE ON audit.log
  FOR EACH STATEMENT EXECUTE FUNCTION audit.reject_change();

CREATE FUNCTION audit.verify_chain() RETURNS bigint LANGUAGE plpgsql STABLE AS $$
DECLARE r audit.log%ROWTYPE; expected_prev text := repeat('0', 64); expected_seq bigint := 1;
BEGIN
  FOR r IN SELECT * FROM audit.log ORDER BY seq LOOP
    IF r.seq <> expected_seq OR r.prev_hash <> expected_prev OR r.hash <> audit.row_hash(
         r.prev_hash, r.seq, r.at, r.actor, r.actor_role, r.action, r.object_type,
         r.object_id, r.payload) THEN
      RETURN r.seq;
    END IF;
    expected_prev := r.hash;
    expected_seq := r.seq + 1;
  END LOOP;
  RETURN NULL;
END $$;

GRANT USAGE ON SCHEMA audit TO vp_app;
GRANT SELECT, INSERT ON audit.log TO vp_app;
GRANT EXECUTE ON FUNCTION audit.verify_chain() TO vp_app;
"""

DOWNGRADE = r"""
REVOKE ALL ON ALL TABLES IN SCHEMA audit FROM vp_app;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA audit FROM vp_app;
REVOKE ALL ON SCHEMA audit FROM vp_app;
DROP SCHEMA audit CASCADE;
"""


def upgrade() -> None:
    op.execute(UPGRADE)


def downgrade() -> None:
    op.execute(DOWNGRADE)
