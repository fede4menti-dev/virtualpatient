"""Where equation coefficients come from (DES-012: coefficients are evidence, not code).

Equation code asks a ``CoefficientSource`` for each coefficient by record key
('<equation>.<name>') and dimension. The answer carries the record reference and whether the
record is verified, so the grade ceiling can be applied and provenance recorded.

Phase 1 ships one source: ``DraftBundleSource``, reading a version-controlled draft bundle.
Everything from it is unverified (grade at best C) until the records are imported into the
Evidence KB and signed off by two people; a resolver-backed source then replaces it.
"""

from typing import Protocol

import pint
from pydantic import BaseModel, ConfigDict

from vp_core import RecordRef
from vp_evidence.drafts import DraftBundle
from vp_units import Dimension, check_quantity


class Coefficient(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    key: str
    value: pint.Quantity
    ref: RecordRef
    verified: bool
    source_locator: str


class MissingCoefficientError(LookupError):
    """No record for a coefficient: the equation cannot run (never a default)."""


class CoefficientSource(Protocol):
    def get(self, key: str, dimension: Dimension) -> Coefficient: ...


class DraftBundleSource:
    """Coefficients from a draft bundle. Always unverified, by definition of a draft."""

    def __init__(self, bundle: DraftBundle) -> None:
        self._bundle = bundle

    @property
    def bundle_hash(self) -> str:
        return self._bundle.hash

    def get(self, key: str, dimension: Dimension) -> Coefficient:
        try:
            r = self._bundle.record(key)
        except KeyError as e:
            raise MissingCoefficientError(str(e)) from e
        if r.dimension is not dimension:
            raise MissingCoefficientError(
                f"{key}: record has dimension {r.dimension.value!r}, equation needs "
                f"{dimension.value!r}"
            )
        value = check_quantity(r.quantity(), dimension)
        return Coefficient(
            key=key, value=value, ref=r.ref, verified=False, source_locator=r.source_locator
        )
