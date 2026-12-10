"""Tests for vp_core result types (P0-06, DES-020, DES-030). Magnitudes are arbitrary.

Covers: REQ-003, REQ-004
"""

from uuid import uuid4

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from vp_core import (
    UNSOURCED_PLACEHOLDER,
    Blocked,
    BoundsKind,
    DomainStatus,
    DomainVerdict,
    Estimate,
    Grade,
    GradeReason,
    PendingDecision,
    PlaceholderUsedError,
    Provenance,
    RecordRef,
)
from vp_units import quantity

SNAP = "a" * 64
PROV = Provenance(kb_snapshot_id=SNAP, records=(RecordRef(record_id=uuid4(), version=1),))
REASON = (GradeReason(code="TEST_REASON", message="test"),)


def make(**over: object) -> Estimate:
    base: dict[str, object] = {
        "quantity_name": "auc",
        "median": quantity(10, "mg*h/L"),
        "p05": quantity(5, "mg*h/L"),
        "p95": quantity(20, "mg*h/L"),
        "bounds_kind": BoundsKind.UNCERTAINTY_INTERVAL,
        "grade": Grade.B,
        "grade_reasons": REASON,
        "domain": DomainVerdict.inside(),
        "provenance": PROV,
    }
    base.update(over)
    return Estimate.model_validate(base)


# ---- Estimate ----


def test_valid_estimate() -> None:
    e = make()
    assert e.grade is Grade.B
    dumped = e.model_dump(mode="json")
    assert dumped["median"]["value"] == 10.0
    assert quantity(1, dumped["median"]["unit"]).units == quantity(1, "mg*h/L").units


def test_no_bare_value_estimate() -> None:
    with pytest.raises(ValidationError):
        Estimate.model_validate({"quantity_name": "auc", "median": quantity(1, "mg")})


def test_bounds_must_be_ordered() -> None:
    with pytest.raises(ValidationError):
        make(p05=quantity(15, "mg*h/L"))


def test_bounds_compared_after_unit_conversion() -> None:
    make(p05=quantity(5000, "µg*h/L"))  # 5 mg*h/L, valid
    with pytest.raises(ValidationError):
        make(p05=quantity(0.02, "g*h/L"))  # 20 mg*h/L > median


def test_bounds_must_share_dimension() -> None:
    with pytest.raises(ValidationError):
        make(p95=quantity(20, "mg/L"))


def test_zero_width_interval_needs_measured_label() -> None:
    q = quantity(10, "mg*h/L")
    with pytest.raises(ValidationError):
        make(p05=q, p95=q, median=q)
    make(p05=q, p95=q, median=q, bounds_kind=BoundsKind.MEASURED_EXACT)
    with pytest.raises(ValidationError):
        make(bounds_kind=BoundsKind.MEASURED_EXACT)


def test_grade_reasons_required() -> None:
    with pytest.raises(ValidationError):
        make(grade_reasons=())


def test_blocked_domain_cannot_be_estimate() -> None:
    with pytest.raises(ValidationError):
        make(domain=DomainVerdict(status=DomainStatus.BLOCKED, reasons=("x",)))


def test_extrapolated_cannot_be_grade_a() -> None:
    ext = DomainVerdict(status=DomainStatus.EXTRAPOLATED, reasons=("age outside range",))
    with pytest.raises(ValidationError):
        make(domain=ext, grade=Grade.A)
    make(domain=ext, grade=Grade.B)


def test_estimate_is_frozen() -> None:
    e = make()
    with pytest.raises(ValidationError):
        e.grade = Grade.A  # type: ignore[misc]


def test_blocked_requires_blocked_verdict() -> None:
    Blocked(
        quantity_name="auc",
        domain=DomainVerdict(status=DomainStatus.BLOCKED, reasons=("no human PK",)),
        explanation="No validated model",
    )
    with pytest.raises(ValidationError):
        Blocked(quantity_name="auc", domain=DomainVerdict.inside(), explanation="x")


def test_provenance_snapshot_id_format() -> None:
    with pytest.raises(ValidationError):
        Provenance(kb_snapshot_id="latest")


# ---- Domain ----


def test_domain_reasons_rules() -> None:
    with pytest.raises(ValidationError):
        DomainVerdict(status=DomainStatus.IN, reasons=("x",))
    with pytest.raises(ValidationError):
        DomainVerdict(status=DomainStatus.EXTRAPOLATED)
    with pytest.raises(ValidationError):
        DomainVerdict(status=DomainStatus.BLOCKED, reasons=("  ",))


statuses = st.sampled_from(list(DomainStatus))


@st.composite
def verdicts(draw: st.DrawFn) -> DomainVerdict:
    s = draw(statuses)
    if s is DomainStatus.IN:
        return DomainVerdict.inside()
    reasons = draw(st.lists(st.sampled_from(["a", "b", "c"]), min_size=1, max_size=3))
    return DomainVerdict(status=s, reasons=tuple(reasons))


@given(vs=st.lists(verdicts(), min_size=1, max_size=6))
def test_combine_takes_worst(vs: list[DomainVerdict]) -> None:
    c = DomainVerdict.combine(*vs)
    order = list(DomainStatus)
    assert order.index(c.status) == max(order.index(v.status) for v in vs)
    for v in vs:
        for r in v.reasons:
            assert r in c.reasons


# ---- Grade ----


def test_worst_grade() -> None:
    assert Grade.worst(Grade.A, Grade.C, Grade.B) is Grade.C
    with pytest.raises(ValueError, match="at least one"):
        Grade.worst()


def test_grade_reason_code_format() -> None:
    with pytest.raises(ValidationError):
        GradeReason(code="lower", message="x")


# ---- Placeholders ----


def test_placeholder_cannot_be_used_as_number() -> None:
    p = UNSOURCED_PLACEHOLDER("test_value", "test")
    with pytest.raises(PlaceholderUsedError):
        float(p)
    with pytest.raises(PlaceholderUsedError):
        _ = p * 2
    with pytest.raises(PlaceholderUsedError):
        _ = 2 + p
    with pytest.raises(PlaceholderUsedError):
        bool(p)


def test_pending_decision_raises() -> None:
    with pytest.raises(PlaceholderUsedError, match="Q4"):
        PendingDecision("Q4", "fold threshold").require()
