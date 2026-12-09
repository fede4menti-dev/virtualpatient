"""Reproducibility snapshot of a simulation (P0-13, ARCHITECTURE §6.2, DES-041).

Everything needed to re-run a simulation and get identical output. The snapshot id is the
canonical hash of the content, so two runs with identical inputs share an id.
"""

from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from vp_audit.canonical import canonical_hash
from vp_core import ModelRef

HEX64 = r"^[0-9a-f]{64}$"


class SolverMethod(StrEnum):
    BDF = "BDF"
    LSODA = "LSODA"
    RADAU = "Radau"


class SolverSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    method: SolverMethod
    rtol: float = Field(gt=0)  # units-ok: relative tolerance, dimensionless by definition
    atol: float = Field(gt=0)  # units-ok: absolute tolerance in the engine's fixed solver units
    solver_units: str = Field(min_length=1, description="Name of the fixed internal unit system")


class SamplingDesign(StrEnum):
    MONTE_CARLO = "monte_carlo"
    LATIN_HYPERCUBE = "latin_hypercube"


class RngSettings(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    algorithm: Literal["PCG64"]
    seed: int = Field(ge=0)
    design: SamplingDesign
    n_samples: int = Field(ge=1)


class CodeIdentity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    git_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    dirty: Literal[False] = Field(
        description="Simulations from a modified working tree cannot be reproduced; refused."
    )
    lockfile_sha256: str = Field(pattern=HEX64)
    image_digest: str | None = Field(default=None, pattern=r"^sha256:[0-9a-f]{64}$")


class PlatformIdentity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    python: str
    numpy: str
    scipy: str
    blas: str
    cpu_arch: str


class SimSnapshotContent(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    patient_id: UUID
    patient_version: int = Field(ge=1)
    regimen: dict[str, Any]
    kb_snapshot_id: str = Field(pattern=HEX64)
    models: tuple[ModelRef, ...] = Field(min_length=1)
    units_registry_sha256: str = Field(pattern=HEX64)
    solver: SolverSettings
    rng: RngSettings
    code: CodeIdentity
    platform: PlatformIdentity

    @field_validator("models")
    @classmethod
    def _models_sorted_unique(cls, v: tuple[ModelRef, ...]) -> tuple[ModelRef, ...]:
        ids = [m.model_id for m in v]
        if len(set(ids)) != len(ids):
            raise ValueError("each model may appear once")
        return tuple(sorted(v, key=lambda m: m.model_id))

    def snapshot_id(self) -> str:
        return canonical_hash(self.model_dump(mode="json"))
