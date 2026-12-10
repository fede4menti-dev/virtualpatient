"""Tests for KB snapshots and the evidence resolver (P0-11). Values are arbitrary fixtures.

Covers: REQ-022, REQ-020
"""

import uuid

import pytest
from hypothesis import given
from hypothesis import strategies as st
from sqlalchemy import Engine

from vp_db.testing import act, add_record, seed_source
from vp_evidence import (
    AmbiguousEvidenceError,
    EvidenceResolver,
    MalformedRecordError,
    MissingEvidence,
    ParameterQuery,
    ResolvedParameter,
    SnapshotNotFoundError,
    compute_snapshot_id,
    create_snapshot,
)
from vp_units import Dimension

Q = ParameterQuery(
    entity_type="drug", entity_ref="testdrug", name="dose_cap", dimension=Dimension.MASS
)
ADULT = {"population": "adult"}


def rec(c, src, **kw):  # type: ignore[no-untyped-def]
    base = {
        "entity_type": "drug",
        "entity_ref": "testdrug",
        "name": "dose_cap",
        "population": ADULT,
    }
    base.update(kw)
    return add_record(c, src, **base)


# ---------------- snapshot id ----------------

members = st.lists(
    st.tuples(
        st.uuids(),
        st.integers(1, 5),
        st.text("0123456789abcdef", min_size=64, max_size=64),
        st.sampled_from(["verified", "unverified"]),
    ),
    max_size=10,
    unique_by=lambda m: (m[0], m[1]),
)


@given(m=members, seed=st.randoms())
def test_snapshot_id_order_independent(m, seed) -> None:  # type: ignore[no-untyped-def]
    shuffled = list(m)
    seed.shuffle(shuffled)
    assert compute_snapshot_id(m, include_fixtures=False) == compute_snapshot_id(
        shuffled, include_fixtures=False
    )


def test_snapshot_id_depends_on_fixture_flag() -> None:
    assert compute_snapshot_id([], include_fixtures=True) != compute_snapshot_id(
        [], include_fixtures=False
    )


# ---------------- snapshot contents ----------------


def test_snapshot_excludes_fixtures_by_default(engine: Engine) -> None:
    with engine.begin() as c:
        rec(c, seed_source(c))
        real = create_snapshot(c, created_by="test")
        with_fx = create_snapshot(c, created_by="test", include_fixtures=True)
        r = EvidenceResolver(c, real)
        assert isinstance(r.resolve(Q, ADULT), MissingEvidence)
        assert isinstance(EvidenceResolver(c, with_fx).resolve(Q, ADULT), ResolvedParameter)


def test_snapshot_is_reproducible_and_changes_with_kb(engine: Engine) -> None:
    with engine.begin() as c:
        src = seed_source(c)
        rid = rec(c, src)
        s1 = create_snapshot(c, created_by="t", include_fixtures=True)
        assert create_snapshot(c, created_by="t", include_fixtures=True) == s1
        act(c, rid, "bob", "verify")
        s2 = create_snapshot(c, created_by="t", include_fixtures=True)
        assert s2 != s1


def test_disputed_latest_version_excludes_record(engine: Engine) -> None:
    with engine.begin() as c:
        src = seed_source(c)
        rid = rec(c, src)
        act(c, rid, "bob", "verify")
        rec(c, src, record_id=rid, version=2, change_note="corrected", value="2")
        act(c, rid, "carol", "dispute", "doubt", version=2)
        sid = create_snapshot(c, created_by="t", include_fixtures=True)
        # Version 1 was verified, but the latest version is disputed: nothing is used.
        assert isinstance(EvidenceResolver(c, sid).resolve(Q, ADULT), MissingEvidence)


# ---------------- resolver ----------------


def test_unknown_snapshot_rejected(engine: Engine) -> None:
    with engine.begin() as c, pytest.raises(SnapshotNotFoundError):
        EvidenceResolver(c, "0" * 64)


