"""Population-PK drug models: published parameters, their covariates and their variability.

A population model is what the literature publishes for the drugs clinicians actually
monitor. It says: the typical value of each pharmacokinetic parameter, which patient
characteristics ("covariates") change it and by how much, and how much patients still differ
once those are accounted for ("between-subject variability").

This module holds the SHAPE of such a model in code (which parameters exist, which
covariates each depends on) and reads every NUMBER from the evidence knowledge base, exactly
as :mod:`vp_drug.small_molecule` does for whole-body models. Nothing here invents a value.

The only covariate form supported is the proportional power model that most published
analyses use:

    P = theta * prod_i ( covariate_i / reference_i ) ** exponent_i

so a linear covariate is the special case exponent = 1 and allometric weight scaling is
exponent 0.75 (clearance) or 1 (volume). A model that does not have this form (an additive
term, a maturation function, saturable elimination) is NOT approximated by squeezing it into
this shape: that drug is left out until the code can represent it honestly (SPEC rule 1).

What a model built here can say is the plasma concentration over time, and nothing about
tissues. It is also empirical: it describes the study population it was fitted to, so every
model carries the covariate ranges of that population and refuses to extrapolate past them.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

import pint

from vp_drug.small_molecule import DrugModelError, SourcedValue
from vp_evidence.drafts import DraftBundle, DraftRecord
from vp_units import Dimension
from vp_units.registry import check_quantity

ONE_COMPARTMENT = 1  # literal-ok: a count of compartments, not a measurement
TWO_COMPARTMENTS = 2  # literal-ok: a count of compartments, not a measurement


class Covariate(StrEnum):
    """A patient characteristic a published model scales a parameter by."""

    WEIGHT = "weight"
    CREATININE_CLEARANCE = "creatinine_clearance"
    AGE = "age"
    FAT_FREE_MASS = "fat_free_mass"
    ESTIMATED_GFR = "estimated_gfr"


COVARIATE_DIMENSION: Mapping[Covariate, Dimension] = {
    Covariate.WEIGHT: Dimension.MASS,
    Covariate.CREATININE_CLEARANCE: Dimension.VOLUMETRIC_FLOW,
    Covariate.AGE: Dimension.TIME,
    Covariate.FAT_FREE_MASS: Dimension.MASS,
    Covariate.ESTIMATED_GFR: Dimension.VOLUMETRIC_FLOW,
}

COVARIATE_LABEL: Mapping[Covariate, str] = {
    Covariate.WEIGHT: "body weight",
    Covariate.CREATININE_CLEARANCE: "creatinine clearance",
    Covariate.AGE: "age",
    Covariate.FAT_FREE_MASS: "fat-free mass",
    Covariate.ESTIMATED_GFR: "estimated glomerular filtration rate",
}


class PatientFact(StrEnum):
    """A yes-or-no fact about the patient that a published model multiplies a parameter by.

    Separate from :class:`Covariate` because it is not a measurement to be scaled by a ratio:
    the model gives one coefficient that applies when the fact is true and not otherwise.
    """

    MANNITOL_CO_ADMINISTERED = "mannitol_co_administered"


PATIENT_FACT_LABEL: Mapping[PatientFact, str] = {
    PatientFact.MANNITOL_CO_ADMINISTERED: "mannitol given with this drug",
}


@dataclass(frozen=True)
class PopulationParameters:
    """One patient's typical parameters, ready for ``vp_pk.compartmental``.

    This package sits below the PK engine in the architecture layers, so it hands the
    numbers over rather than building the engine model itself; the caller turns these into a
    :class:`~vp_pk.compartmental.CompartmentalParameters`, which is where they are checked.
    """

    clearance: pint.Quantity
    central_volume: pint.Quantity
    intercompartmental_clearance: pint.Quantity | None = None
    peripheral_volume: pint.Quantity | None = None


@dataclass(frozen=True)
class PatientCovariates:
    """The patient values a population model may scale by. Each is measured, never assumed."""

    weight: pint.Quantity
    creatinine_clearance: pint.Quantity
    age: pint.Quantity
    fat_free_mass: pint.Quantity | None = None
    estimated_gfr: pint.Quantity | None = None
    facts: Mapping[PatientFact, bool] = field(default_factory=dict)

    def fact(self, which: PatientFact) -> bool:
        """Whether ``which`` is true of this patient. Never assumed: an absent fact is refused."""
        if which not in self.facts:
            raise DrugModelError(
                f"this model needs to know whether {PATIENT_FACT_LABEL[which]}, "
                "which has not been said either way"
            )
        return self.facts[which]

    def value(self, covariate: Covariate) -> pint.Quantity:
        got = {
            Covariate.WEIGHT: self.weight,
            Covariate.CREATININE_CLEARANCE: self.creatinine_clearance,
            Covariate.AGE: self.age,
            Covariate.FAT_FREE_MASS: self.fat_free_mass,
            Covariate.ESTIMATED_GFR: self.estimated_gfr,
        }[covariate]
        if got is None:
            raise DrugModelError(
                f"this model needs the patient's {COVARIATE_LABEL[covariate]}, "
                "which has not been worked out"
            )
        return check_quantity(got, COVARIATE_DIMENSION[covariate])


@dataclass(frozen=True)
class CovariateTermSpec:
    """One factor of a power model: which covariate, and the records holding its numbers."""

    covariate: Covariate
    reference_key: str
    exponent_key: str


@dataclass(frozen=True)
class CategoricalTermSpec:
    """One exponential factor of a published model: e**coefficient when a fact is true.

    Several analyses write a categorical effect this way, e.g. Wei et al. (2022) multiply
    vancomycin clearance by ``exp(0.13)`` when mannitol is co-administered. It is not a power
    of a ratio, so it cannot be squeezed into :class:`CovariateTermSpec` (SPEC rule 1).
    """

    fact: PatientFact
    coefficient_key: str


@dataclass(frozen=True)
class ScaledParameterSpec:
    """A parameter: a base record, times zero or more covariate factors."""

    base_key: str
    terms: tuple[CovariateTermSpec, ...] = ()
    categorical: tuple[CategoricalTermSpec, ...] = ()


@dataclass(frozen=True)
class ValidityRange:
    """The covariate range the source's population covered; outside it the model refuses."""

    covariate: Covariate
    minimum_key: str
    maximum_key: str


