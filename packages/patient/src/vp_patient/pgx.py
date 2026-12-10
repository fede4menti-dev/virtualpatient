"""CYP2D6 genotype to metabolizer phenotype (SPEC §4.1 pharmacogenomics; Phase 2).

Citation: Caudle KE et al. Standardizing CYP2D6 Genotype to Phenotype Translation: Consensus
Recommendations from CPIC and DPWG. Clin Transl Sci 2020;13:116-124. doi:10.1111/cts.12692.

Method (paper, Figure 1 and Table 3):
    activity score  AS = Σ over the two alleles of (activity value · copy number)
    PM: AS = 0      IM: 0 < AS < 1.25      NM: 1.25 <= AS <= 2.25      UM: AS > 2.25
Allele activity values and the two thresholds are evidence records (draft bundle
``kb/drafts/pgx_cyp2d6.json``), never code. An allele with no record is refused, not guessed.

Unknown copy number ("xN", meaning two or more copies) is NOT defaulted to two copies, even
though some laboratories do (paper, Figure 1 text). The score is then a lower bound and the
result lists every phenotype the true copy number could give; it is "indeterminate" unless
all of them agree (SPEC §14: no silent defaults).

Validity: the consensus is drug-agnostic; individual CPIC guidelines can base advice on AS
rather than phenotype. Only core star alleles (``*10``) are accepted, not sub-alleles.
Sums use exact decimal arithmetic so a boundary value (1.25, 2.25) is never misclassified.
"""

import re
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from vp_core import DomainStatus, DomainVerdict, Grade, GradeCeiling, RecordRef, grade_ceiling
from vp_patient.coefficients import Coefficient, CoefficientSource, MissingCoefficientError
from vp_units import Dimension

CITATION = (
    "Caudle KE et al. Clin Transl Sci 2020;13:116-124 (CPIC/DPWG consensus), "
    "doi:10.1111/cts.12692, Table 3"
)
_ALLELE = re.compile(r"^\*(?P<star>[1-9][0-9]*)(?:x(?P<copies>[1-9][0-9]*|N))?$")
UNKNOWN_COPIES_MIN = 2  # literal-ok: "xN" means a duplication, so at least two copies
ENUMERATION_LIMIT = 10_000  # literal-ok: guard against an endless copy-number enumeration


class Phenotype(StrEnum):
    POOR = "poor metabolizer"
    INTERMEDIATE = "intermediate metabolizer"
    NORMAL = "normal metabolizer"
    ULTRARAPID = "ultrarapid metabolizer"


class UnknownAlleleError(LookupError):
    """No activity value on record for an allele: the phenotype is not assigned."""