def test_resolves_with_units_and_provenance(engine: Engine) -> None:
    with engine.begin() as c:
        rid = rec(c, seed_source(c), value="250", unit="mg")
        act(c, rid, "bob", "verify")
        r = EvidenceResolver(c, create_snapshot(c, created_by="t", include_fixtures=True))
        got = r.resolve(Q, ADULT)
        assert isinstance(got, ResolvedParameter)
        assert got.value.to("g").magnitude == pytest.approx(0.25)
        assert got.verified
        assert r.used == (got.ref,)


def test_unverified_returned_flagged(engine: Engine) -> None:
    with engine.begin() as c:
        rec(c, seed_source(c))
        r = EvidenceResolver(c, create_snapshot(c, created_by="t", include_fixtures=True))
        got = r.resolve(Q, ADULT)
        assert isinstance(got, ResolvedParameter)
        assert not got.verified


def test_verified_preferred_over_unverified(engine: Engine) -> None:
    with engine.begin() as c:
        src = seed_source(c)
        rec(c, src, value="1")
        good = rec(c, src, value="2")
        act(c, good, "bob", "verify")
        r = EvidenceResolver(c, create_snapshot(c, created_by="t", include_fixtures=True))
        got = r.resolve(Q, ADULT)
        assert isinstance(got, ResolvedParameter)
        assert got.ref.record_id == good


def test_two_verified_matches_is_a_conflict(engine: Engine) -> None:
    with engine.begin() as c:
        src = seed_source(c)
        for v in ("1", "2"):
            act(c, rec(c, src, value=v), "bob", "verify")
        r = EvidenceResolver(c, create_snapshot(c, created_by="t", include_fixtures=True))
        with pytest.raises(AmbiguousEvidenceError, match="conflict"):
            r.resolve(Q, ADULT)


def test_population_must_match_exactly(engine: Engine) -> None:
    with engine.begin() as c:
        rec(c, seed_source(c), population={"population": "adult", "sex": "female"})
        r = EvidenceResolver(c, create_snapshot(c, created_by="t", include_fixtures=True))
        assert isinstance(r.resolve(Q, ADULT), MissingEvidence)  # sex unknown: no assumption
        assert isinstance(r.resolve(Q, {**ADULT, "sex": "female"}), ResolvedParameter)
        assert isinstance(r.resolve(Q, {**ADULT, "sex": "male"}), MissingEvidence)


def test_empty_population_rejected(engine: Engine) -> None:
    with engine.begin() as c:
        rec(c, seed_source(c), population={})
        r = EvidenceResolver(c, create_snapshot(c, created_by="t", include_fixtures=True))
        with pytest.raises(MalformedRecordError, match="empty population"):
            r.resolve(Q, ADULT)


def test_dimension_mismatch_rejected(engine: Engine) -> None:
    with engine.begin() as c:
        rec(c, seed_source(c), unit="mL", dimension="[length] ** 3")
        r = EvidenceResolver(c, create_snapshot(c, created_by="t", include_fixtures=True))
        with pytest.raises(MalformedRecordError, match="dimension"):
            r.resolve(Q, ADULT)


def test_unit_lying_about_dimension_rejected(engine: Engine) -> None:
    with engine.begin() as c:
        rec(c, seed_source(c), unit="mL", dimension="[mass]")
        r = EvidenceResolver(c, create_snapshot(c, created_by="t", include_fixtures=True))
        with pytest.raises(MalformedRecordError):
            r.resolve(Q, ADULT)


def test_random_uuid_query_misses(engine: Engine) -> None:
    with engine.begin() as c:
        rec(c, seed_source(c))
        r = EvidenceResolver(c, create_snapshot(c, created_by="t", include_fixtures=True))
        q = Q.model_copy(update={"entity_ref": str(uuid.uuid4())})
        assert isinstance(r.resolve(q, ADULT), MissingEvidence)
