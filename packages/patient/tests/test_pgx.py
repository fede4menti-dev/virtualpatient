"""CYP2D6 phenotype translation against every example in the source's Table 3.

Caudle et al. 2020, Clin Transl Sci 13:116, doi:10.1111/cts.12692, Table 3 (consensus).

Covers: REQ-034
"""

from pathlib import Path

import pytest

from vp_core import Grade
from vp_evidence.drafts import load_bundle
from vp_patient.coefficients import Coefficient, DraftBundleSource, MissingCoefficientError
from vp_patient.pgx import Phenotype, UnknownAlleleError, cyp2d6_phenotype, parse_diplotype
from vp_units import Dimension, quantity

ROOT = Path(__file__).resolve().parents[3]
SRC = DraftBundleSource(load_bundle(ROOT / "kb" / "drafts" / "pgx_cyp2d6.json"))
P = Phenotype

TABLE_3 = [
    # (diplotype, phenotype, activity score as printed or implied)
    ("*1/*10", P.NORMAL, "1.25"),
    ("*1/*41", P.NORMAL, "1.5"),
    ("*1/*9", P.NORMAL, "1.5"),
    ("*1/*1", P.NORMAL, "2"),
    ("*1/*2", P.NORMAL, "2"),
    ("*2x2/*10", P.NORMAL, "2.25"),
    ("*4/*10", P.INTERMEDIATE, "0.25"),
    ("*4/*41", P.INTERMEDIATE, "0.5"),
    ("*10/*10", P.INTERMEDIATE, "0.5"),
    ("*10/*41", P.INTERMEDIATE, "0.75"),
    ("*41/*41", P.INTERMEDIATE, "1"),
    ("*1/*5", P.INTERMEDIATE, "1"),
    ("*3/*4", P.POOR, "0"),
    ("*4/*4", P.POOR, "0"),
    ("*5/*5", P.POOR, "0"),
    ("*5/*6", P.POOR, "0"),
    ("*1x2/*9", P.ULTRARAPID, "2.5"),
]


@pytest.mark.parametrize(("diplotype", "phenotype", "score"), TABLE_3)
def test_table_3_examples(diplotype: str, phenotype: Phenotype, score: str) -> None:
    r = cyp2d6_phenotype(diplotype, SRC)
    assert r.phenotype is phenotype
    assert r.activity_score == score
    assert r.score_is_exact
    assert r.possible == (phenotype,)


@pytest.mark.parametrize("diplotype", ["*1/*1xN", "*1/*2xN", "*2/*2xN"])
def test_table_3_ultrarapid_with_unknown_copy_number(diplotype: str) -> None:
    """Even the lowest possible copy number (2) already exceeds 2.25, so UM is certain."""
    r = cyp2d6_phenotype(diplotype, SRC)
    assert r.phenotype is P.ULTRARAPID
    assert r.activity_score == ">= 3"
    assert not r.score_is_exact


def test_unknown_copy_number_is_not_defaulted_to_two() -> None:
    """*10xN/*4: AS = 0.25·N, so N = 2..4 is IM, N = 5..9 is NM, N >= 10 is UM."""
    r = cyp2d6_phenotype("*10xN/*4", SRC)
    assert r.phenotype is None
    assert r.possible == (P.INTERMEDIATE, P.NORMAL, P.ULTRARAPID)
    assert r.activity_score == ">= 0.5"


def test_working_for_unknown_copy_number_reads_as_a_bound() -> None:
    w = cyp2d6_phenotype("*10xN/*4", SRC).working
    assert w == "AS = *10xN (0.25 · N, N >= 2 unknown) + *4 (0) >= 0.5"


def test_no_function_duplication_is_exact() -> None:
    r = cyp2d6_phenotype("*4xN/*4", SRC)
    assert r.phenotype is P.POOR
    assert r.score_is_exact


def test_order_of_alleles_does_not_matter() -> None:
    a, b = cyp2d6_phenotype("*10/*1", SRC), cyp2d6_phenotype("*1/*10", SRC)
    assert (a.phenotype, a.activity_score) == (b.phenotype, b.activity_score)


def test_working_shows_the_sum() -> None:
    assert cyp2d6_phenotype("*1/*10", SRC).working == "AS = *1 (1) + *10 (0.25) = 1.25"


def test_unknown_allele_is_refused_not_guessed() -> None:
    with pytest.raises(UnknownAlleleError, match=r"\*17"):
        cyp2d6_phenotype("*1/*17", SRC)


@pytest.mark.parametrize(
    "bad", ["*1", "*1/*2/*3", "1/2", "*1/*2A", "*1/*2.001", "*0/*1", "*1x0/*1", ""]
)
def test_malformed_diplotypes_rejected(bad: str) -> None:
    with pytest.raises(ValueError):  # noqa: PT011 - message checked loosely on purpose
        parse_diplotype(bad)


def test_draft_records_cap_grade_at_c() -> None:
    r = cyp2d6_phenotype("*1/*1", SRC)
    assert r.ceiling.grade is Grade.C
    assert len(r.records) == 3  # *1 once, plus the two thresholds


class _WithExtraAllele:
    """Test source adding a made-up allele value to probe the contiguous scale."""

    def __init__(self, star: str, value: float) -> None:
        self.star, self.value = star, value

    def get(self, key: str, dimension: Dimension) -> Coefficient:
        if key == f"cyp2d6_star{self.star}.activity_value":
            base = SRC.get("cyp2d6_star1.activity_value", dimension)
            return base.model_copy(
                update={"key": key, "value": quantity(self.value, "dimensionless")}
            )
        return SRC.get(key, dimension)


def test_contiguous_scale_between_listed_scores() -> None:
    """Paper: the contiguous definition covers future values, e.g. AS 0.2 is IM, not PM."""
    r = cyp2d6_phenotype("*4/*99", _WithExtraAllele("99", 0.2))
    assert r.phenotype is P.INTERMEDIATE
    assert r.activity_score == "0.2"


def test_missing_threshold_record_is_an_error() -> None:
    class NoThresholds:
        def get(self, key: str, dimension: Dimension) -> Coefficient:
            if key.startswith("cyp2d6_phenotype."):
                raise MissingCoefficientError(key)
            return SRC.get(key, dimension)

    with pytest.raises(MissingCoefficientError):
        cyp2d6_phenotype("*1/*1", NoThresholds())
