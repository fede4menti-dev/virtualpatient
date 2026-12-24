"""Reference adult body for the whole-body PBPK model (SPEC §4.2, Phase 1: healthy adults).

Turns the physiology evidence records (kb/drafts/physiology_adult_reference.json) into organ
volumes and blood flows for a reference individual of a given sex and age:

    V_organ   = Σ mass_i / density_i              (organ masses include their blood content)
    V_blood   = mass_blood_pools / density_blood   (blood outside the organs)
    V_arterial = V_blood · p_art / (p_art + p_ven) (p = % of blood in large arteries / veins)
    V_venous   = V_blood - V_arterial

Tissues and how source rows map to them (MODEL_ASSUMPTIONS A-0020):
* gut = gastrointestinal organs + pancreas + spleen, lumped, with the splanchnic (portal) flow,
  draining to the liver. The source reports one splanchnic flow for the three.
* liver: hepatic ARTERIAL flow; total liver flow is derived downstream.
* lung: no flow of its own (it receives the whole cardiac output).
* kidney, brain, heart, muscle, adipose, skin, bone, gonads: own flow, drain to venous blood.

Age: the source gives 10-year bins (30 to 100 years) and states it interpolates linearly
between them; this module does the same for every mass and flow. Outside the bins the
reference body is not defined: BLOCKED (Q5, an unlisted gap is blocked), no number returned.

This is the REFERENCE individual for a sex and age. It is not yet scaled to a patient's own
weight, height or body composition (SPEC §4.2, later in Phase 1/3); the caller must label
results accordingly.
"""

import re
from collections.abc import Iterable
from typing import Literal

import pint
from pydantic import BaseModel, ConfigDict

from vp_core import DomainStatus, DomainVerdict, RecordRef
from vp_patient.coefficients import Coefficient, CoefficientSource
from vp_patient.equations import OutsideValidityError, Sex
from vp_units import Dimension, check_quantity, quantity

Drain = Literal["venous", "liver"]

_TISSUES: dict[str, tuple[tuple[tuple[str, str], ...], str | None, Drain]] = {
    # model tissue: ((mass record, density record), ...), flow record, drains to
    "lung": ((("lung", "lung_tissue"),), None, "venous"),
    "liver": ((("liver", "liver"),), "liver_arterial", "venous"),
    "gut": (
        (("gi", "gi_wall"), ("pancreas", "pancreas"), ("spleen", "spleen")),
        "splanchnic",
        "liver",
    ),
    "kidney": ((("kidney", "kidney"),), "kidney", "venous"),
    "brain": ((("brain", "brain"),), "brain", "venous"),
    "heart": ((("heart", "heart"),), "heart", "venous"),
    "muscle": ((("muscle", "muscle"),), "muscle", "venous"),
    "adipose": ((("adipose", "adipose"),), "adipose", "venous"),
    "skin": ((("skin", "skin"),), "skin", "venous"),
    "bone": ((("bone", "bone"),), "bone", "venous"),
    "gonads": ((("gonads", "gonads"),), "gonads", "venous"),
}
_AGE_KEY = re.compile(r"^ref_(?P<sex>female|male)_(?P<age>\d+)y\.body_weight$")


class ReferenceTissue(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    name: str
    volume: pint.Quantity
    blood_flow: pint.Quantity | None
    drains_to: Drain
    part_volumes: dict[str, pint.Quantity]
    """Volume of each source organ lumped into this tissue (e.g. gut: gi, pancreas, spleen)."""
    part_masses: dict[str, pint.Quantity]
    """Mass of each source organ (including its blood, as the source reports it)."""


class ReferenceBody(BaseModel):
    """Organ volumes and flows of the reference individual, with the records behind them."""

    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)

    sex: Sex
    age: pint.Quantity
    body_weight: pint.Quantity
    height: pint.Quantity
    arterial_volume: pint.Quantity
    venous_volume: pint.Quantity
    tissues: tuple[ReferenceTissue, ...]
    records: tuple[RecordRef, ...]
    all_verified: bool
    interpolated_between: tuple[int, int]
    """The two age bins (years) used; equal when the age falls exactly on a bin."""


class _Reader:
    def __init__(self, src: CoefficientSource) -> None:
        self.src = src
        self.used: list[Coefficient] = []

    def get(self, key: str, dim: Dimension) -> pint.Quantity:
        c = self.src.get(key, dim)
        self.used.append(c)
        return c.value


