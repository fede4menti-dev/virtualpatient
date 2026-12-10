"""Tests for canonical hashing and simulation snapshots (P0-13). Values are arbitrary.

Covers: REQ-014, REQ-027
"""

import math
import uuid

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from vp_audit import CanonicalisationError, SimSnapshotContent, canonical_hash, canonical_json

json_values = st.recursive(
    st.none()
    | st.booleans()
    | st.integers()
    | st.text()
    | st.floats(allow_nan=False, allow_infinity=False),
    lambda inner: st.lists(inner, max_size=4) | st.dictionaries(st.text(), inner, max_size=4),
    max_leaves=20,
)


@given(d=st.dictionaries(st.text(), json_values, max_size=6), seed=st.randoms())
def test_key_order_does_not_change_hash(d, seed) -> None:  # type: ignore[no-untyped-def]
    items = list(d.items())
    seed.shuffle(items)
    assert canonical_hash(d) == canonical_hash(dict(items))


@given(v=json_values)
def test_canonical_json_is_stable(v) -> None:  # type: ignore[no-untyped-def]
    assert canonical_json(v) == canonical_json(v)


@pytest.mark.parametrize("bad", [math.nan, math.inf, {"a": object()}, {1: "x"}, {"s": {1, 2}}])
def test_non_canonical_rejected(bad: object) -> None:
    with pytest.raises(CanonicalisationError):
        canonical_json(bad)


def content(**over: object) -> SimSnapshotContent:
    base: dict[str, object] = {
        "patient_id": str(uuid.UUID(int=1)),
        "patient_version": 1,
        "regimen": {"drugs": [{"code": "x", "dose": {"value": 1, "unit": "mg"}}]},
        "kb_snapshot_id": "a" * 64,
        "models": [{"model_id": "b", "version": "1"}, {"model_id": "a", "version": "2"}],
        "units_registry_sha256": "c" * 64,
        "solver": {"method": "BDF", "rtol": 1e-8, "atol": 1e-10, "solver_units": "mg_L_h"},
        "rng": {"algorithm": "PCG64", "seed": 42, "design": "latin_hypercube", "n_samples": 1000},
        "code": {"git_commit": "d" * 40, "dirty": False, "lockfile_sha256": "e" * 64},
        "platform": {
            "python": "3.12",
            "numpy": "2",
            "scipy": "1",
            "blas": "openblas",
            "cpu_arch": "x86_64",
        },
    }
    base.update(over)
    return SimSnapshotContent.model_validate(base)


def test_snapshot_id_ignores_model_listing_order() -> None:
    a = content()
    b = content(models=[{"model_id": "a", "version": "2"}, {"model_id": "b", "version": "1"}])
    assert a.snapshot_id() == b.snapshot_id()


def test_snapshot_id_changes_with_any_input() -> None:
    base = content().snapshot_id()
    assert content(patient_version=2).snapshot_id() != base
    assert content(kb_snapshot_id="f" * 64).snapshot_id() != base
    rng = {"algorithm": "PCG64", "seed": 43, "design": "latin_hypercube", "n_samples": 1000}
    assert content(rng=rng).snapshot_id() != base


def test_dirty_tree_refused() -> None:
    with pytest.raises(ValidationError):
        content(code={"git_commit": "d" * 40, "dirty": True, "lockfile_sha256": "e" * 64})


def test_duplicate_model_refused() -> None:
    with pytest.raises(ValidationError):
        content(models=[{"model_id": "a", "version": "1"}, {"model_id": "a", "version": "2"}])


def test_unknown_solver_refused() -> None:
    with pytest.raises(ValidationError):
        content(solver={"method": "RK45", "rtol": 1e-8, "atol": 1e-10, "solver_units": "x"})
