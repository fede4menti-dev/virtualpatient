"""HLA rules: the right CPIC 2017 table row, verbatim text, nothing from memory.

Covers: REQ-045, REQ-034, REQ-001
"""

import pytest

from vp_immune import Hla, assess

B, A = "HLA-B*15:02", "HLA-A*31:01"
P, N, U = Hla.POSITIVE, Hla.NEGATIVE, Hla.NOT_TESTED


@pytest.mark.parametrize(
    ("b", "a", "row", "strong"),
    [
        (N, N, "HLA-B*15:02 negative and HLA-A*31:01 negative",
         "Use carbamazepine per standard dosing guidelines."),
        (N, P, "HLA-B*15:02 negative and HLA-A*31:01 positive",
         "If patient is carbamazepine-naïve and alternative agents are available, do not use "
         "carbamazepine."),
        (P, N, "HLA-B*15:02 positive and any HLA-A*31:01 genotype (or HLA-A*31:01 genotype "
         "unknown)", "If patient is carbamazepine-naïve, do not use carbamazepine."),
        (P, P, "HLA-B*15:02 positive and any HLA-A*31:01 genotype (or HLA-A*31:01 genotype "
         "unknown)", "If patient is carbamazepine-naïve, do not use carbamazepine."),
    ],
)  # fmt: skip
def test_carbamazepine_rows(b: Hla, a: Hla, row: str, strong: str) -> None:
    r = assess("carbamazepine", {B: b, A: a})
    assert r.status == "rule_applied"
    assert r.genotype_row == row
    assert r.recommendations[0].text == strong
    assert r.recommendations[0].classification == "Strong"
    assert all(x.classification in ("Strong", "Optional") for x in r.recommendations)
    assert r.source_locator == "Table 2"
    assert "doi:10.1002/cpt.1004" in r.source


def test_one_allele_untested_follows_footnote_a() -> None:
    r = assess("carbamazepine", {A: P})  # B untested: assumed negative
    assert r.genotype_row == "HLA-B*15:02 negative and HLA-A*31:01 positive"
    assert any("footnote a" in n for n in r.notes)
    r2 = assess("carbamazepine", {B: N})
    assert r2.genotype_row == "HLA-B*15:02 negative and HLA-A*31:01 negative"


def test_nothing_tested_gives_no_recommendation() -> None:
    r = assess("carbamazepine", {})
    assert r.status == "genotype_needed"
    assert r.recommendations == ()


def test_oxcarbazepine_uses_hla_b_only() -> None:
    r = assess("oxcarbazepine", {B: P, A: N})
    assert r.source_locator == "Table 3"
    assert (
        r.recommendations[0].text == "If patient is oxcarbazepine-naïve, do not use oxcarbazepine."
    )
    assert "\u2013" in r.recommendations[1].text  # the guideline's en dash, kept verbatim
    assert assess("oxcarbazepine", {A: P}).status == "genotype_needed"


def test_guidelines_not_read_apply_no_rule() -> None:
    for drug in ("abacavir", "allopurinol"):
        r = assess(drug, {B: P})
        assert r.status == "pending_source"
        assert r.recommendations == ()
        assert "not been read" in r.notes[0]
    with pytest.raises(KeyError):
        assess("penicillin", {})
