"""Registry of every route of administration in SPEC §7.3, and what the engine can do with it.

Rule 3 (applicability) for routes: a route is either modelled by the engine, with the
assumptions it rests on, or it is NOT_MODELLED and every run that asks for it is blocked with
the reason below. The registry never says a route is validated: validation is per drug, per
population and per route (SPEC §7.3, §10), and lives with each drug model.

A drug still has to list a route itself (``SmallMoleculeModel.routes``) before it can be used:
``engine_supported`` here only means the maths exists.

This list is SPEC §7.3's, exactly, and is not extended here: a drug model may block a route
that SPEC does not list (vancomycin blocks intraventricular, which its own paper mentions),
and that stays with the model. The screens' name map in apps/web/src/ui/routeNames.ts
therefore covers this list and those extras, and a test holds it to at least this list
(F-195).
"""

from dataclasses import dataclass
from enum import StrEnum


class RouteStatus(StrEnum):
    """What the engine can do with a route."""

    MODELLED = "modelled"
    """The engine has an input model for it; each drug still needs its own sourced values."""
    NOT_MODELLED = "not_modelled"
    """No input model yet: blocked for every drug."""


@dataclass(frozen=True)
class RouteInfo:
    """One route of administration."""

    id: str
    name: str
    status: RouteStatus
    detail: str
    assumptions: tuple[str, ...] = ()


_NOT_YET = "No absorption model for this route yet (Phase 4), so it is blocked for every drug."
_SITE = (
    "Needs a site-specific absorption model with sourced local tissue values. "
    "None is built yet, so it is blocked for every drug."
)


def _blocked(rid: str, name: str, why: str = _NOT_YET) -> RouteInfo:
    return RouteInfo(rid, name, RouteStatus.NOT_MODELLED, why)


ROUTES: tuple[RouteInfo, ...] = (
    RouteInfo(
        "iv_bolus",
        "Intravenous bolus",
        RouteStatus.MODELLED,
        "The whole dose enters venous blood at once and mixes instantly.",
        ("A-0028",),
    ),
    RouteInfo(
        "iv_infusion",
        "Intravenous infusion (constant rate)",
        RouteStatus.MODELLED,
        "The dose enters venous blood at a constant rate over the stated duration.",
        ("A-0035",),
    ),
    RouteInfo(
        "oral",
        "Oral",
        RouteStatus.MODELLED,
        "Simplified: first-order absorption with F = Fa * Fg * Fh, not the multi-compartment "
        "gut model SPEC §7.3 asks for. Usable only when a drug model carries sourced ka, Fa "
        "and Fg; no drug does yet.",
        ("A-0024",),
    ),
    _blocked("sublingual", "Sublingual"),
    _blocked("buccal", "Buccal"),
    _blocked("rectal", "Rectal"),
    _blocked("intramuscular", "Intramuscular (deltoid, gluteal, vastus lateralis)", _SITE),
    _blocked("subcutaneous", "Subcutaneous", _SITE),
    _blocked("intradermal", "Intradermal", _SITE),
    _blocked("transdermal", "Transdermal"),
    _blocked("topical", "Topical"),
    _blocked("inhaled", "Inhaled"),
    _blocked("intranasal", "Intranasal"),
    _blocked("ophthalmic", "Ophthalmic"),
    _blocked("otic", "Otic"),
    _blocked("vaginal", "Vaginal"),
    _blocked("intrathecal", "Intrathecal"),
    _blocked("epidural", "Epidural"),
    _blocked("intra_articular", "Intra-articular", _SITE),
    _blocked("intravitreal", "Intravitreal", _SITE),
    _blocked("intraosseous", "Intraosseous"),
    _blocked("intraperitoneal", "Intraperitoneal"),
    _blocked("intratumoral", "Intratumoral", _SITE),
    _blocked("local_injection", "Local injection", _SITE),
)

_BY_ID = {r.id: r for r in ROUTES}


def route(route_id: str) -> RouteInfo:
    """Look a route up by id; an unknown id is an error, never a silent default."""
    try:
        return _BY_ID[route_id]
    except KeyError:
        raise KeyError(f"Unknown route {route_id!r}: not in the SPEC §7.3 registry.") from None


def availability(
    route_id: str, drug_routes: tuple[str, ...], drug_blocked: dict[str, str]
) -> tuple[bool, str]:
    """Whether a drug can be run by a route, and why not if it cannot.

    Both must hold: the engine models the route, and the drug model lists it. The drug's own
    reason wins when it gives one, because it is more specific.
    """
    info = route(route_id)
    if info.status is RouteStatus.NOT_MODELLED:
        return False, info.detail
    if route_id in drug_routes:
        return True, info.detail
    reason = drug_blocked.get(route_id)
    return False, reason or "This drug model has no sourced values for this route."
