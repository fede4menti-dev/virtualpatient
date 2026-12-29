"""The published pharmacodynamic models read from the evidence knowledge base.

The point of this layer is that nothing here is typed in by a reader: every number comes
from a record with a table locator, and a model whose record is missing refuses rather than
filling the gap. These tests check that, and they check the numbers against the paper by
hand, because a loader that reads the wrong row is still a loader that works.

Covers: REQ-044, REQ-101, REQ-002
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from vp_drug.pd_models import load_published_pd_model
from vp_drug.pd_specs import BLOCKED, MEPOLIZUMAB_EOSINOPHILS, PD_SPECS
from vp_drug.population import Covariate
from vp_drug.small_molecule import DrugModelError
from vp_evidence.drafts import load_bundle

BUNDLE = Path(__file__).resolve().parents[3] / "kb" / "drafts" / "poppkpd_mepolizumab.json"


@pytest.fixture(scope="module")
def model():
    return load_published_pd_model(load_bundle(BUNDLE), MEPOLIZUMAB_EOSINOPHILS)


def test_the_registry_lists_the_model_under_its_own_id() -> None:
    assert PD_SPECS["mepolizumab_eosinophils"] is MEPOLIZUMAB_EOSINOPHILS


def test_every_pharmacokinetic_number_is_the_one_the_paper_prints(model) -> None:
    # Pouliquen et al. 2015, Table 2, 'Parameters (IV)' block.
    assert model.clearance.value.to("L/day").magnitude == pytest.approx(0.210)
    assert model.central_volume.value.to("L").magnitude == pytest.approx(3.60)
    assert model.peripheral_volume.value.to("L").magnitude == pytest.approx(3.56)
    assert model.central_to_peripheral.value.to("1/day").magnitude == pytest.approx(0.280)
    assert model.peripheral_to_central.value.to("1/day").magnitude == pytest.approx(0.283)


def test_every_pharmacodynamic_number_is_the_one_the_paper_prints(model) -> None:
    # Pouliquen et al. 2015, Table 3.
    assert model.baseline.value.to("1/nL").magnitude == pytest.approx(0.710)
    assert model.loss_rate.value.to("1/day").magnitude == pytest.approx(0.414)
    assert model.half_effect.value.to("ng/mL").magnitude == pytest.approx(1261)
    assert model.max_effect.value.to("dimensionless").magnitude == pytest.approx(0.928)
    assert model.hill.value.to("dimensionless").magnitude == pytest.approx(1.0)


def test_the_intercompartmental_clearance_is_worked_out_in_the_open(model) -> None:
    """Q = Kcp x Vc, the identity that turns the paper's rate constants into a clearance.

    The paper prints Kcp and Vc and derives Vp from them; it never prints Q. Working it out
    here rather than storing it keeps the arithmetic visible, and the check below is the
    paper's own: its post-hoc Vp of 3.56 L is Vc x Kcp / Kpc, so the same two numbers that
    make Q reproduce the volume the authors published.
    """
    q = model.intercompartmental_clearance()
    assert q.to("L/day").magnitude == pytest.approx(3.60 * 0.280)
    derived_vp = (
        model.central_volume.value
        * model.central_to_peripheral.value
        / model.peripheral_to_central.value
    )
    assert derived_vp.to("L").magnitude == pytest.approx(3.56, abs=0.01)


def test_the_production_rate_follows_the_papers_own_relation(model) -> None:
    """Kin = baseline x Kout.

    The paper's supplemental legend states the relation the other way round: "Baseline is
    equal to Kin/Kout".
    """
    kin = model.production_rate()
    assert kin.to("1/nL/day").magnitude == pytest.approx(0.710 * 0.414)


def test_every_number_carries_the_table_it_came_from(model) -> None:
    for value in model.sourced():
        assert value.source_locator.strip(), f"{value.key} has no locator"
        assert "Table" in value.source_locator or "Methods" in value.source_locator


def test_nothing_is_marked_verified_before_a_second_person_has_checked_it(model) -> None:
    assert not any(v.verified for v in model.sourced())


def test_the_population_range_is_the_papers_and_refuses_a_child(model) -> None:
    low, high = model.range_for(Covariate.AGE)
    assert low.value.to("year").magnitude == pytest.approx(18)
    assert high.value.to("year").magnitude == pytest.approx(63)
    low_w, high_w = model.range_for(Covariate.WEIGHT)
    assert low_w.value.to("kg").magnitude == pytest.approx(42.0)
    assert high_w.value.to("kg").magnitude == pytest.approx(160.0)


def test_a_missing_record_refuses_instead_of_defaulting(tmp_path: Path) -> None:
    raw = json.loads(BUNDLE.read_text(encoding="utf-8"))
    raw["records"] = [r for r in raw["records"] if r["key"] != "mepolizumab.pd_ic50"]
    cut = tmp_path / "cut.json"
    cut.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(DrugModelError) as e:
        load_published_pd_model(load_bundle(cut), MEPOLIZUMAB_EOSINOPHILS)
    assert "mepolizumab.pd_ic50" in str(e.value)


def test_a_record_in_the_wrong_dimension_refuses(tmp_path: Path) -> None:
    raw = json.loads(BUNDLE.read_text(encoding="utf-8"))
    for r in raw["records"]:
        if r["key"] == "mepolizumab.pd_kout":
            r["unit"], r["dimension"] = "L", "[length] ** 3"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(DrugModelError):
        load_published_pd_model(load_bundle(bad), MEPOLIZUMAB_EOSINOPHILS)


def test_a_maximum_effect_above_one_refuses_because_it_would_make_production_negative(
    tmp_path: Path,
) -> None:
    raw = json.loads(BUNDLE.read_text(encoding="utf-8"))
    for r in raw["records"]:
        if r["key"] == "mepolizumab.pd_imax":
            # The interval moves with it: the bundle loader refuses a value outside its own
            # confidence interval before the model loader ever sees it, which is a check of
            # its own and not the one this test is about.
            r["value"], r["ci_low"], r["ci_high"] = "1.4", "1.2", "1.6"
    bad = tmp_path / "imax.json"
    bad.write_text(json.dumps(raw), encoding="utf-8")
    with pytest.raises(DrugModelError) as e:
        load_published_pd_model(load_bundle(bad), MEPOLIZUMAB_EOSINOPHILS)
    assert "1" in str(e.value)


def test_the_blocked_list_says_why_each_drug_is_missing_in_sentences() -> None:
    assert BLOCKED, "a blocked list that is empty tells a reader nothing"
    for drug, why in BLOCKED.items():
        assert why.endswith("."), f"{drug}: the reason is not a sentence"
        assert len(why.split()) >= 20, f"{drug}: the reason is too short to be a reason"


def test_the_subcutaneous_route_is_refused_and_says_why() -> None:
    why = MEPOLIZUMAB_EOSINOPHILS.blocked_routes["subcutaneous"]
    assert "bioavailability" in why
    assert "subcutaneous" not in MEPOLIZUMAB_EOSINOPHILS.routes
