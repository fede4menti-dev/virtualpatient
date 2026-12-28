"""HLA-associated drug hypersensitivity: CPIC recommendations, quoted word for word (SPEC §8.5).

Risk stratification, not mechanistic prediction. Every implication and recommendation below is
copied verbatim from the guideline's recommendation table, with its classification. The app
picks the table row from the genotype and shows every recommendation in it; it adds no advice
of its own.

Source (full text read via PubMed Central PMC5847474):
Phillips EJ et al. Clinical Pharmacogenetics Implementation Consortium Guideline for HLA
Genotype and Use of Carbamazepine and Oxcarbazepine: 2017 Update. Clin Pharmacol Ther
2018;103(4):574-581. doi:10.1002/cpt.1004. Table 2 (carbamazepine), Table 3 (oxcarbazepine).

Abacavir / HLA-B*57:01 (doi:10.1038/clpt.2011.355) and allopurinol / HLA-B*58:01
(doi:10.1038/clpt.2012.209) are listed as PENDING: their full text is not in PubMed Central,
so their tables have not been read and no rule is applied (rule 1: nothing from memory).
"""

from dataclasses import dataclass
from enum import StrEnum


class Hla(StrEnum):
    POSITIVE = "positive"
    NEGATIVE = "negative"
    NOT_TESTED = "not_tested"


@dataclass(frozen=True)
class Recommendation:
    text: str
    classification: str


@dataclass(frozen=True)
class HlaAssessment:
    drug: str
    status: str
    """'rule_applied', 'genotype_needed' or 'pending_source'."""
    genotype_row: str | None
    implication: str | None
    recommendations: tuple[Recommendation, ...]
    reactions: tuple[str, ...]
    hypersensitivity_type: str
    notes: tuple[str, ...]
    assumed_negative: tuple[str, ...]
    """Alleles this row treats as negative that the patient was not tested for.

    CPIC Table 2 footnote a allows one of the two to be assumed negative when the other was
    tested, and the guideline's own row text then reads "negative" for both. Printed on its
    own, that row asserts a result the patient does not have (docs/FAULT_LIST.md F-104), so
    the assumption travels with it and the screen states it beside the claim.
    """
    source: str
    source_locator: str


CBZ_SOURCE = (
    "Phillips EJ et al. CPIC Guideline for HLA Genotype and Use of Carbamazepine and "
    "Oxcarbazepine: 2017 Update. Clin Pharmacol Ther 2018;103:574-581. doi:10.1002/cpt.1004"
)
TYPE_IV = (
    "Delayed (Gell-Coombs type IV, T-cell mediated). This classification is the app's, from "
    "the reaction types named in the guideline, not the guideline's own wording: expert review "
    "pending (A-0041)."
)
FOOTNOTE_A = (
    "If only HLA-B*15:02 was tested, assume HLA-A*31:01 is negative and vice versa. "
    "(CPIC 2017, Table 2, footnote a)"
)

_LATENCY_CBZ_A3101 = (
    "The latency period for cutaneous adverse drug reactions is variable depending on "
    "phenotype; however, all usually occur within three months of regular dosing. Therefore, "
    "if the patient has previously used carbamazepine consistently for longer than three "
    "months without incidence of cutaneous adverse reactions, cautiously consider use of "
    "carbamazepine."
)


def _latency(drug: str) -> str:
    return (
        "The latency period for drug-induced SJS/TEN is short with continuous dosing and "
        "adherence to therapy (~4\u201328 days), and cases usually occur within three months of "
        f"dosing; therefore, if the patient has previously used {drug} consistently for longer "
        "than three months without incidence of cutaneous adverse reactions, cautiously "
        f"consider use of {drug} in the future."
    )


def _mk(  # noqa: PLR0913, PLR0917
    drug: str,
    locator: str,
    row: str | None,
    implication: str | None,
    recs: tuple[Recommendation, ...],
    reactions: tuple[str, ...],
    notes: tuple[str, ...],
    assumed: tuple[str, ...] = (),
) -> HlaAssessment:
    return HlaAssessment(
        drug=drug,
        status="rule_applied" if row else "genotype_needed",
        genotype_row=row,
        implication=implication,
        recommendations=recs,
        reactions=reactions,
        hypersensitivity_type=TYPE_IV,
        notes=notes,
        assumed_negative=assumed,
        source=CBZ_SOURCE,
        source_locator=locator,
    )


def _strong(text: str) -> Recommendation:
    return Recommendation(text, "Strong")


def _optional(text: str) -> Recommendation:
    return Recommendation(text, "Optional")


