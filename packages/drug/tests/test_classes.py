"""Drug-class registry: every SPEC §7.1 class is represented, and only modelled ones run.

Covers: REQ-048, REQ-004
"""

import pytest

from vp_drug.classes import CLASSES, Support, can_simulate_for_patient, drug_class


def test_spec_classes_are_all_listed_once() -> None:
    ids = [c.id for c in CLASSES]
    assert len(ids) == len(set(ids))
    for needed in ("small_molecule", "monoclonal_antibody", "peptide", "oligonucleotide",
                   "mrna_lnp", "cell_therapy", "gene_therapy", "vaccine"):  # fmt: skip
        assert needed in ids


def test_biologics_have_structure_but_cannot_run_for_a_patient() -> None:
    ok, why = can_simulate_for_patient("monoclonal_antibody")
    assert not ok
    assert "no drug of this class has sourced values" in why
    assert drug_class("monoclonal_antibody").support is Support.STRUCTURE_ONLY


def test_unmodelled_classes_are_blocked_and_unknown_ones_error() -> None:
    assert not can_simulate_for_patient("vaccine")[0]
    assert can_simulate_for_patient("small_molecule")[0]
    with pytest.raises(KeyError):
        drug_class("antibody")
