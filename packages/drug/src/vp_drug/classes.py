"""Drug classes the schema must represent (SPEC §7.1), and what can be simulated for each.

A class is listed even when nothing can be simulated for it, so a request for it is refused
with a reason rather than run through a model built for something else (rule 3).
"""

from dataclasses import dataclass
from enum import StrEnum


class Support(StrEnum):
    MODELLED = "modelled"
    """An engine exists; each drug still needs its own sourced, validated model."""
    STRUCTURE_ONLY = "structure_only"
    """Model equations exist and are tested, but no drug of this class has sourced values."""
    NOT_MODELLED = "not_modelled"
    """Represented in the schema only; any simulation request is blocked."""


@dataclass(frozen=True)
class DrugClass:
    id: str
    name: str
    support: Support
    engine: str | None
    detail: str


_TMDD = (
    "Target-mediated drug disposition, one central compartment (vp_pk.tmdd, A-0039). "
    "No FcRn recycling or tissue distribution yet, and no drug of this class has sourced "
    "values, so nothing can be run for a patient."
)
_NONE = "Schema only: no model exists, so any simulation is blocked."

CLASSES: tuple[DrugClass, ...] = (
    DrugClass(
        "small_molecule",
        "Small molecule",
        Support.MODELLED,
        "vp_pk.pbpk",
        "Whole-body PBPK; one drug model so far (midazolam, IV, not validated).",
    ),
    DrugClass(
        "monoclonal_antibody", "Monoclonal antibody", Support.STRUCTURE_ONLY, "vp_pk.tmdd", _TMDD
    ),
    DrugClass(
        "therapeutic_protein",
        "Therapeutic protein or enzyme",
        Support.STRUCTURE_ONLY,
        "vp_pk.tmdd",
        _TMDD,
    ),
    DrugClass("peptide", "Peptide", Support.STRUCTURE_ONLY, "vp_pk.tmdd", _TMDD),
    DrugClass("oligonucleotide", "Oligonucleotide", Support.NOT_MODELLED, None, _NONE),
    DrugClass("mrna_lnp", "mRNA / lipid nanoparticle", Support.NOT_MODELLED, None, _NONE),
    DrugClass("cell_therapy", "Cell therapy", Support.NOT_MODELLED, None, _NONE),
    DrugClass("gene_therapy", "Gene therapy", Support.NOT_MODELLED, None, _NONE),
    DrugClass("vaccine", "Vaccine", Support.NOT_MODELLED, None, _NONE),
    DrugClass("inhaled_anaesthetic", "Inhaled anaesthetic", Support.NOT_MODELLED, None, _NONE),
    DrugClass("radiopharmaceutical", "Radiopharmaceutical", Support.NOT_MODELLED, None, _NONE),
)

_BY_ID = {c.id: c for c in CLASSES}


def drug_class(class_id: str) -> DrugClass:
    """Look a class up; an unknown class is an error, never a silent fallback."""
    try:
        return _BY_ID[class_id]
    except KeyError:
        raise KeyError(f"Unknown drug class {class_id!r}") from None


def can_simulate_for_patient(class_id: str) -> tuple[bool, str]:
    """Only a modelled class may run, and then only through a sourced drug model."""
    c = drug_class(class_id)
    return c.support is Support.MODELLED, c.detail
