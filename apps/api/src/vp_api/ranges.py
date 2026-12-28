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
    low: float | None  # units-ok: display value, its unit is the ``unit`` field
    high: float | None  # units-ok: display value, its unit is the ``unit`` field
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

# What the app accepts in a box, so an obvious typing mistake is caught before a run.
#
# These are NOT clinical ranges and are not evidence: they are the limits of what a human
# measurement could be, set wide on purpose, so that 999999 is refused and a genuinely
# extreme patient is not. They are labelled as the app's own check wherever they are shown,
# never as a source. A field is listed here only when a mistyped value could change a result
# without being obvious on screen.
# The widest value each measurement could physically take. These are NOT clinical ranges and
# say nothing about health: they exist so that a slipped keystroke is caught in the form
# instead of after a twenty-second simulation, and so that the screen and the engine agree
# about what counts as a typing mistake (F-041, F-042). ``clinician._plausible`` reads the
# same table, so there is one definition and not two.
ACCEPTED: dict[str, tuple[float, float, str]] = {
    "serum_creatinine": (1.0, 5000.0, "umol/L"),
    "weight": (2.0, 400.0, "kg"),
    "height": (30.0, 280.0, "cm"),
    "albumin": (5.0, 90.0, "g/L"),
    "bilirubin": (1.0, 1000.0, "umol/L"),
    # A dose: 0.1 mcg is below anything that can be measured or given, and no single dose in
    # any licensed adult regimen approaches 50 g. ``clinician._plausible`` reads this row.
    "dose": (0.0001, 50000.0, "mg"),
}
_ACCEPTED_LABEL = "Accepted here"
_ACCEPTED_SOURCE = "VirtualPatient input check, not a clinical range"
_ACCEPTED_LOCATOR = (
    "the widest value this box will take, so a mistyped number is caught before a "
    "simulation runs; set by this app, not by a source"
)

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
    for field, (accepted_low, accepted_high, accepted_unit) in ACCEPTED.items():
        # A field with no sourced reference range still gets its accepted limits: the dose
        # has no "usual range" to publish, but the reader still needs to know what the box
        # will take before a twenty-second round trip tells them (F-042).
        by_field.setdefault(field, []).append(
            RangeOut(
                kind="plausible",
                label=_ACCEPTED_LABEL,
                low=accepted_low,
                high=accepted_high,
                unit=accepted_unit,
                qualifier=None,
                source=_ACCEPTED_SOURCE,
                source_locator=_ACCEPTED_LOCATOR,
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
                unit="years",
                qualifier=None,
                source=source,
                source_locator="the ages the reference physiology gives a body for",
            ),
        ),
    )


def build_response(  # units-ok: age_bins are years, named in the response's ``unit``
    reference_bundle: Path | None,
    age_bins: Iterable[float],
    physiology_source: str,
) -> RangesResponse:
    fields: list[FieldRanges] = []
    if reference_bundle is not None:
        fields.extend(_reference_ranges(load_bundle(reference_bundle)))
    ages = sorted(age_bins)
    if ages:
        fields.append(_age_validity(ages[0], ages[-1], physiology_source))
    return RangesResponse(fields=tuple(sorted(fields, key=lambda f: f.field)), note=NOTE)


def router(  # units-ok: age_bins are years, named in the response's ``unit``
    reference_bundle: Path | None,
    age_bins: Iterable[float],
    physiology_source: str,
) -> APIRouter:
    """Read-only ranges for the input screens. Nothing patient-specific passes through here."""
    response = build_response(reference_bundle, age_bins, physiology_source)
    r = APIRouter(prefix="/api/v1/demo", tags=["demo"])

    @r.get("/ranges")
    def ranges() -> RangesResponse:
        return response

    return r
