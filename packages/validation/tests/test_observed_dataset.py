"""The observed-data manifest and the gate that decides what may be claimed.

Covers: REQ-060, REQ-062, REQ-020

The numbers live in the Evidence KB and nowhere else. This module holds only what the KB
schema has no room for: which arm an observation belongs to, what was sampled, and how well
the observation itself has been checked. These tests hold the two apart.
"""

import json
import pathlib

import pytest

from vp_validation.observed import (
    MIDAZOLAM_ARMS,
    Matrix,
    Measure,
    ObservedArm,
    Verification,
    claimable,
    load_doses,
    load_subject_counts,
    load_values,
)

BUNDLE = (
    pathlib.Path(__file__).resolve().parents[3] / "kb" / "drafts" / "observed_midazolam_pk.json"
)


def _records() -> dict[str, dict]:
    return {r["key"]: r for r in json.loads(BUNDLE.read_text())["records"]}


def test_every_arm_points_at_a_record_that_exists() -> None:
    """A manifest entry naming a record the KB does not hold is a dangling citation."""
    keys = set(_records())
    missing = [a.record_key for a in MIDAZOLAM_ARMS if a.record_key not in keys]
    assert missing == []


def test_every_record_in_the_bundle_is_used_by_an_arm() -> None:
    """The other direction: an observation nobody validates against is dead weight."""
    used = {a.record_key for a in MIDAZOLAM_ARMS}
    assert sorted(set(_records()) - used) == []


def test_the_manifest_does_not_restate_any_value() -> None:
    """The value has one home. A copy here could drift from the KB silently."""
    text = pathlib.Path(
        pathlib.Path(__file__).resolve().parents[1] / "src" / "vp_validation" / "observed.py"
    ).read_text()
    for rec in _records().values():
        assert rec["value"] not in text, f"{rec['value']} is restated in the manifest"


def test_values_load_from_the_knowledge_base_with_their_units() -> None:
    values = load_values(MIDAZOLAM_ARMS, BUNDLE)
    assert len(values) == len(MIDAZOLAM_ARMS)
    for arm in MIDAZOLAM_ARMS:
        q = values[arm.arm_id]
        expected = "[mass] * [time] / [length] ** 3" if arm.measure is Measure.AUC_INF else None
        if expected:
            assert q.check(expected), f"{arm.arm_id} is not an area"
        else:
            assert q.check("[mass] / [length] ** 3"), f"{arm.arm_id} is not a concentration"


def test_the_matrix_each_arm_sampled_matches_the_knowledge_base() -> None:
    """Gorski measured whole blood and the rest measured plasma; mixing them is a real error."""
    recs = _records()
    for arm in MIDAZOLAM_ARMS:
        assert arm.matrix.value == recs[arm.record_key]["population"]["matrix"]
    blood = [a.arm_id for a in MIDAZOLAM_ARMS if a.matrix is Matrix.WHOLE_BLOOD]
    assert blood, "the whole-blood arm must still be marked, not quietly dropped"


def test_a_single_unconfirmed_compilation_may_not_be_claimed() -> None:
    """Q10's accuracy claim rests only on observations that were actually checked."""
    weak = ObservedArm(
        arm_id="made_up",
        record_key="midazolam_observed.smith_1981_iv_bolus_auc",
        drug="midazolam",
        route="iv_bolus",
        measure=Measure.AUC_INF,
        matrix=Matrix.PLASMA,
        verification=Verification.SINGLE_COMPILATION,
        note="a value read once, in one compilation, and never checked against anything",
    )
    assert not claimable([weak])
    assert claimable([a for a in MIDAZOLAM_ARMS if a.measure is Measure.AUC_INF])


def test_what_is_claimable_today_is_stated_and_not_assumed() -> None:
    """Every arm is either read in the original or confirmed by two independent readings."""
    levels = {a.verification for a in MIDAZOLAM_ARMS}
    assert Verification.SINGLE_COMPILATION not in levels
    assert claimable(MIDAZOLAM_ARMS) == list(MIDAZOLAM_ARMS)


def test_doses_and_subject_counts_come_from_the_knowledge_base() -> None:
    """Both are part of the observation, so neither is restated in the manifest."""
    doses = load_doses(MIDAZOLAM_ARMS, BUNDLE)
    counts = load_subject_counts(MIDAZOLAM_ARMS, BUNDLE)
    for a in MIDAZOLAM_ARMS:
        assert doses[a.arm_id].to("mg").magnitude > 0, a.arm_id
        assert counts[a.arm_id] >= 1, a.arm_id
    # The smallest arm anywhere here is four people; a reader should be able to see that.
    assert min(counts.values()) == 4


@pytest.mark.parametrize("arm", MIDAZOLAM_ARMS, ids=lambda a: a.arm_id)
def test_each_arm_says_in_words_why_it_can_be_trusted(arm: ObservedArm) -> None:
    assert len(arm.note) > 40, f"{arm.arm_id} has no account of its own provenance"
