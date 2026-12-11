"""Route registry: every SPEC §7.3 route is listed, and none is open without a model.

Covers: REQ-047, REQ-004
"""

import pytest

from vp_routes import ROUTES, RouteStatus, availability, route

SPEC_ROUTES = {
    "iv_bolus", "iv_infusion", "oral", "sublingual", "buccal", "rectal", "intramuscular",
    "subcutaneous", "intradermal", "transdermal", "topical", "inhaled", "intranasal",
    "ophthalmic", "otic", "vaginal", "intrathecal", "epidural", "intra_articular",
    "intravitreal", "intraosseous", "intraperitoneal", "intratumoral", "local_injection",
}  # fmt: skip


def test_every_spec_route_is_listed_once() -> None:
    ids = [r.id for r in ROUTES]
    assert len(ids) == len(set(ids))
    assert set(ids) == SPEC_ROUTES


def test_modelled_routes_name_their_assumptions() -> None:
    for r in ROUTES:
        if r.status is RouteStatus.MODELLED:
            assert r.assumptions, r.id
        else:
            assert "blocked for every drug" in r.detail, r.id


def test_only_the_three_input_models_exist() -> None:
    modelled = {r.id for r in ROUTES if r.status is RouteStatus.MODELLED}
    assert modelled == {"iv_bolus", "iv_infusion", "oral"}


def test_unknown_route_is_an_error_not_a_default() -> None:
    with pytest.raises(KeyError, match="not in the SPEC"):
        route("intravenous")


def test_a_route_needs_both_the_engine_and_the_drug() -> None:
    drug_routes = ("iv_bolus",)
    blocked = {"oral": "No sourced Fa or Fg."}
    assert availability("iv_bolus", drug_routes, blocked)[0]
    ok, why = availability("oral", drug_routes, blocked)
    assert not ok
    assert why == "No sourced Fa or Fg."
    ok, why = availability("iv_infusion", drug_routes, blocked)
    assert not ok
    assert "no sourced values" in why
    # A drug cannot open a route the engine does not model.
    ok, why = availability("inhaled", ("inhaled",), {})
    assert not ok
    assert "blocked for every drug" in why
