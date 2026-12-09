"""Database schema and migrations.

Architecture layer L1. Integrity rules that must never be bypassed (immutability of evidence
records, the two-person verification rule, the append-only hash-chained audit log) are
enforced inside PostgreSQL by constraints and triggers, not only in application code.
"""

from vp_db.migrate import database_url, downgrade_to_base, upgrade_to_head

__all__ = ["database_url", "downgrade_to_base", "upgrade_to_head"]
