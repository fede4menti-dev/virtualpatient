"""Build a published pharmacodynamic model from the evidence knowledge base.

Reads the records a :class:`vp_drug.pd_specs.PublishedPdSpec` names and hands back the
numbers with the table each came from. Nothing is defaulted: a record that is missing, in
the wrong dimension, or outside the range the structure allows stops the model being built,
because a pharmacodynamic model that quietly fell back to a plausible number would be
exactly the invented number this project refuses (SPEC rule 1).

Two numbers are worked out here rather than stored, each from an identity the source paper
itself uses, so the arithmetic stays visible instead of becoming a record no table contains:

    Q   = Kcp x Vc                 the intercompartmental clearance
    Kin = baseline x Kout          the production rate, from baseline = Kin / Kout
"""

from __future__ import annotations

from dataclasses import dataclass

import pint

from vp_drug.pd_specs import PublishedPdSpec
from vp_drug.population import COVARIATE_DIMENSION, Covariate
from vp_drug.small_molecule import DrugModelError, SourcedValue
from vp_evidence.drafts import DraftBundle, DraftRecord
from vp_units import Dimension, check_quantity


@dataclass(frozen=True)
class PublishedPdModel:
    """One published PK/PD model, with every number's source beside it."""

    spec: PublishedPdSpec
    clearance: SourcedValue
    central_volume: SourcedValue
    peripheral_volume: SourcedValue
    central_to_peripheral: SourcedValue
    peripheral_to_central: SourcedValue
    clearance_cv: SourcedValue | None
    central_volume_cv: SourcedValue | None
    baseline: SourcedValue
    loss_rate: SourcedValue
    half_effect: SourcedValue
    max_effect: SourcedValue
    hill: SourcedValue
    baseline_cv: SourcedValue | None
    validity: tuple[tuple[Covariate, SourcedValue, SourcedValue], ...]

    def intercompartmental_clearance(self) -> pint.Quantity:
        """Q = Kcp x Vc. The paper prints the rate constant and the volume, never Q itself."""
        return self.central_to_peripheral.value * self.central_volume.value

    def production_rate(self) -> pint.Quantity:
        """Kin = baseline x Kout, from the source's own 'baseline is equal to Kin/Kout'."""
        return self.baseline.value * self.loss_rate.value

    def range_for(self, covariate: Covariate) -> tuple[SourcedValue, SourcedValue]:
        for c, low, high in self.validity:
            if c is covariate:
                return low, high
        raise KeyError(f"{self.spec.model_id} states no range for {covariate.value}")

    def sourced(self) -> tuple[SourcedValue, ...]:
        """Every number in the model, for the 'how was this worked out' view."""
        maybe = (
            self.clearance_cv,
            self.central_volume_cv,
            self.baseline_cv,
        )
        ranges = tuple(v for _, low, high in self.validity for v in (low, high))
        return (
            self.clearance,
            self.central_volume,
            self.peripheral_volume,
            self.central_to_peripheral,
            self.peripheral_to_central,
            self.baseline,
            self.loss_rate,
            self.half_effect,
            self.max_effect,
            self.hill,
            *(v for v in maybe if v is not None),
            *ranges,
        )


@dataclass(frozen=True)
class _Reader:
    """One record at a time, refusing anything missing or in the wrong dimension."""

    model_id: str
    by_key: dict[str, DraftRecord]
    sources: dict[str, str]

    def _raw(self, key: str) -> DraftRecord:
        if key not in self.by_key:
            raise DrugModelError(f"{self.model_id}: record {key} is missing from the bundle")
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
            # Nothing here has been checked by a second person yet (SPEC §6, REQ-021).
            verified=False,
        )

    def dimensioned(self, key: str, dim: Dimension) -> SourcedValue:
        try:
            return self._wrap(key, check_quantity(self._raw(key).quantity(), dim))
        except (pint.DimensionalityError, ValueError) as e:
            raise DrugModelError(f"{key}: expected a value in {dim.value}, got {e}") from e

    def in_unit(self, key: str, unit: str) -> SourcedValue:
        q = self._raw(key).quantity()
        try:
            return self._wrap(key, q.to(unit))
        except pint.DimensionalityError as e:
            raise DrugModelError(f"{key}: expected a value in {unit}, got {q}") from e