def _blocked(reason: str) -> OutsideValidityError:
    verdict = DomainVerdict(status=DomainStatus.BLOCKED, reasons=(reason,))
    return OutsideValidityError("reference_body", verdict)


def _bins(keys: Iterable[str], sex: Sex) -> list[int]:
    ages = sorted(int(m["age"]) for k in keys if (m := _AGE_KEY.match(k)) and m["sex"] == sex)
    if not ages:
        raise _blocked(f"no reference physiology records for sex {sex!r} (BLOCKED)")
    return ages


def age_bins_covered(keys: Iterable[str]) -> list[float]:  # units-ok: ages in years, for a screen
    """The ages, in years, the reference physiology gives a body for, lowest first.

    Both sexes are covered by the same bins in the bundle; a sex with no records contributes
    nothing rather than raising, because this is only used to tell a screen what to show.
    """
    ages = {float(m["age"]) for k in keys if (m := _AGE_KEY.match(k))}
    return sorted(ages)


def _interp(lo: pint.Quantity, hi: pint.Quantity, w: float) -> pint.Quantity:
    return lo + (hi - lo) * w


def reference_body(
    src: CoefficientSource, keys: Iterable[str], sex: Sex, age: pint.Quantity
) -> ReferenceBody:
    """Reference body for ``sex`` at ``age``; ``keys`` are the record keys ``src`` holds."""
    years = float(check_quantity(age, Dimension.TIME).to("year").magnitude)
    bins = _bins(keys, sex)
    if not bins[0] <= years <= bins[-1]:
        raise _blocked(
            f"reference physiology covers ages {bins[0]} to {bins[-1]} years; got {years:.1f} "
            "(BLOCKED: no validated physiology outside that range)"
        )
    lo = max(a for a in bins if a <= years)
    hi = min(a for a in bins if a >= years)
    w = 0.0 if hi == lo else (years - lo) / (hi - lo)
    r = _Reader(src)

    def at(name: str, dim: Dimension) -> pint.Quantity:
        a = r.get(f"ref_{sex}_{lo}y.{name}", dim)
        b = a if hi == lo else r.get(f"ref_{sex}_{hi}y.{name}", dim)
        return check_quantity(_interp(a, b, w), dim)

    def density(name: str) -> pint.Quantity:
        return r.get(f"density_{sex}.{name}", Dimension.MASS_CONCENTRATION)

    tissues = []
    for tissue, (parts, flow, drain) in _TISSUES.items():
        vol = quantity(0, "L", Dimension.VOLUME)
        part_volumes: dict[str, pint.Quantity] = {}
        part_masses: dict[str, pint.Quantity] = {}
        for mass_name, dens_name in parts:
            mass = at(f"mass_{mass_name}", Dimension.MASS).to("g")
            part = check_quantity((mass / density(dens_name)).to("L"), Dimension.VOLUME)
            part_masses[mass_name] = mass
            part_volumes[mass_name] = part
            vol = vol + part
        tissues.append(
            ReferenceTissue(
                name=tissue,
                volume=check_quantity(vol, Dimension.VOLUME),
                part_volumes=part_volumes,
                part_masses=part_masses,
                blood_flow=None
                if flow is None
                else at(f"flow_{flow}", Dimension.VOLUMETRIC_FLOW).to("L/h"),
                drains_to=drain,
            )
        )
    blood = (at("mass_blood_pools", Dimension.MASS) / density("blood")).to("L")
    p_art = r.get(f"blood_distribution_{sex}.large_arteries", Dimension.DIMENSIONLESS)
    p_ven = r.get(f"blood_distribution_{sex}.large_veins", Dimension.DIMENSIONLESS)
    arterial = check_quantity(blood * (p_art / (p_art + p_ven)), Dimension.VOLUME)
    return ReferenceBody(
        sex=sex,
        age=check_quantity(age, Dimension.TIME),
        body_weight=at("body_weight", Dimension.MASS),
        height=at("height", Dimension.LENGTH),
        arterial_volume=arterial,
        venous_volume=check_quantity(blood - arterial, Dimension.VOLUME),
        tissues=tuple(tissues),
        records=tuple(dict.fromkeys(c.ref for c in r.used)),
        all_verified=all(c.verified for c in r.used),
        interpolated_between=(lo, hi),
    )