@dataclass(frozen=True)
class TargetSpec:
    """A published exposure target for this drug, shown beside the result, never applied."""

    target_id: str
    label: str
    metric: str
    """Which computed exposure it is compared with: 'auc_24', 'peak', 'trough' or 'ft_above_mic'."""
    unit: str
    """The unit the target is published in; a record that cannot convert to it is refused."""
    low_key: str | None
    high_key: str | None
    population: str


@dataclass(frozen=True)
class PopulationPkSpec:
    """Which records build a population model, and what the model is allowed to be used for."""

    drug_id: str
    name: str
    routes: tuple[str, ...]
    blocked_routes: Mapping[str, str]
    clearance: ScaledParameterSpec
    central_volume: ScaledParameterSpec
    intercompartmental_clearance: ScaledParameterSpec | None = None
    peripheral_volume: ScaledParameterSpec | None = None
    iiv_keys: Mapping[str, str] = field(default_factory=dict)
    validity: tuple[ValidityRange, ...] = ()
    targets: tuple[TargetSpec, ...] = ()
    population_note: str = ""
    model_note: str = ""
    dose_unit: str = "mg"

    @property
    def compartments(self) -> int:
        return ONE_COMPARTMENT if self.peripheral_volume is None else TWO_COMPARTMENTS


@dataclass(frozen=True)
class ScaledParameter:
    """A loaded parameter: the sourced base value and the sourced numbers of each factor."""

    base: SourcedValue
    terms: tuple[tuple[Covariate, SourcedValue, SourcedValue], ...]
    categorical: tuple[tuple[PatientFact, SourcedValue], ...] = ()

    def value(self, covariates: PatientCovariates) -> pint.Quantity:
        out = self.base.value
        for fact, coefficient in self.categorical:
            if covariates.fact(fact):
                out = out * math.exp(float(coefficient.value.to("dimensionless").magnitude))
        for covariate, reference, exponent in self.terms:
            ref = reference.value
            got = covariates.value(covariate).to(ref.units)
            if ref.magnitude <= 0:
                raise DrugModelError(f"{reference.key}: a reference value must be > 0")
            if got.magnitude <= 0:
                raise DrugModelError(
                    f"{COVARIATE_LABEL[covariate]} must be > 0 to scale {self.base.key}, got {got}"
                )
            ratio = float((got / ref).to("dimensionless").magnitude)
            power = float(exponent.value.to("dimensionless").magnitude)
            out = out * ratio**power
        return out

    def explain(self, covariates: PatientCovariates) -> str:
        """The arithmetic in words, for the 'how was this worked out' view.

        Four significant figures: a covariate this app worked out itself arrives with every
        digit a float can hold, and "108.59293634436554 mL/min" in the middle of a sentence
        reads as precision nobody measured.
        """
        parts = [f"{self.base.value:.4g~P}"]
        for fact, coefficient in self.categorical:
            if covariates.fact(fact):
                parts.append(
                    f"e^{coefficient.value.to('dimensionless').magnitude:g} "
                    f"({PATIENT_FACT_LABEL[fact]})"
                )
        for covariate, reference, exponent in self.terms:
            got = covariates.value(covariate).to(reference.value.units)
            parts.append(
                f"({got:.4g~P} / {reference.value:.4g~P})^"
                f"{exponent.value.to('dimensionless').magnitude:g}"
            )
        return " x ".join(parts)

    @property
    def values(self) -> tuple[SourcedValue, ...]:
        out = [self.base]
        for _, reference, exponent in self.terms:
            out.extend((reference, exponent))
        out.extend(coefficient for _, coefficient in self.categorical)
        return tuple(out)