def load_published_pd_model(bundle: DraftBundle, spec: PublishedPdSpec) -> PublishedPdModel:
    """Build ``spec``'s model from a draft bundle. Raises if any record is missing or unusable."""
    reader = _Reader(
        model_id=spec.model_id,
        by_key={r.key: r for r in bundle.records},
        sources={s.key: f"{s.title} ({s.year}), {s.kind}:{s.identifier}" for s in bundle.sources},
    )
    pk, pd = spec.pk, spec.pd

    clearance = reader.dimensioned(pk.clearance_key, Dimension.VOLUMETRIC_FLOW)
    central_volume = reader.dimensioned(pk.central_volume_key, Dimension.VOLUME)
    peripheral_volume = reader.dimensioned(pk.peripheral_volume_key, Dimension.VOLUME)
    kcp = reader.dimensioned(pk.central_to_peripheral_key, Dimension.RATE)
    kpc = reader.dimensioned(pk.peripheral_to_central_key, Dimension.RATE)
    for v in (clearance, central_volume, peripheral_volume, kcp, kpc):
        if v.value.magnitude <= 0:
            raise DrugModelError(f"{v.key}: a pharmacokinetic parameter must be > 0")

    baseline = reader.in_unit(pd.baseline_key, pd.response_unit)
    loss_rate = reader.dimensioned(pd.loss_rate_key, Dimension.RATE)
    half_effect = reader.dimensioned(pd.half_effect_key, Dimension.MASS_CONCENTRATION)
    max_effect = reader.dimensioned(pd.max_effect_key, Dimension.DIMENSIONLESS)
    hill = reader.dimensioned(pd.hill_key, Dimension.DIMENSIONLESS)
    for v in (baseline, loss_rate, half_effect, hill):
        if v.value.magnitude <= 0:
            raise DrugModelError(f"{v.key}: a pharmacodynamic parameter must be > 0")
    m = float(max_effect.value.to("dimensionless").magnitude)
    if m <= 0:
        raise DrugModelError(f"{max_effect.key}: a maximum effect must be > 0")
    if pd.kind in ("inhibit_production", "inhibit_loss") and m > 1:
        # An inhibition above 1 would turn production negative, which no cell count can do.
        raise DrugModelError(
            f"{max_effect.key}: an inhibitory maximum effect must be at most 1, got {m}"
        )

    def maybe(key: str | None, unit: str) -> SourcedValue | None:
        return None if key is None else reader.in_unit(key, unit)

    validity = tuple(
        (
            r.covariate,
            reader.dimensioned(r.minimum_key, COVARIATE_DIMENSION[r.covariate]),
            reader.dimensioned(r.maximum_key, COVARIATE_DIMENSION[r.covariate]),
        )
        for r in spec.validity
    )
    for covariate, low, high in validity:
        if low.value >= high.value:
            raise DrugModelError(
                f"{spec.model_id}: the {covariate.value} range runs from {low.value} to "
                f"{high.value}, which is not a range"
            )

    return PublishedPdModel(
        spec=spec,
        clearance=clearance,
        central_volume=central_volume,
        peripheral_volume=peripheral_volume,
        central_to_peripheral=kcp,
        peripheral_to_central=kpc,
        clearance_cv=maybe(pk.clearance_cv_key, "percent"),
        central_volume_cv=maybe(pk.central_volume_cv_key, "percent"),
        baseline=baseline,
        loss_rate=loss_rate,
        half_effect=half_effect,
        max_effect=max_effect,
        hill=hill,
        baseline_cv=maybe(pd.baseline_cv_key, "percent"),
        validity=validity,
    )