def _carbamazepine(b1502: Hla, a3101: Hla) -> HlaAssessment:
    notes: list[str] = []
    if Hla.NOT_TESTED in (b1502, a3101) and (b1502, a3101) != (Hla.NOT_TESTED, Hla.NOT_TESTED):
        notes.append(FOOTNOTE_A)
    b = Hla.NEGATIVE if b1502 is Hla.NOT_TESTED and a3101 is not Hla.NOT_TESTED else b1502
    a = Hla.NEGATIVE if a3101 is Hla.NOT_TESTED and b1502 is not Hla.NOT_TESTED else a3101
    assumed = tuple(
        name
        for name, entered, used in (
            ("HLA-B*15:02", b1502, b),
            ("HLA-A*31:01", a3101, a),
        )
        if entered is Hla.NOT_TESTED and used is Hla.NEGATIVE
    )
    cbz, t2 = "carbamazepine", "Table 2"
    every = ("SJS/TEN", "DRESS", "MPE")
    if b is Hla.NOT_TESTED:
        none = (
            "Neither HLA-B*15:02 nor HLA-A*31:01 was tested: the guideline's recommendations "
            "are by genotype, so none can be shown.",
        )
        return _mk(cbz, t2, None, None, (), every, none)
    if b is Hla.POSITIVE:
        return _mk(
            cbz,
            t2,
            "HLA-B*15:02 positive and any HLA-A*31:01 genotype (or HLA-A*31:01 genotype unknown)",
            "Greater risk of carbamazepine-induced SJS/TEN",
            (
                _strong("If patient is carbamazepine-naïve, do not use carbamazepine."),
                _optional(_latency(cbz)),
            ),
            ("SJS/TEN",),
            tuple(notes),
            assumed,
        )
    if a is Hla.POSITIVE:
        return _mk(
            cbz,
            t2,
            "HLA-B*15:02 negative and HLA-A*31:01 positive",
            "Greater risk of carbamazepine-induced SJS/TEN, DRESS, and MPE",
            (
                _strong(
                    "If patient is carbamazepine-naïve and alternative agents are available, "
                    "do not use carbamazepine."
                ),
                _optional(
                    "If patient is carbamazepine-naïve and alternative agents are not "
                    "available, consider the use of carbamazepine with increased frequency of "
                    "clinical monitoring. Discontinue therapy at first evidence of a cutaneous "
                    "adverse reaction."
                ),
                _optional(_LATENCY_CBZ_A3101),
            ),
            every,
            tuple(notes),
            assumed,
        )
    return _mk(
        cbz,
        t2,
        "HLA-B*15:02 negative and HLA-A*31:01 negative",
        "Normal risk of carbamazepine-induced SJS/TEN, DRESS, and MPE",
        (_strong("Use carbamazepine per standard dosing guidelines."),),
        every,
        tuple(notes),
        assumed,
    )


def _oxcarbazepine(b1502: Hla) -> HlaAssessment:
    oxc, t3, sjs = "oxcarbazepine", "Table 3", ("SJS/TEN",)
    hla_a = (
        "HLA-A*31:01 is not used for oxcarbazepine: the guideline's oxcarbazepine table is by "
        "HLA-B*15:02 only.",
    )
    if b1502 is Hla.NOT_TESTED:
        none = (
            "HLA-B*15:02 was not tested: the guideline's recommendations are by genotype, so "
            "none can be shown.",
        )
        return _mk(oxc, t3, None, None, (), sjs, none)
    if b1502 is Hla.POSITIVE:
        return _mk(
            oxc,
            t3,
            "HLA-B*15:02 positive",
            "Greater risk of oxcarbazepine-induced SJS/TEN",
            (
                _strong("If patient is oxcarbazepine-naïve, do not use oxcarbazepine."),
                _optional(_latency(oxc)),
            ),
            sjs,
            hla_a,
        )
    return _mk(
        oxc,
        t3,
        "HLA-B*15:02 negative",
        "Normal risk of oxcarbazepine-induced SJS/TEN",
        (_strong("Use oxcarbazepine per standard dosing guidelines."),),
        sjs,
        hla_a,
    )


PENDING = {
    "abacavir": ("HLA-B*57:01", "doi:10.1038/clpt.2011.355"),
    "allopurinol": ("HLA-B*58:01", "doi:10.1038/clpt.2012.209"),
}


def assess(drug: str, genotypes: dict[str, Hla]) -> HlaAssessment:
    """Apply the guideline table for ``drug`` to the patient's HLA results.

    ``genotypes`` maps allele names ('HLA-B*15:02', 'HLA-A*31:01') to results; an allele not
    given counts as not tested. Raises KeyError for a drug with no rule at all.
    """
    g = {k: genotypes.get(k, Hla.NOT_TESTED) for k in ("HLA-B*15:02", "HLA-A*31:01")}
    if drug == "carbamazepine":
        return _carbamazepine(g["HLA-B*15:02"], g["HLA-A*31:01"])
    if drug == "oxcarbazepine":
        return _oxcarbazepine(g["HLA-B*15:02"])
    if drug in PENDING:
        allele, doi = PENDING[drug]
        return HlaAssessment(
            drug=drug, status="pending_source", genotype_row=None, implication=None,
            recommendations=(), reactions=(), hypersensitivity_type="", assumed_negative=(),
            notes=(f"A CPIC guideline covers {allele} and {drug} ({doi}), but its "
                   "recommendation table has not been read yet (full text not in PubMed "
                   "Central), so no rule is applied. Check the guideline directly.",),
            source=doi, source_locator="not read",
        )  # fmt: skip
    raise KeyError(f"no HLA rule for {drug!r}")


DRUGS = ("carbamazepine", "oxcarbazepine", *PENDING)

ALLELES_USED: dict[str, tuple[str, ...]] = {
    "carbamazepine": ("HLA-B*15:02", "HLA-A*31:01"),
    "oxcarbazepine": ("HLA-B*15:02",),
    **{drug: (allele,) for drug, (allele, _doi) in PENDING.items()},
}
"""Which alleles each drug's own table reads.

The screen used to offer both of the carbamazepine alleles for every drug, so for abacavir
and allopurinol nine combinations of radios gave the same answer and the allele those drugs
actually need could not be entered at all (docs/FAULT_LIST.md F-103).
"""
