"""Provenance: which evidence records, equations and models produced a value.

Powers "Show evidence" and the "Why?" drawer (SPEC §11).
"""

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class RecordRef(BaseModel):
    """A specific version of an Evidence KB parameter record."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    record_id: UUID
    version: int = Field(ge=1)


class ModelRef(BaseModel):
    """A specific version of an equation or simulation model in the model registry."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    model_id: str = Field(min_length=1)
    version: str = Field(min_length=1)


class Provenance(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kb_snapshot_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    records: tuple[RecordRef, ...] = ()
    models: tuple[ModelRef, ...] = ()
