"""Evidence resolver (P0-11, DES-013): the only way engine code obtains a parameter value.

* Reads only from a pinned KB snapshot, never from "latest".
* Matches entity, name and dimension exactly; the record's population must be fully satisfied
  by the context (every key the record specifies must be present and equal). Records with an
  empty population are rejected: "applies to everyone" must never be assumed.
* Prefers verified records. An unverified record is returned flagged (grade capped at C
  downstream). More than one match at the best level raises: a conflict must be resolved
  (ARCHITECTURE §4.6), never picked arbitrarily.
* Records every record used, for provenance.

Phase 0 limitation: population matching is categorical equality only. Range matching (age,
weight, eGFR...) arrives with the patient model in Phase 1.
"""

from typing import Any

import pint
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Connection, text

from vp_core import RecordRef
from vp_evidence.errors import AmbiguousEvidenceError, MalformedRecordError, SnapshotNotFoundError
from vp_units import Dimension, UnitsError, quantity


class ParameterQuery(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    entity_type: str = Field(min_length=1)
    entity_ref: str = Field(min_length=1)
    name: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    dimension: Dimension


class ResolvedParameter(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    ref: RecordRef
    value: pint.Quantity
    verified: bool
    population: dict[str, str]
    source_locator: str


class MissingEvidence(BaseModel):
    """No usable record. The caller decides (by its model policy) to block or extrapolate."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    query: ParameterQuery
    context: dict[str, str]


_CANDIDATES_SQL = text(
    """
    SELECT r.record_id, r.version, r.value_kind, r.value, r.unit, r.dimension,
           r.population, r.source_locator, m.status::text AS status
    FROM evidence.kb_snapshot_member m
    JOIN evidence.parameter_record r USING (record_id, version)
    WHERE m.snapshot_id = :sid AND r.entity_type = :et AND r.entity_ref = :er AND r.name = :n
    ORDER BY r.record_id
    """
)


def _population_matches(population: dict[str, Any], context: dict[str, str]) -> bool:
    return all(k in context and context[k] == v for k, v in population.items())


class EvidenceResolver:
    """Resolves parameters against one pinned snapshot and remembers what it used."""

    def __init__(self, conn: Connection, snapshot_id: str) -> None:
        exists = conn.execute(
            text("SELECT 1 FROM evidence.kb_snapshot WHERE snapshot_id = :s"), {"s": snapshot_id}
        ).first()
        if exists is None:
            raise SnapshotNotFoundError(f"KB snapshot {snapshot_id!r} does not exist")
        self._conn = conn
        self.snapshot_id = snapshot_id
        self._used: dict[tuple[str, int], RecordRef] = {}

    @property
    def used(self) -> tuple[RecordRef, ...]:
        """Every record returned so far, in first-use order (for Provenance)."""
        return tuple(self._used.values())

    def resolve(
        self, query: ParameterQuery, context: dict[str, str]
    ) -> ResolvedParameter | MissingEvidence:
        rows = self._conn.execute(
            _CANDIDATES_SQL,
            {
                "sid": self.snapshot_id,
                "et": query.entity_type,
                "er": query.entity_ref,
                "n": query.name,
            },
        ).all()
        matches = []
        for r in rows:
            if not r.population:
                raise MalformedRecordError(
                    f"record {r.record_id}/{r.version} has an empty population; the population "
                    "a value applies to must always be stated"
                )
            if _population_matches(r.population, context):
                matches.append(r)
        if not matches:
            return MissingEvidence(query=query, context=context)

        verified = [r for r in matches if r.status == "verified"]
        best = verified or matches
        if len(best) > 1:
            ids = ", ".join(f"{r.record_id}/{r.version}" for r in best)
            raise AmbiguousEvidenceError(
                f"{len(best)} records match {query.entity_ref}.{query.name} for {context}: {ids}. "
                "Resolve the conflict in the Evidence Library (ARCHITECTURE §4.6)."
            )
        r = best[0]
        return self._to_resolved(r, query)

    def _to_resolved(self, r: Any, query: ParameterQuery) -> ResolvedParameter:  # noqa: ANN401
        if r.value_kind != "point":
            raise MalformedRecordError(
                f"record {r.record_id}/{r.version} is a {r.value_kind}; only point values are "
                "supported in Phase 0"
            )
        if r.dimension != query.dimension.value:
            raise MalformedRecordError(
                f"record {r.record_id}/{r.version} declares dimension {r.dimension!r}, query "
                f"needs {query.dimension.value!r}"
            )
        try:
            value = quantity(r.value, r.unit, query.dimension)
        except UnitsError as e:
            raise MalformedRecordError(f"record {r.record_id}/{r.version}: {e}") from e
        ref = RecordRef(record_id=r.record_id, version=r.version)
        self._used.setdefault((str(r.record_id), r.version), ref)
        return ResolvedParameter(
            ref=ref,
            value=value,
            verified=r.status == "verified",
            population={str(k): str(v) for k, v in r.population.items()},
            source_locator=r.source_locator,
        )
