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
from vp_reporting import display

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


# The same four sentences the input boxes use, in ``apps/web/src/ui/Field.tsx``. They live
# twice because a box is drawn in the browser and the saved report is built here, and a test
# reads the screen's copy and compares, so the pair cannot drift (F-205).
WORDING: dict[RangeKind, str] = {
    "reference": (
        "outside the usual range for a healthy adult, which is common and does not stop a run"
    ),
    "validity": "outside the range of patients this model was built from",
    "plausible": "outside what is physically possible, so it looks like a typing mistake",
    "licensed": "outside the licensed dose in the product information",
}


NOTE = (
    "A usual range describes healthy adults, not this patient: a value outside it is common "
    "and does not stop a simulation. A validity range is the patients the model was built "
    "from, and the engine refuses to run outside it."
)

# field -> (label, qualifier, low record key, high record key)
_REFERENCE: dict[str, tuple[str, str | None, str, str | None]] = {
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
    # Bands for the numbers the app works out rather than takes in, so a derived readout says
    # whether it is ordinary (F-093). Both sources are all-rights-reserved or no-derivatives,
    # so only the numbers and the citation travel, never the guideline's own table text.
    "bmi": (
        "WHO normal range",
        None,
        "body_mass_index.normal_low",
        "body_mass_index.normal_high",
    ),
    "egfr": (
        "KDIGO G1, normal or high",
        "without kidney damage, G2 (60 and above) is not chronic kidney disease either",
        "glomerular_filtration_rate.normal_or_high_low",
        # One-sided: the guideline's first category has no upper bound.
        None,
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
    # An age in years: nobody has lived past 122, and a negative age is a typing mistake. The
    # model's own age range is narrower and is served separately as a validity range.
    "age": (0.0, 130.0, "years"),
    # An ECG interval in milliseconds. One cardiac cycle cannot be longer than a few seconds
    # (a 10-second pause is an arrest, not a measurement to enter here), and a QT shorter than
    # 100 ms is not a QT. Outside these the entry is a slipped keystroke (F-074).
    "qt_ms": (100.0, 1000.0, "ms"),
    "rr_ms": (200.0, 6000.0, "ms"),
    # The interaction screen's own model parameters. These are not clinical ranges and no
    # source states them: each is what arithmetic allows, so the expert screen says what its
    # box will take instead of refusing the value later (F-093).
    # A share of clearance is a share: 0 to 100 per cent, nothing outside.
    "fm_percent": (0.0, 100.0, "%"),
    # An unbound fraction is a share of the drug in plasma, so the same arithmetic.
    "fu_percent": (0.0, 100.0, "%"),
    # A fraction escaping gut-wall metabolism is a fraction of one.
    "fg_fraction": (0.0, 1.0, ""),
    # An enzyme's turnover must be positive for the pool to turn over at all. The upper end is
    # a complete turnover every minute, far faster than any enzyme measured in man.
    "kdeg_per_h": (0.0, 60.0, "1/h"),
    # A concentration in the body cannot be negative, and a molar concentration of a drug
    # cannot approach that of water (about 55 mol/L).
    "concentration_umol_l": (0.0, 1000000.0, "umol/L"),
    # The simple model's own parameters, typed in by the reader. No source states these:
    # each is what the body or the arithmetic allows, so the box says what it will take
    # instead of refusing the value after a run (F-192).
    # Plasma clearance cannot exceed the blood the heart moves past the clearing organs.
    # Cardiac output at rest is about 5 L/min, so 300 L/h is the ceiling a measurement
    # could reach, and a clearance of zero is a drug that is never cleared.
    "clearance_l_h": (0.0, 300.0, "L/h"),
    # An apparent volume of distribution is not a real volume and can be very large for a
    # drug that leaves the plasma almost entirely: amiodarone's is in the thousands of
    # litres. A hundred thousand litres is past anything reported in man.
    "volume_l": (0.0, 100000.0, "L"),
    # A first-order absorption rate. Zero is a drug that never leaves the gut; 60 per hour
    # is absorption complete in about a minute, faster than any oral drug measured.
    "ka_per_h": (0.0, 60.0, "1/h"),
    # A coefficient of variation is a positive share of the median and has no arithmetic
    # ceiling, but above 500 per cent a lognormal spread covers four orders of magnitude
    # and the median has stopped describing anything.
    #
    # The lower bound is not 0. A CV of zero is not a narrow distribution, it is no
    # distribution: the engine asks for a fixed value instead, and LogNormal refuses it in
    # those words. Advertising 0 here promised something the engine then rejected, and before
    # F-226 it rejected it as an HTTP 500 rather than in words. 0.1 per cent is a spread of one
    # part in a thousand, narrower than any measured between-patient variability.
    "cv_percent": (0.1, 500.0, "%"),
    # A fraction of the dose that reaches the blood is a fraction: nothing can arrive twice.
    "bioavailability_percent": (0.0, 100.0, "%"),
    # When a measured blood level was drawn, counted from the first dose. Zero is allowed and
    # is not a mistake: a pre-dose trough is conventionally recorded at the moment of the next
    # dose, and a level drawn minutes after an intravenous bolus is ordinary practice. This box
    # used to borrow the simulation-window band, whose lower bound is 1 hour, so a level drawn
    # half an hour after the dose was refused as "outside what is physically possible" although
    # the server accepts it and flags it as an early sample (F-228). The ceiling is a year, the
    # same as every other duration here.
    "level_time_h": (0.0, 8760.0, "h"),
    # A plasma concentration in mass units, for a target window the reader types in. Total
    # protein in plasma is about 70 g/L, so a drug at 100 g/L is not a concentration in
    # blood; a negative one is a typing mistake.
    "concentration_mg_l": (0.0, 100000.0, "mg/L"),
    # The same concentration where a screen asks for it in micrograms per litre, which is
    # how most laboratories report a drug level: the same ceiling, a thousand times over.
    "concentration_mcg_l": (0.0, 100000000.0, "mcg/L"),
    # A measured glomerular filtration rate, absolute and not normalised to 1.73 m2. The
    # kidneys cannot filter faster than the plasma reaching them: renal plasma flow is
    # about 600 mL/min and the filtration fraction cannot exceed one, so 300 mL/min is
    # already past hyperfiltration.
    "gfr_ml_min": (0.0, 300.0, "mL/min"),
    # Blood:plasma ratio. One means the drug sits in plasma and red cells alike; the
    # highest values reported in man are around ten, for drugs that concentrate in red
    # cells. A hundred is arithmetic, not measurement.
    "blood_plasma_ratio": (0.0, 100.0, ""),
    # A fraction of the dose or of the filtered load, typed as a percentage. Nothing can be
    # more than all of it, and nothing can be less than none of it.
    "fraction_percent": (0.0, 100.0, "%"),
    # A tissue:plasma partition coefficient. Zero is a drug the tissue excludes entirely;
    # the highest reported in man are in the hundreds, for drugs that load into fat.
    "kp_ratio": (0.0, 10000.0, ""),
    # The maximum inactivation rate of a mechanism-based inhibitor. Same arithmetic as an
    # enzyme's turnover: positive, and a complete inactivation every minute is already
    # faster than anything measured.
    "kinact_per_h": (0.0, 60.0, "1/h"),
    # Induction, as a fold above the uninduced baseline. One is no induction at all; the
    # strongest inducers reported in man are tens of fold, so a thousand is the arithmetic
    # edge and not a measurement.
    "emax_fold": (0.0, 1000.0, ""),
    # The empirical scaling factor in the net-effect induction model. One leaves the
    # in-vitro Emax as published; a factor of a hundred is no longer a scaling.
    "induction_scaling_d": (0.0, 100.0, ""),
    # The same two rates where a screen asks for them per minute instead of per hour: one
    # per minute is a complete turnover, or a complete inactivation, every minute.
    "kinact_per_min": (0.0, 1.0, "1/min"),
    "kdeg_per_min": (0.0, 1.0, "1/min"),
    # The steepness of a sigmoid Emax curve. One is the plain hyperbola; the steepest
    # reported for a drug are single figures, so fifty is the arithmetic edge, not a
    # measurement. Zero is refused by the library: a curve with no steepness is not a curve.
    "hill": (0.0, 50.0, ""),
    # A random seed, which is not a measurement at all: the generator takes a whole number
    # from zero to 2^32 - 1, and anything else is refused by the library, not by this app.
    "seed": (0.0, 4294967295.0, ""),
}


# The request-size limits the engine already enforces, so the expert screens can print them
# beside their boxes instead of letting the reader find them by being refused (F-063). Each
# number is imported from the module that enforces it: there is one definition, not two.
def _request_limits() -> dict[str, tuple[float, float, str]]:
    from vp_api.clinician import OBSERVATION_HOURS, SAMPLES  # noqa: PLC0415
    from vp_api.demo import MAX_DOSES, MAX_SAMPLES  # noqa: PLC0415  (avoids an import cycle)
    from vp_api.pbpk_demo import (  # noqa: PLC0415
        MAX_HORIZON_H,
        MIN_SAMPLES,
        max_simulated_hours,
    )
    from vp_api.tdm import MAX_LEVELS  # noqa: PLC0415  (avoids an import cycle)

    return {
        "number_of_doses": (1, float(MAX_DOSES), "doses"),
        # The window a whole course covers, first dose to the end of the observation tail.
        # Shorter than the one-year typo guard, because every hour is simulated a thousand
        # times over and a longer course would still be running when the server gives up:
        # served so a reader sees the limit before filling in 200 doses and being refused
        # (docs/FAULT_LIST.md F-222). It is the limit for the doctor screen's own patient
        # count: an expert screen that simulates fewer patients may cover a longer window,
        # and is refused by the same arithmetic rather than by this figure.
        "simulated_window": (1, float(max_simulated_hours(SAMPLES)), "h"),
        # How long the app watches after the last dose, which is part of the span a course
        # takes to simulate. Served, not written down on the screen a second time, so a form
        # can work out the span the server will refuse and say so before the click rather
        # than after it (docs/FAULT_LIST.md F-245).
        "observation_window": (
            float(OBSERVATION_HOURS),
            float(OBSERVATION_HOURS),
            "h",
        ),
        # The interval itself has no clinical limit here, only arithmetic: it must be
        # positive, and the whole course has to fit inside the longest window this app
        # simulates. Served so the box can say so (F-093).
        "dose_interval": (0, float(MAX_HORIZON_H), "h"),
        "samples": (float(MIN_SAMPLES), float(MAX_SAMPLES), "patients"),
        "horizon": (1, float(MAX_HORIZON_H), "h"),
        # When a medicine's first dose falls on the regimen clock. Hour 0 is the start of
        # that clock, so 0 is the commonest answer, not a mistake: both start boxes read the
        # horizon's range by mistake and called the app's own example "outside what is
        # physically possible" (docs/FAULT_LIST.md F-190).
        "start_h": (0, float(MAX_HORIZON_H), "h"),
        # How long one dose is infused for. Arithmetic again, not a clinical limit: it must
        # be positive, and a single dose cannot take longer than the longest window this app
        # simulates. An infusion of a thousand million minutes (about 1,900 years) used to
        # run to completion and be drawn as an ordinary result (docs/FAULT_LIST.md F-043).
        "infusion_minutes": (0, float(MAX_HORIZON_H) * 60, "minutes"),
        # The same limit for the box that asks in hours. Served separately rather than
        # converted on the screen, because a box must print its range in its own unit
        # (docs/FAULT_LIST.md F-228).
        "infusion_hours": (0, float(MAX_HORIZON_H), "h"),
        # How many measured levels one run may be updated with. Arithmetic again: each one is
        # another term in the fit. Served because the screen's "Add a measured level" button
        # had no cap at all, so the 21st was refused by Pydantic with a message naming an
        # internal model, after the reader had typed it (docs/FAULT_LIST.md F-239).
        "n_levels": (1, float(MAX_LEVELS), "levels"),
    }


_LIMIT_LOCATOR = (
    "the size of request this app will run, so a slipped keystroke is caught in the form "
    "instead of after a long simulation; set by this app, not by a source"
)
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
        if low_key not in keys or (high_key is not None and high_key not in keys):
            continue
        low = bundle.record(low_key)
        high = bundle.record(high_key) if high_key is not None else None
        name = _FIELD_ALIAS.get(field, field)
        by_field.setdefault(name, []).append(
            RangeOut(
                kind="reference",
                label=label,
                low=float(low.value),
                high=float(high.value) if high is not None else None,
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
    for field, (low_limit, high_limit, limit_unit) in _request_limits().items():
        by_field.setdefault(field, []).append(
            RangeOut(
                kind="plausible",
                label=_ACCEPTED_LABEL,
                low=low_limit,
                high=high_limit,
                unit=limit_unit,
                qualifier=None,
                source=_ACCEPTED_SOURCE,
                source_locator=_LIMIT_LOCATOR,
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
    # One entry per field, holding every range for it. Two entries named "age" meant a screen
    # showed whichever it read last and silently dropped the other (F-074).
    merged: dict[str, list[RangeOut]] = {}
    for f in fields:
        merged.setdefault(f.field, []).extend(f.ranges)
    return RangesResponse(
        fields=tuple(
            FieldRanges(field=name, ranges=tuple(rs)) for name, rs in sorted(merged.items())
        ),
        note=NOTE,
    )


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


def _span(r: RangeOut) -> str:
    """A range as the screen writes it: bounds exactly as stated, never rounded."""
    unit_text = display.unit(r.unit)
    tail = f" {unit_text}" if unit_text else ""
    low, high = r.low, r.high
    if low is not None and high is not None:
        span_text = f"{display.exact(low)} to {display.exact(high)}{tail}"
    elif low is not None:
        span_text = f"{display.exact(low)}{tail} or more"
    elif high is not None:
        span_text = f"up to {display.exact(high)}{tail}"
    else:
        span_text = "not stated"
    return f"{span_text} ({r.qualifier})" if r.qualifier else span_text


def outside_notes(  # units-ok: a display value, in the ``unit`` argument beside it
    ranges: Iterable[RangeOut],
    value: float,
    unit: str,
    *,
    qualifier: str | None = None,
) -> list[str]:
    """One sentence for each range ``value`` falls outside, worded as the screen words it.

    The screen says this beside the box; the saved report said nothing, so a creatinine no
    living person has was printed and filed with no sign that it was unusual (F-205). Only
    ranges in the given unit are judged: a bound in another unit is not silently converted,
    which SPEC §14 forbids. ``qualifier`` picks between ranges that carry one, such as the
    reference interval for women, and ranges with another qualifier are left alone.
    """
    out: list[str] = []
    for r in ranges:
        if r.unit != unit or (r.low is None and r.high is None):
            continue
        if r.qualifier is not None and qualifier is not None and r.qualifier != qualifier:
            continue
        below = r.low is not None and value < r.low
        above = r.high is not None and value > r.high
        if not below and not above:
            continue
        unit_text = display.unit(unit)
        said = f"{display.number(value)}{f' {unit_text}' if unit_text else ''}"
        out.append(f"{said} is {WORDING[r.kind]} ({_span(r)}).")
    return out
