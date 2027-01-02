"""Draft evidence bundles: curated records waiting for human verification (SPEC §6).

A bundle is a version-controlled JSON file holding sources and parameter records that a
curator (or Claude, as an assisted draft) has extracted. Every record is UNVERIFIED until two
people sign it off in the Evidence Library; until then any output that uses it is capped at
grade C (``vp_core.grade_ceiling``).

Each record states how its value was checked (``check``):

* ``primary_text``: read in the primary source itself, at ``source_locator``.
* ``secondary_sources``: the primary text could not be accessed; the value was confirmed in
  at least two independent secondary sources listed in ``secondary``. A verifier must still
  read the primary source.

Values are kept as decimal text so no float rounding happens before the database.
"""

import json
import re
import uuid
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from pathlib import Path
from typing import Literal, Self

import pint
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from vp_core import RecordRef, canonical_hash
from vp_units import Dimension, UnitsError, quantity

BUNDLE_NAMESPACE = uuid.UUID("6f1c3a52-7d0e-4b8e-9a51-2f0c9d4e8b17")
"""Namespace for deterministic record ids: uuid5(namespace, record key)."""


#: Unit names spelled out in full, which pint writes and no screen's formatter shortens.
#:
#: Only words that HAVE a shorter spelling in use here. "day", "week" and "year" are not on the
#: list and must not be: they are already the short form, so "L/day" and "1/day" are correct as
#: written, and a first version of this rule refused eight records that had nothing wrong with
#: them.
_LONG_UNIT_WORDS = (
    "gram",
    "hour",
    "kilogram",
    "liter",
    "litre",
    "meter",
    "metre",
    "microgram",
    "micromole",
    "milligram",
    "milliliter",
    "millilitre",
    "minute",
    "mole",
    "nanogram",
    "second",
)


class CheckBasis(StrEnum):
    PRIMARY_TEXT = "primary_text"
    SECONDARY_SOURCES = "secondary_sources"


