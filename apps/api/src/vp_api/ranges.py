"""The ranges a screen shows beside an input, so a typed number can be read in context.

Three different things are served here and never merged (SPEC rule 2: always show the
uncertainty, rule 3: state the applicability domain):

* **reference**: what a laboratory or a population survey calls usual in a healthy adult. A
  patient outside it is ordinary clinical reality; it orients the reader and blocks nothing.
* **validity**: the range of patients the model behind the screen was actually built from.
  Outside it the model extrapolates, and the engine refuses the run.
* **plausible**: what is physically possible. Outside it the entry is a typing mistake.

Every range is read from an evidence record and carries its source, so a screen can print
the number and where it came from in the same breath. Nothing here is hard-coded: a field
with no sourced range simply has none, and the screen then shows no range for it.
"""

from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict

from vp_evidence.drafts import DraftBundle, load_bundle

RangeKind = Literal["reference", "validity", "plausible", "licensed"]


class RangeOut(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: RangeKind
    label: str
    low: float | None
    high: float | None
    unit: str
    qualifier: str | None
    source: str
    source_locator: str


class FieldRanges(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    field: str
    """The input these ranges belong to, as the screens name it."""
    ranges: tuple[RangeOut, ...]


class RangesResponse(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    fields: tuple[FieldRanges, ...]
    note: str


NOTE = (
    "A usual range describes healthy adults, not this patient: a value outside it is common "
    "and does not stop a simulation. A validity range is the patients the model was built "
    "from, and the engine refuses to run outside it."
)

# field -> (label, qualifier, low record key, high record key)
_REFERENCE: dict[str, tuple[str, str | None, str, str]] = {
    "serum_creatinine": (
        "Usual adult range",
        "men",
        "creatinine_serum.reference_male_low",
        "creatinine_serum.reference_male_high",
    ),
    "serum_creatinine_female": (
        "Usual adult range",
        "women",
        "creatinine_serum.reference_female_low",
        "creatinine_serum.reference_female_high",
    ),
    "weight": (
        "Most adults (5th to 95th percentile)",
        "men",
        "body_weight_adult.percentile_05_male",
        "body_weight_adult.percentile_95_male",
    ),
    "weight_female": (
        "Most adults (5th to 95th percentile)",
        "women",
        "body_weight_adult.percentile_05_female",
        "body_weight_adult.percentile_95_female",
    ),
    "height": (
        "Most adults (5th to 95th percentile)",
        "men",
        "body_height_adult.percentile_05_male",
        "body_height_adult.percentile_95_male",
    ),
    "height_female": (
        "Most adults (5th to 95th percentile)",
        "women",
        "body_height_adult.percentile_05_female",
        "body_height_adult.percentile_95_female",
    ),
    "albumin": (
        "Usual adult range",
        "under 70 years",
        "albumin_serum.reference_adult_low",
        "albumin_serum.reference_adult_high",
    ),
    "bilirubin": (
        "Usual adult range",
        None,
        "bilirubin_total.reference_low",
        "bilirubin_total.reference_high",
    ),
}

_FIELD_ALIAS = {
    "serum_creatinine_female": "serum_creatinine",
    "weight_female": "weight",
    "height_female": "height",
}


def _citation(bundle: DraftBundle, source_key: str) -> str:
    for s in bundle.sources:
        if s.key == source_key:
            return f"{s.title} ({s.year})"
    return source_key


def _reference_ranges(bundle: DraftBundle) -> list[FieldRanges]:
    by_field: dict[str, list[RangeOut]] = {}
    keys = {r.key for r in bundle.records}
    for field, (label, qualifier, low_key, high_key) in _REFERENCE.items():
        if low_key not in keys or high_key not in keys:
            continue
        low, high = bundle.record(low_key), bundle.record(high_key)
        name = _FIELD_ALIAS.get(field, field)
        by_field.setdefault(name, []).append(
            RangeOut(
                kind="reference",
                label=label,
                low=float(low.value),
                high=float(high.value),
                unit=low.unit,
                qualifier=qualifier,
                source=_citation(bundle, low.source),
                source_locator=low.source_locator,
            )
        )
    return [FieldRanges(field=k, ranges=tuple(v)) for k, v in sorted(by_field.items())]


def _age_validity(low: float, high: float, source: str) -> FieldRanges:
    return FieldRanges(
        field="age",
        ranges=(
            RangeOut(
                kind="validity",
                label="This model covers",
                low=low,
                high=high,
                unit="year",
                qualifier=None,
                source=source,
                source_locator="the ages the reference physiology gives a body for",
            ),
        ),
    )


def build_response(
    reference_bundle: Path | None, age_bins: Iterable[float], physiology_source: str
) -> RangesResponse:
    fields: list[FieldRanges] = []
    if reference_bundle is not None:
        fields.extend(_reference_ranges(load_bundle(reference_bundle)))
    ages = sorted(age_bins)
    if ages:
        fields.append(_age_validity(ages[0], ages[-1], physiology_source))
    return RangesResponse(fields=tuple(sorted(fields, key=lambda f: f.field)), note=NOTE)


def router(
    reference_bundle: Path | None, age_bins: Iterable[float], physiology_source: str
) -> APIRouter:
    """Read-only ranges for the input screens. Nothing patient-specific passes through here."""
    response = build_response(reference_bundle, age_bins, physiology_source)
    r = APIRouter(prefix="/api/v1/demo", tags=["demo"])

    @r.get("/ranges")
    def ranges() -> RangesResponse:
        return response

    return r