@dataclass(frozen=True)
class LoadedTarget:
    """A published target with its numbers, ready to show beside a result."""

    target_id: str
    label: str
    metric: str
    unit: str
    """The unit the source publishes the target in; both bounds are converted to it."""
    low: SourcedValue | None
    high: SourcedValue | None
    population: str


@dataclass(frozen=True)
class PopulationPkModel:
    """A population model with every number sourced, ready to make one patient's parameters."""

    spec: PopulationPkSpec
    clearance: ScaledParameter
    central_volume: ScaledParameter
    intercompartmental_clearance: ScaledParameter | None
    peripheral_volume: ScaledParameter | None
    iiv: Mapping[str, SourcedValue]
    validity: tuple[tuple[Covariate, SourcedValue, SourcedValue], ...]
    targets: tuple[LoadedTarget, ...]
    values: tuple[SourcedValue, ...]
    sources: tuple[str, ...]

    @property
    def name(self) -> str:
        return self.spec.name

    def check_covariates(self, covariates: PatientCovariates) -> None:
        """Raise if any covariate is outside the range the source's population covered."""
        for covariate, low, high in self.validity:
            got = covariates.value(covariate).to(low.value.units)
            if got < low.value or got > high.value:
                raise OutsidePopulationError(
                    f"{self.spec.name}: {COVARIATE_LABEL[covariate]} {got:~P} is outside the "
                    f"{low.value:~P} to {high.value:~P} covered by the study this model comes "
                    f"from ({low.source}), so the model would be extrapolating",
                    drug_name=self.spec.name,
                    covariate=covariate,
                    got=got,
                    low=low.value,
                    high=high.value,
                    source=low.source,
                )

    def parameters(self, covariates: PatientCovariates) -> PopulationParameters:
        """Typical parameters for this patient. Checks the covariate ranges first."""
        self.check_covariates(covariates)
        return PopulationParameters(
            clearance=self.clearance.value(covariates),
            central_volume=self.central_volume.value(covariates),
            intercompartmental_clearance=(
                None
                if self.intercompartmental_clearance is None
                else self.intercompartmental_clearance.value(covariates)
            ),
            peripheral_volume=(
                None if self.peripheral_volume is None else self.peripheral_volume.value(covariates)
            ),
        )

    def variability(self, parameter: str) -> pint.Quantity | None:
        """Between-subject CV of ``parameter`` as a fraction, or None when none is published."""
        v = self.iiv.get(parameter)
        return None if v is None else v.value


class OutsidePopulationError(ValueError):
    """The patient is outside the covariate ranges the published model covers.

    Carries the pieces as well as the sentence, so a screen can word it in its own units and
    labels rather than reprinting a library's formatting (REQ-105).
    """

    def __init__(  # noqa: PLR0913
        self,
        message: str,
        *,
        drug_name: str,
        covariate: Covariate,
        got: pint.Quantity,
        low: pint.Quantity,
        high: pint.Quantity,
        source: str,
    ) -> None:
        super().__init__(message)
        self.drug_name = drug_name
        self.covariate = covariate
        self.got = got
        self.low = low
        self.high = high
        self.source = source