class AlleleCall(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    star: str
    copies: int | None
    """Copy number; None means 'xN' (two or more, number unknown)."""

    @property
    def label(self) -> str:
        if self.copies is None:
            return f"*{self.star}xN"
        return f"*{self.star}" if self.copies == 1 else f"*{self.star}x{self.copies}"


class Cyp2d6Result(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    diplotype: str
    activity_score: str
    """Exact score ('1.25') or a lower bound ('>= 3') when a copy number is unknown."""
    score_is_exact: bool
    phenotype: Phenotype | None
    """None when the possible phenotypes disagree (see ``possible``)."""
    possible: tuple[Phenotype, ...]
    working: str
    records: tuple[RecordRef, ...]
    ceiling: GradeCeiling
    citation: str = CITATION


def parse_diplotype(text: str) -> tuple[AlleleCall, AlleleCall]:
    parts = text.strip().split("/")
    alleles_per_diplotype = 2  # literal-ok: a diplotype is two alleles by definition
    if len(parts) != alleles_per_diplotype:
        raise ValueError(f"expected two alleles separated by '/', got {text!r}")
    calls = []
    for p in parts:
        m = _ALLELE.match(p.strip())
        if m is None:
            raise ValueError(
                f"cannot read allele {p!r}: use core star alleles such as *1, *10, *1x2 or *2xN "
                "(sub-alleles are not supported)"
            )
        c = m.group("copies")
        calls.append(AlleleCall(star=m.group("star"), copies=None if c == "N" else int(c or 1)))
    return calls[0], calls[1]


def _get(src: CoefficientSource, key: str) -> Coefficient:
    return src.get(key, Dimension.DIMENSIONLESS)


def _dec(c: Coefficient) -> Decimal:
    return Decimal(str(float(c.value.to("dimensionless").magnitude)))


def _fmt(d: Decimal) -> str:
    return f"{d.normalize():f}"


def _classify(score: Decimal, nm_lower: Decimal, um_lower: Decimal) -> Phenotype:
    if score < 0:
        raise ValueError(f"activity score cannot be negative, got {score}")
    if score == 0:
        return Phenotype.POOR
    if score < nm_lower:
        return Phenotype.INTERMEDIATE
    if score <= um_lower:
        return Phenotype.NORMAL
    return Phenotype.ULTRARAPID


def _attainable(
    values: list[Decimal], calls: tuple[AlleleCall, AlleleCall], cap: Decimal
) -> set[Decimal]:
    """Every score the unknown copy numbers can give, up to the first one above ``cap``."""
    ranges: list[list[int]] = []
    for v, c in zip(values, calls, strict=True):
        if c.copies is not None:
            ranges.append([c.copies])
        elif v == 0:
            ranges.append([UNKNOWN_COPIES_MIN])
        else:
            n, out = UNKNOWN_COPIES_MIN, []
            while True:
                out.append(n)
                if v * n > cap or n > ENUMERATION_LIMIT:
                    break
                n += 1
            ranges.append(out)
    return {values[0] * a + values[1] * b for a in ranges[0] for b in ranges[1]}


def cyp2d6_phenotype(diplotype: str, src: CoefficientSource) -> Cyp2d6Result:
    """Translate a CYP2D6 diplotype to activity score and phenotype (CPIC/DPWG 2020)."""
    calls = parse_diplotype(diplotype)
    used: list[Coefficient] = []
    values: list[Decimal] = []
    for c in calls:
        try:
            coef = _get(src, f"cyp2d6_star{c.star}.activity_value")
        except MissingCoefficientError as e:
            raise UnknownAlleleError(
                f"no activity value on record for CYP2D6 *{c.star}: phenotype not assigned"
            ) from e
        used.append(coef)
        values.append(_dec(coef))
    nm, um = _get(src, "cyp2d6_phenotype.nm_lower"), _get(src, "cyp2d6_phenotype.um_lower")
    used += [nm, um]
    nm_lower, um_lower = _dec(nm), _dec(um)

    exact = all(c.copies is not None or v == 0 for c, v in zip(calls, values, strict=True))
    scores = _attainable(values, calls, um_lower)
    low = min(scores)
    possible = tuple(
        sorted({_classify(s, nm_lower, um_lower) for s in scores}, key=list(Phenotype).index)
    )
    if not exact:
        possible = tuple(dict.fromkeys([*possible, Phenotype.ULTRARAPID]))
    terms = []
    for c, v in zip(calls, values, strict=True):
        if c.copies is None:
            terms.append(f"*{c.star}xN ({_fmt(v)} · N, N >= {UNKNOWN_COPIES_MIN} unknown)")
        elif c.copies == 1:
            terms.append(f"*{c.star} ({_fmt(v)})")
        else:
            terms.append(f"*{c.star}x{c.copies} ({_fmt(v)} · {c.copies})")
    score_text = _fmt(low) if exact else f">= {_fmt(low)}"
    ceiling = grade_ceiling(
        model_validated=True,
        domain=(DomainVerdict(status=DomainStatus.IN), Grade.A),  # IN: grade unused
        parameters_verified=[c.verified for c in used],
    )
    return Cyp2d6Result(
        diplotype=f"{calls[0].label}/{calls[1].label}",
        activity_score=score_text,
        score_is_exact=exact,
        phenotype=possible[0] if len(possible) == 1 else None,
        possible=possible,
        working=f"AS = {' + '.join(terms)} {'=' if exact else '>='} {_fmt(low)}",
        records=tuple(dict.fromkeys(c.ref for c in used)),
        ceiling=ceiling,
    )
