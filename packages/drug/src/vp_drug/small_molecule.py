"""Small-molecule drug models built only from knowledge-base records (SPEC §6, §7.2).

A drug model is the drug's half of every PBPK equation: unbound fraction, blood:plasma ratio,
intrinsic clearance, tissue partition coefficients, and the observed between-person spread
used for the simulated population. Every number is read from a draft evidence bundle; this
module holds no clinical values, only which records to read and how source tissues map onto
the model's tissues (a modelling decision, logged in docs/MODEL_ASSUMPTIONS.md).

The model's tissue names and the body-part names in ``KpPart`` must match the reference body
(vp_patient.reference_body). vp_drug may not import vp_patient (same architecture layer), so
the caller passes body-part volumes in.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal

import pint
from pydantic import BaseModel, ConfigDict

from vp_core import RecordRef
from vp_evidence.drafts import DraftBundle
from vp_units import Dimension, UnitsError, check_quantity, quantity

PERCENT = Decimal(100)  # literal-ok: the definition of per cent, not a measured value
"""Divisor turning a population's CV in per cent into the fraction the engine samples with."""


class DrugModelError(ValueError):
    """The bundle cannot make this drug model (a record is missing or out of range)."""


@dataclass(frozen=True)
class KpPart:
    """One body part of a model tissue and the source tissue whose Kp it takes."""

    body_part: str
    source_tissue: str


@dataclass(frozen=True)
class OralSpec:
    """Which records carry a drug's oral absorption, and where its spread is written down.

    A drug with no oral record keeps ``oral=None`` on its spec and the route stays blocked:
    there is no default absorption, because a plausible-looking one is how an unvalidated
    route starts being trusted (SPEC rule 6).
    """

    fraction_absorbed: str
    gut_availability: str
    absorption_rate: str
    absorption_cv_key: str
    """Key in the absorption-rate record's ``population`` holding its between-person CV, %."""


@dataclass(frozen=True)
class OralValues:
    """A drug's sourced oral absorption, ready for the engine."""

    fraction_absorbed: pint.Quantity
    gut_availability: pint.Quantity
    absorption_rate: pint.Quantity
    absorption_cv: pint.Quantity

    def availability_before_the_liver(self) -> pint.Quantity:
        """f_abs . F_gut: the share of an oral dose reaching the portal vein.

        What happens after it is the liver's business, and the PBPK model already answers it:
        the gut depot drains into the liver, so hepatic first pass emerges from the structure
        rather than being multiplied in here (A-0050).
        """
        return check_quantity(
            self.fraction_absorbed * self.gut_availability, Dimension.DIMENSIONLESS
        )


@dataclass(frozen=True)
class DrugSpec:
    """Which records make the drug model, and how source tissues map to model tissues."""

    drug_id: str
    name: str
    routes: tuple[str, ...]
    blocked_routes: Mapping[str, str]
    kp_map: Mapping[str, tuple[KpPart, ...]]
    mapping_assumptions: tuple[str, ...]
    observed_clearance_mean: str
    observed_clearance_sd: str
    renal_note: str
    extra_records: tuple[str, ...] = field(default=())
    oral: OralSpec | None = field(default=None)


MIDAZOLAM = DrugSpec(
    drug_id="midazolam",
    name="Midazolam",
    routes=("iv_bolus", "iv_infusion", "oral"),
    blocked_routes={},
    oral=OralSpec(
        fraction_absorbed="oral_fraction_absorbed",
        gut_availability="oral_gut_availability",
        absorption_rate="oral_absorption_rate",
        absorption_cv_key="interindividual_cv_percent",
    ),
    kp_map={
        "lung": (KpPart("lung", "lungs"),),
        "liver": (KpPart("liver", "liver"),),
        # A-0025: Schlender 2016 has one GI mass (stomach not separate): intestine Kp for it.
        "gut": (
            KpPart("gi", "intestines"),
            KpPart("pancreas", "spleen_pancreas"),
            KpPart("spleen", "spleen_pancreas"),
        ),
        "kidney": (KpPart("kidney", "kidneys"),),
        "brain": (KpPart("brain", "brain"),),
        "heart": (KpPart("heart", "heart"),),
        "muscle": (KpPart("muscle", "muscle"),),
        "adipose": (KpPart("adipose", "adipose"),),
        "skin": (KpPart("skin", "skin"),),
        # A-0025: bone (includes marrow) and gonads have no row of their own: carcass Kp.
        "bone": (KpPart("bone", "carcass"),),
        "gonads": (KpPart("gonads", "carcass"),),
    },
    mapping_assumptions=("A-0025", "A-0026"),
    observed_clearance_mean="iv_clearance_mean_healthy",
    observed_clearance_sd="iv_clearance_sd_healthy",
    renal_note=(
        "Renal excretion of unchanged midazolam is below 0.1% of the dose. The model filters "
        "unbound drug at the glomerulus with no reabsorption, which slightly overstates it "
        "(A-0026)."
    ),
    extra_records=("fraction_excreted_unchanged_max", "kp_stomach", "kp_hard_bone"),
)