@dataclass(frozen=True)
class _Reader:
    """Reads one record at a time out of a bundle, refusing anything missing or mis-dimensioned."""

    drug_id: str
    by_key: Mapping[str, DraftRecord]
    sources: Mapping[str, str]

    def _raw(self, key: str) -> DraftRecord:
        if key not in self.by_key:
            raise DrugModelError(f"{self.drug_id}: record {key} is missing from the bundle")
        return self.by_key[key]

    def _wrap(self, key: str, value: pint.Quantity) -> SourcedValue:
        r = self._raw(key)
        return SourcedValue(
            key=key,
            value=value,
            source=self.sources[r.source],
            source_locator=r.source_locator,
            population=dict(r.population),
            note=r.note,
            verified=False,
        )

    def dimensioned(self, key: str, dim: Dimension) -> SourcedValue:
        return self._wrap(key, check_quantity(self._raw(key).quantity(), dim))

    def in_unit(self, key: str, unit: str) -> SourcedValue:
        """A value the spec names a unit for, e.g. a target in mg*h/L or in percent."""
        q = self._raw(key).quantity()
        try:
            converted = q.to(unit)
        except pint.DimensionalityError as e:
            raise DrugModelError(f"{key}: expected a value in {unit}, got {q}") from e
        return self._wrap(key, converted)


def _reader(bundle: DraftBundle, drug_id: str) -> _Reader:
    return _Reader(
        drug_id=drug_id,
        by_key={r.key: r for r in bundle.records},
        sources={s.key: f"{s.title} ({s.year}), {s.kind}:{s.identifier}" for s in bundle.sources},
    )


def load_population_model(bundle: DraftBundle, spec: PopulationPkSpec) -> PopulationPkModel:
    """Build ``spec``'s model from a draft bundle. Raises if any record is missing or unusable."""
    reader = _reader(bundle, spec.drug_id)
    rec = reader.dimensioned
    by_key, sources = reader.by_key, reader.sources

    def scaled(s: ScaledParameterSpec, dim: Dimension) -> ScaledParameter:
        base = rec(s.base_key, dim)
        if base.value.magnitude <= 0:
            raise DrugModelError(f"{s.base_key}: a typical value must be > 0")
        terms = tuple(
            (
                t.covariate,
                rec(t.reference_key, COVARIATE_DIMENSION[t.covariate]),
                rec(t.exponent_key, Dimension.DIMENSIONLESS),
            )
            for t in s.terms
        )
        categorical = tuple(
            (c.fact, rec(c.coefficient_key, Dimension.DIMENSIONLESS)) for c in s.categorical
        )
        return ScaledParameter(base=base, terms=terms, categorical=categorical)

    cl = scaled(spec.clearance, Dimension.VOLUMETRIC_FLOW)
    v1 = scaled(spec.central_volume, Dimension.VOLUME)
    q = (
        None
        if spec.intercompartmental_clearance is None
        else scaled(spec.intercompartmental_clearance, Dimension.VOLUMETRIC_FLOW)
    )
    v2 = (
        None if spec.peripheral_volume is None else scaled(spec.peripheral_volume, Dimension.VOLUME)
    )
    if (q is None) != (v2 is None):
        raise DrugModelError(
            f"{spec.name}: a two-compartment spec needs both an intercompartmental clearance "
            "and a peripheral volume"
        )
    iiv = {name: rec(key, Dimension.DIMENSIONLESS) for name, key in spec.iiv_keys.items()}
    for name, v in iiv.items():
        if v.value.to("dimensionless").magnitude <= 0:
            raise DrugModelError(f"{v.key}: the variability of {name} must be > 0")
    validity = tuple(
        (
            r.covariate,
            rec(r.minimum_key, COVARIATE_DIMENSION[r.covariate]),
            rec(r.maximum_key, COVARIATE_DIMENSION[r.covariate]),
        )
        for r in spec.validity
    )
    for covariate, low, high in validity:
        if low.value >= high.value:
            raise DrugModelError(
                f"{spec.name}: the {COVARIATE_LABEL[covariate]} range is empty "
                f"({low.value:~P} to {high.value:~P})"
            )
    targets = tuple(
        LoadedTarget(
            target_id=t.target_id,
            label=t.label,
            metric=t.metric,
            unit=t.unit,
            low=None if t.low_key is None else reader.in_unit(t.low_key, t.unit),
            high=None if t.high_key is None else reader.in_unit(t.high_key, t.unit),
            population=t.population,
        )
        for t in spec.targets
    )
    values: list[SourcedValue] = [*cl.values, *v1.values]
    for p in (q, v2):
        if p is not None:
            values.extend(p.values)
    values.extend(iiv.values())
    for _, low, high in validity:
        values.extend((low, high))
    for t in targets:
        values.extend(v for v in (t.low, t.high) if v is not None)
    used = {v.key for v in values}
    return PopulationPkModel(
        spec=spec,
        clearance=cl,
        central_volume=v1,
        intercompartmental_clearance=q,
        peripheral_volume=v2,
        iiv=iiv,
        validity=validity,
        targets=targets,
        values=tuple(values),
        sources=tuple(sorted({sources[by_key[k].source] for k in used})),
    )