class DraftSource(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    kind: Literal[
        "doi",
        "pmid",
        "fda_label",
        "ema_epar",
        "uk_smpc",
        "guideline",
        "dataset",
        "book",
        "test_fixture",
    ]
    """How the source is identified.

    These are the database's own kinds, word for word: the source table's check constraint
    in migration 0001 takes this list and nothing else, and the importer passes the kind
    through untouched. When the two lists differed, a draft could load, validate and pass
    every test that did not touch a database, then fail at import with a row dump instead
    of a filename (docs/FAULT_LIST.md F-200). packages/evidence/tests/test_draft_vocabularies.py
    fails if they drift apart again.

    A regulator's approved product information is `fda_label`, `ema_epar` or `uk_smpc` by
    the regulator that approved it, identified by its document id (for an FDA Structured
    Product Label, the set id), which is public-domain text a value can be quoted from.
    """
    identifier: str = Field(min_length=1)
    pmid: str | None = None
    title: str = Field(min_length=1)
    year: int = Field(ge=1800, le=2200)
    url: str | None = None
    full_text_access: str = Field(min_length=1)
    """Where the primary text was (or could not be) read, e.g. 'PMC8822996'."""


class DraftRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(pattern=r"^[a-z][a-z0-9_]*\.[a-z][a-z0-9_]*$")
    """'<entity_ref>.<name>', unique in the bundle; also seeds the record id."""
    entity_type: Literal[
        "drug",
        "enzyme",
        "transporter",
        "tissue",
        "organ",
        "population",
        "equation_coefficient",
        "plausibility_range",
        "reference_interval",
        "threshold",
        "other",
    ]
    """What the record is about.

    The parameter_record table's check constraint takes this list and nothing else, and
    the importer passes the value through untouched; migration 0007 brought the two into
    line after they disagreed in both directions (F-200).
    """
    value: str
    unit: str
    dimension: Dimension
    ci_low: str | None = None
    ci_high: str | None = None
    ci_level: str | None = None
    population: dict[str, str] = Field(min_length=1)
    source: str
    source_locator: str = Field(min_length=1)
    check: CheckBasis
    secondary: tuple[str, ...] = ()
    dosing_critical: bool
    note: str | None = None

    @field_validator("unit")
    @classmethod
    def _unit_is_written_the_way_the_app_writes_it(cls, v: str) -> str:
        """Refuse pint's long form, which no screen knows how to shorten.

        Two records carried "hour * microgram / liter" and "microgram / liter", which pint
        parses to exactly the same quantity as "ug*h/L" and "ug/L", so no value was wrong.
        What was wrong is what the Evidence screen then printed: every screen's unit
        formatter rewrites the short ASCII the rest of the knowledge base uses, and leaves a
        long name alone, so one column read "hour * microgram / liter" beside another reading
        "mcg·h/L" for the same thing (docs/FAULT_LIST.md F-232).

        The rule is the short ASCII spelling: no spaces, and no spelled-out unit name. It is
        enforced here rather than on the screen because there is one loader and many screens,
        and because a unit that cannot be displayed should not enter the knowledge base.
        """
        if v != v.strip() or re.search(r"\s", v):
            raise ValueError(
                f"unit {v!r} has whitespace in it. Write it the way the rest of the knowledge "
                "base does, in short ASCII with no spaces, e.g. 'ug*h/L' rather than "
                "'hour * microgram / liter'. The value is unchanged either way; the spelling "
                "is what the screens can read."
            )
        spelled = sorted(w for w in _LONG_UNIT_WORDS if re.search(rf"(?<![a-z]){w}(?![a-z])", v))
        if spelled:
            raise ValueError(
                f"unit {v!r} spells out {', '.join(spelled)}. Write it in short ASCII, the way "
                "the rest of the knowledge base does, e.g. 'ug/L' rather than "
                "'microgram / liter'."
            )
        return v

    @field_validator("value", "ci_low", "ci_high", "ci_level")
    @classmethod
    def _decimal_text(cls, v: str | None) -> str | None:
        if v is None:
            return v
        try:
            d = Decimal(v)
        except InvalidOperation as e:
            raise ValueError(f"{v!r} is not a decimal number") from e
        if not d.is_finite():
            raise ValueError("values must be finite")
        return v

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.ci_low is None) != (self.ci_high is None) or (
            (self.ci_low is None) != (self.ci_level is None)
        ):
            raise ValueError(f"{self.key}: ci_low, ci_high and ci_level go together")
        if self.ci_low is not None and self.ci_high is not None:
            lo, hi, v = Decimal(self.ci_low), Decimal(self.ci_high), Decimal(self.value)
            if not lo <= v <= hi:
                raise ValueError(f"{self.key}: value must lie inside its confidence interval")
        if self.check is CheckBasis.SECONDARY_SOURCES and len(self.secondary) < 2:  # noqa: PLR2004
            raise ValueError(
                f"{self.key}: a value not read in the primary text needs two secondary sources"
            )
        if self.check is CheckBasis.PRIMARY_TEXT and self.secondary:
            raise ValueError(f"{self.key}: secondary sources only apply to secondary checks")
        try:
            quantity(float(Decimal(self.value)), self.unit, self.dimension)
        except UnitsError as e:
            raise ValueError(f"{self.key}: {e}") from e
        return self

    @property
    def entity_ref(self) -> str:
        return self.key.split(".", 1)[0]

    @property
    def name(self) -> str:
        return self.key.split(".", 1)[1]

    @property
    def record_id(self) -> uuid.UUID:
        return uuid.uuid5(BUNDLE_NAMESPACE, self.key)

    @property
    def ref(self) -> RecordRef:
        return RecordRef(record_id=self.record_id, version=1)

    def quantity(self) -> pint.Quantity:
        return quantity(float(Decimal(self.value)), self.unit, self.dimension)


class DraftBundle(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    bundle_id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    extracted_by: str = Field(min_length=1)
    extraction_method: Literal["manual", "assisted"]
    sources: tuple[DraftSource, ...]
    records: tuple[DraftRecord, ...]

    @model_validator(mode="after")
    def _references(self) -> Self:
        keys = [s.key for s in self.sources]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate source key")
        rkeys = [r.key for r in self.records]
        if len(rkeys) != len(set(rkeys)):
            raise ValueError("duplicate record key")
        known = set(keys)
        for r in self.records:
            if r.source not in known:
                raise ValueError(f"{r.key}: unknown source {r.source!r}")
        return self

    @property
    def hash(self) -> str:
        return canonical_hash(self.model_dump(mode="json"))

    def record(self, key: str) -> DraftRecord:
        for r in self.records:
            if r.key == key:
                return r
        raise KeyError(f"no draft record {key!r} in bundle {self.bundle_id}")

    def source(self, key: str) -> DraftSource:
        for s in self.sources:
            if s.key == key:
                return s
        raise KeyError(f"no source {key!r} in bundle {self.bundle_id}")


def load_bundle(path: Path) -> DraftBundle:
    return DraftBundle.model_validate(json.loads(path.read_text(encoding="utf-8")))