DRUG_SPECS: dict[str, DrugSpec] = {MIDAZOLAM.drug_id: MIDAZOLAM}


class SourcedValue(BaseModel):
    """One drug value with where it came from, for the 'how was this worked out' view."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    key: str
    value: pint.Quantity
    source: str
    source_locator: str
    population: dict[str, str]
    note: str | None
    verified: bool


class DrugModel(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    spec_id: str
    name: str
    routes: tuple[str, ...]
    blocked_routes: dict[str, str]
    fu: pint.Quantity
    blood_plasma_ratio: pint.Quantity
    unbound_cl_int_per_liver_mass: pint.Quantity
    kp_source: dict[str, pint.Quantity]
    observed_clearance_mean: pint.Quantity
    observed_clearance_sd: pint.Quantity
    observed_population: dict[str, str]
    renal_note: str
    mapping_assumptions: tuple[str, ...]
    oral: OralValues | None
    values: tuple[SourcedValue, ...]
    records: tuple[RecordRef, ...]
    all_verified: bool
    sources: tuple[str, ...]

    def tissue_kp(
        self, part_volumes: Mapping[str, Mapping[str, pint.Quantity]]
    ) -> dict[str, pint.Quantity]:
        """Kp of each model tissue, volume-weighted over its body parts.

        Equation: Kp_T = sum_p(V_p * Kp_p) / sum_p(V_p), p over the parts lumped into T.
        Exact for the amount held at equilibrium, when every part sees the same plasma
        concentration (MODEL_ASSUMPTIONS A-0024).
        Raises if the body's tissues or parts do not match the drug's map.
        """
        spec = DRUG_SPECS[self.spec_id]
        if set(part_volumes) != set(spec.kp_map):
            raise DrugModelError(
                f"{self.name}: body tissues {sorted(part_volumes)} do not match the drug's "
                f"tissue map {sorted(spec.kp_map)}"
            )
        out: dict[str, pint.Quantity] = {}
        for tissue, parts in spec.kp_map.items():
            vols = part_volumes[tissue]
            if set(vols) != {p.body_part for p in parts}:
                raise DrugModelError(
                    f"{self.name}: parts of {tissue} are {sorted(vols)}, the map expects "
                    f"{sorted(p.body_part for p in parts)}"
                )
            total = sum((vols[p.body_part].to("L").magnitude for p in parts), 0.0)
            weighted = sum(
                (
                    vols[p.body_part].to("L").magnitude
                    * self.kp_source[p.source_tissue].to("dimensionless").magnitude
                    for p in parts
                ),
                0.0,
            )
            out[tissue] = quantity(weighted / total, "dimensionless", Dimension.DIMENSIONLESS)
        return out

    def whole_liver_cl_int(self, liver_mass: pint.Quantity) -> pint.Quantity:
        """Unbound intrinsic clearance of the whole liver: CL_int,u = CL_u,i(per kg) * M_liver.

        M_liver is the reference body's liver mass, which includes the liver's blood
        (A-0020); the per-kg source value is per kg of liver (A-0025).
        """
        m = check_quantity(liver_mass, Dimension.MASS)
        return check_quantity(
            (self.unbound_cl_int_per_liver_mass * m).to("L/h"), Dimension.VOLUMETRIC_FLOW
        )

    def observed_clearance_cv(self) -> pint.Quantity:
        """Between-person CV of observed plasma clearance: CV = SD / mean."""
        return check_quantity(
            (self.observed_clearance_sd / self.observed_clearance_mean).to("dimensionless"),
            Dimension.DIMENSIONLESS,
        )


def _source_tissues(spec: DrugSpec) -> set[str]:
    return {p.source_tissue for parts in spec.kp_map.values() for p in parts}


def load_drug_model(bundle: DraftBundle, drug_id: str) -> DrugModel:
    """Build the drug model for ``drug_id`` from a draft bundle. Raises on anything missing."""
    if drug_id not in DRUG_SPECS:
        raise DrugModelError(f"no drug model for {drug_id!r}; known: {sorted(DRUG_SPECS)}")
    spec = DRUG_SPECS[drug_id]
    by_key = {r.key: r for r in bundle.records}
    sources = {s.key: f"{s.title} ({s.year}), {s.kind}:{s.identifier}" for s in bundle.sources}

    def rec(name: str, dim: Dimension) -> SourcedValue:
        key = f"{drug_id}.{name}"
        if key not in by_key:
            raise DrugModelError(f"{spec.name}: record {key} is missing from the bundle")
        r = by_key[key]
        try:
            q = check_quantity(r.quantity(), dim)
        except UnitsError as e:
            raise DrugModelError(f"{key}: {e}") from e
        return SourcedValue(
            key=key,
            value=q,
            source=sources[r.source],
            source_locator=r.source_locator,
            population=dict(r.population),
            note=r.note,
            verified=False,
        )

    fu = rec("fu", Dimension.DIMENSIONLESS)
    bp = rec("blood_plasma_ratio", Dimension.DIMENSIONLESS)
    cli = rec("unbound_intrinsic_clearance_per_liver_mass", Dimension.FLOW_PER_MASS)
    kp = {t: rec(f"kp_{t}", Dimension.DIMENSIONLESS) for t in sorted(_source_tissues(spec))}
    mean = rec(spec.observed_clearance_mean, Dimension.VOLUMETRIC_FLOW)
    sd = rec(spec.observed_clearance_sd, Dimension.VOLUMETRIC_FLOW)
    extra = [rec(n, Dimension.DIMENSIONLESS) for n in spec.extra_records]
    oral_values: OralValues | None = None
    oral_sourced: tuple[SourcedValue, ...] = ()
    if spec.oral is not None:
        fa = rec(spec.oral.fraction_absorbed, Dimension.DIMENSIONLESS)
        fg = rec(spec.oral.gut_availability, Dimension.DIMENSIONLESS)
        ka = rec(spec.oral.absorption_rate, Dimension.RATE)
        cv_text = ka.population.get(spec.oral.absorption_cv_key)
        if cv_text is None:
            raise DrugModelError(
                f"{spec.name}: {ka.key} has no {spec.oral.absorption_cv_key} in its population, "
                "so the absorption rate has no spread and would be presented as exact"
            )
        for name, frac in {"F_a": fa, "F_g": fg}.items():
            if not Decimal(0) < Decimal(str(frac.value.magnitude)) <= 1:
                raise DrugModelError(f"{spec.name}: {name} must be within (0, 1]")
        if ka.value.magnitude <= 0:
            raise DrugModelError(f"{spec.name}: the absorption rate must be positive")
        oral_values = OralValues(
            fraction_absorbed=fa.value,
            gut_availability=fg.value,
            absorption_rate=ka.value,
            absorption_cv=quantity(
                float(Decimal(cv_text) / PERCENT), "dimensionless", Dimension.DIMENSIONLESS
            ),
        )
        oral_sourced = (fa, fg, ka)
    if spec.oral is None and "oral" in spec.routes:
        raise DrugModelError(f"{spec.name}: the oral route is listed but no oral records are")
    for name, v in {"fu": fu, "blood_plasma_ratio": bp}.items():
        if not Decimal(0) < Decimal(str(v.value.magnitude)):
            raise DrugModelError(f"{spec.name}: {name} must be positive")
    if Decimal(str(fu.value.magnitude)) > 1:
        raise DrugModelError(f"{spec.name}: fu must be at most 1")
    for t, v in kp.items():
        if v.value.magnitude <= 0:
            raise DrugModelError(f"{spec.name}: Kp of {t} must be positive to be used")
    values = (fu, bp, cli, *kp.values(), mean, sd, *extra, *oral_sourced)
    return DrugModel(
        spec_id=spec.drug_id,
        name=spec.name,
        routes=spec.routes,
        blocked_routes=dict(spec.blocked_routes),
        fu=fu.value,
        blood_plasma_ratio=bp.value,
        unbound_cl_int_per_liver_mass=cli.value,
        kp_source={t: v.value for t, v in kp.items()},
        observed_clearance_mean=mean.value,
        observed_clearance_sd=sd.value,
        observed_population=dict(mean.population),
        renal_note=spec.renal_note,
        mapping_assumptions=spec.mapping_assumptions,
        oral=oral_values,
        values=values,
        records=tuple(by_key[v.key].ref for v in values),
        all_verified=False,
        sources=tuple(sorted(sources.values())),
    )
