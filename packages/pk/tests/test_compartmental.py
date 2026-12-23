"""Compartmental population-PK models checked against the textbook closed forms.

The parameter values here are arbitrary numbers chosen to exercise the arithmetic over a
wide range. They are NOT clinical values and must never be read as such.

Covers: REQ-101
"""

import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from vp_pk import Bolus, Regimen, simulate_reference
from vp_pk import analytical as an
from vp_pk.compartmental import (
    CENTRAL,
    DEPOT,
    PERIPHERAL,
    CompartmentalParameters,
    build_model,
    disposition_rate_constants,
    half_lives,
    steady_state_volume,
)
from vp_units import quantity as q
from vp_units import quantity_array


def _times(hours: list[float]):
    return quantity_array(np.array(hours), "h")


def one_cpt(cl: float = 4.0, v: float = 30.0) -> CompartmentalParameters:
    return CompartmentalParameters(clearance=q(cl, "L/h"), central_volume=q(v, "L"))


def two_cpt(
    cl: float = 4.0, v1: float = 10.0, qq: float = 7.0, v2: float = 25.0
) -> CompartmentalParameters:
    return CompartmentalParameters(
        clearance=q(cl, "L/h"),
        central_volume=q(v1, "L"),
        intercompartmental_clearance=q(qq, "L/h"),
        peripheral_volume=q(v2, "L"),
    )


def test_one_compartment_model_has_one_compartment_and_one_elimination() -> None:
    m = build_model(one_cpt())
    assert m.compartment_names == (CENTRAL,)
    assert m.depot_names == ()
    assert len(m.eliminations) == 1
    assert m.exchanges == ()


def test_two_compartment_model_links_central_and_peripheral() -> None:
    m = build_model(two_cpt())
    assert m.compartment_names == (CENTRAL, PERIPHERAL)
    assert len(m.exchanges) == 1
    assert {m.exchanges[0].a, m.exchanges[0].b} == {CENTRAL, PERIPHERAL}


def test_depot_is_built_only_when_absorption_is_given() -> None:
    p = CompartmentalParameters(
        clearance=q(4.0, "L/h"),
        central_volume=q(30.0, "L"),
        absorption_rate=q(1.2, "1/h"),
        bioavailability=q(0.6, "dimensionless"),
    )
    m = build_model(p)
    assert m.depot_names == (DEPOT,)
    assert m.depots[0].target == CENTRAL
    assert p.has_depot


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"intercompartmental_clearance": q(3.0, "L/h")}, "peripheral volume"),
        ({"peripheral_volume": q(3.0, "L")}, "peripheral volume"),
        ({"absorption_rate": q(1.0, "1/h")}, "bioavailable fraction"),
        ({"bioavailability": q(0.5, "dimensionless")}, "bioavailable fraction"),
    ],
)
def test_half_specified_models_are_refused(kwargs: dict, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        CompartmentalParameters(clearance=q(4.0, "L/h"), central_volume=q(30.0, "L"), **kwargs)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"clearance": q(0.0, "L/h")}, "clearance must be > 0"),
        ({"central_volume": q(-1.0, "L")}, "central volume must be > 0"),
    ],
)
def test_non_positive_parameters_are_refused(kwargs: dict, message: str) -> None:
    base = {"clearance": q(4.0, "L/h"), "central_volume": q(30.0, "L")}
    with pytest.raises(ValueError, match=message):
        CompartmentalParameters(**{**base, **kwargs})


@pytest.mark.parametrize("f", [0.0, 1.2, -0.5])
def test_bioavailability_outside_zero_to_one_is_refused(f: float) -> None:
    with pytest.raises(ValueError, match="bioavailability must be within"):
        CompartmentalParameters(
            clearance=q(4.0, "L/h"),
            central_volume=q(30.0, "L"),
            absorption_rate=q(1.0, "1/h"),
            bioavailability=q(f, "dimensionless"),
        )


def test_one_compartment_matches_the_closed_form_bolus() -> None:
    p = one_cpt(cl=5.0, v=40.0)
    t = _times([0.0, 0.5, 1.0, 4.0, 12.0, 24.0])
    run = simulate_reference(
        build_model(p),
        Regimen(doses=(Bolus(time=q(0, "h"), amount=q(500, "mg"), compartment=CENTRAL),)),
        t,
    )
    want = an.one_cpt_iv_bolus(q(500, "mg"), p.central_volume, p.clearance, t)
    got = run.concentrations[CENTRAL].to("mg/L").magnitude
    assert np.allclose(got, want.to("mg/L").magnitude, rtol=1e-9, atol=1e-12)


def test_two_compartment_matches_the_closed_form_bolus() -> None:
    p = two_cpt(cl=3.0, v1=8.0, qq=6.0, v2=20.0)
    t = _times([0.0, 0.25, 1.0, 3.0, 8.0, 24.0, 48.0])
    run = simulate_reference(
        build_model(p),
        Regimen(doses=(Bolus(time=q(0, "h"), amount=q(1000, "mg"), compartment=CENTRAL),)),
        t,
    )
    want = an.two_cpt_iv_bolus(
        q(1000, "mg"),
        v1=p.central_volume,
        clearance=p.clearance,
        q=p.intercompartmental_clearance,
        v2=p.peripheral_volume,
        t=t,
    )
    got = run.concentrations[CENTRAL].to("mg/L").magnitude
    assert np.allclose(got, want.to("mg/L").magnitude, rtol=1e-8, atol=1e-12)


def test_one_compartment_half_life_is_ln2_over_k() -> None:
    p = one_cpt(cl=4.0, v=40.0)
    (t_half,) = half_lives(p)
    assert t_half.to("h").magnitude == pytest.approx(math.log(2) / (4.0 / 40.0))


def test_two_compartment_phases_are_ordered_fast_then_slow() -> None:
    a, b = disposition_rate_constants(two_cpt())
    assert a.to("1/h").magnitude > b.to("1/h").magnitude
    fast, slow = half_lives(two_cpt())
    assert fast.to("h").magnitude < slow.to("h").magnitude


@settings(deadline=None, max_examples=40)
@given(
    cl=st.floats(0.1, 50.0),
    v1=st.floats(1.0, 100.0),
    qq=st.floats(0.1, 50.0),
    v2=st.floats(1.0, 300.0),
)
def test_macro_constants_reproduce_the_micro_constants(
    cl: float, v1: float, qq: float, v2: float
) -> None:
    """alpha + beta = k10 + k12 + k21 and alpha · beta = k10 · k21 (Gibaldi and Perrier)."""
    p = two_cpt(cl=cl, v1=v1, qq=qq, v2=v2)
    a, b = (x.to("1/h").magnitude for x in disposition_rate_constants(p))
    k10, k12, k21 = cl / v1, qq / v1, qq / v2
    assert a + b == pytest.approx(k10 + k12 + k21, rel=1e-9)
    assert a * b == pytest.approx(k10 * k21, rel=1e-9)


def test_steady_state_volume_adds_the_peripheral_compartment() -> None:
    assert steady_state_volume(one_cpt(v=30.0)).to("L").magnitude == pytest.approx(30.0)
    assert steady_state_volume(two_cpt(v1=10.0, v2=25.0)).to("L").magnitude == pytest.approx(35.0)


def test_compartment_count_is_reported() -> None:
    assert one_cpt().compartments == 1
    assert two_cpt().compartments == 2
