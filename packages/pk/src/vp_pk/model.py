"""Linear compartmental PK model definitions (Phase 1 groundwork).

A model is a set of named compartments with volumes, linear clearances out of the body,
symmetric intercompartmental flows, and first-order absorption depots. Every parameter is a
unit-checked quantity. This is the numerical core that the PBPK engine (SPEC §8.1) will be
assembled from; PBPK tissues are compartments, organ blood flows are flows.

No parameter values live here: they come from the Evidence KB (or, in tests, arbitrary
numbers chosen only to exercise the maths).
"""

from typing import Self

import pint
from pydantic import BaseModel, ConfigDict, Field, model_validator

from vp_units import Dimension
from vp_units.registry import check_quantity

NAME = r"^[a-z][a-z0-9_]*$"


def _positive(q: pint.Quantity, dim: Dimension, what: str) -> pint.Quantity:
    q = check_quantity(q, dim)
    if q.magnitude <= 0:
        raise ValueError(f"{what} must be > 0, got {q}")
    return q


def _non_negative(q: pint.Quantity, dim: Dimension, what: str) -> pint.Quantity:
    q = check_quantity(q, dim)
    if q.magnitude < 0:
        raise ValueError(f"{what} must be >= 0, got {q}")
    return q


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", arbitrary_types_allowed=True)


class Compartment(_Frozen):
    name: str = Field(pattern=NAME)
    volume: pint.Quantity

    @model_validator(mode="after")
    def _check(self) -> Self:
        _positive(self.volume, Dimension.VOLUME, f"volume of {self.name}")
        return self


class Elimination(_Frozen):
    """Linear clearance out of the body from ``compartment`` (CL · C)."""

    compartment: str = Field(pattern=NAME)
    clearance: pint.Quantity

    @model_validator(mode="after")
    def _check(self) -> Self:
        _non_negative(self.clearance, Dimension.VOLUMETRIC_FLOW, "clearance")
        return self


class Exchange(_Frozen):
    """Symmetric intercompartmental clearance Q between two compartments: Q · (C_a - C_b)."""

    a: str = Field(pattern=NAME)
    b: str = Field(pattern=NAME)
    flow: pint.Quantity

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.a == self.b:
            raise ValueError("an exchange needs two different compartments")
        _non_negative(self.flow, Dimension.VOLUMETRIC_FLOW, "intercompartmental flow")
        return self


class Flow(_Frozen):
    """Directional linear transfer out of ``source``: rate = clearance · C_source / partition.

    ``target`` None means out of the body (counted as eliminated). ``partition`` (default 1)
    divides the source concentration. In a perfusion-limited PBPK model a tissue drains to
    blood with clearance Q_T and partition Kp_T / B:P, and hepatic metabolism leaves the liver
    with clearance CL_int · fu and partition Kp_liver (SPEC §8.1).
    """

    source: str = Field(pattern=NAME)
    target: str | None = Field(default=None, pattern=NAME)
    clearance: pint.Quantity
    partition: pint.Quantity | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.target == self.source:
            raise ValueError(f"a flow cannot return to its source {self.source!r}")
        _non_negative(self.clearance, Dimension.VOLUMETRIC_FLOW, "flow clearance")
        if self.partition is not None:
            _positive(self.partition, Dimension.DIMENSIONLESS, f"partition of {self.source}")
        return self

    def partition_value(self) -> float:  # units-ok: dimensionless divisor for the engine
        if self.partition is None:
            return 1.0
        return float(self.partition.to("dimensionless").magnitude)


class Depot(_Frozen):
    """First-order absorption site feeding ``target`` with rate constant ka.

    ``availability`` (default 1) is the fraction of absorbed drug that reaches ``target``
    intact; the rest is eliminated at the absorption site as it passes (for the gut wall this
    is F_g in F = F_a · F_g · F_h, SPEC §7.3). Absorbed drug therefore leaves the depot at
    ka · A, of which ka · availability · A enters ``target``.
    """

    name: str = Field(pattern=NAME)
    target: str = Field(pattern=NAME)
    ka: pint.Quantity
    availability: pint.Quantity | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        _positive(self.ka, Dimension.RATE, f"ka of depot {self.name}")
        if self.availability is not None:
            f = check_quantity(self.availability, Dimension.DIMENSIONLESS).to("dimensionless")
            if not 0 <= f.magnitude <= 1:
                raise ValueError(f"availability of depot {self.name} must be within [0, 1]")
        return self

    def availability_value(self) -> float:  # units-ok: dimensionless fraction for the engine
        if self.availability is None:
            return 1.0
        return float(self.availability.to("dimensionless").magnitude)


class LinearPKModel(_Frozen):
    compartments: tuple[Compartment, ...] = Field(min_length=1)
    eliminations: tuple[Elimination, ...] = ()
    exchanges: tuple[Exchange, ...] = ()
    flows: tuple[Flow, ...] = ()
    depots: tuple[Depot, ...] = ()

    @model_validator(mode="after")
    def _references(self) -> Self:
        comp = [c.name for c in self.compartments]
        dep = [d.name for d in self.depots]
        if len(set(comp)) != len(comp) or len(set(dep)) != len(dep):
            raise ValueError("compartment and depot names must be unique")
        if set(comp) & set(dep):
            raise ValueError("a depot cannot share a name with a compartment")
        known = set(comp)
        for e in self.eliminations:
            if e.compartment not in known:
                raise ValueError(f"elimination from unknown compartment {e.compartment!r}")
        for x in self.exchanges:
            if x.a not in known or x.b not in known:
                raise ValueError(f"exchange between unknown compartments {x.a!r}, {x.b!r}")
        for f in self.flows:
            if f.source not in known:
                raise ValueError(f"flow from unknown compartment {f.source!r}")
            if f.target is not None and f.target not in known:
                raise ValueError(f"flow into unknown compartment {f.target!r}")
        for d in self.depots:
            if d.target not in known:
                raise ValueError(f"depot {d.name!r} targets unknown compartment {d.target!r}")
        return self

    @property
    def compartment_names(self) -> tuple[str, ...]:
        return tuple(c.name for c in self.compartments)

    @property
    def depot_names(self) -> tuple[str, ...]:
        return tuple(d.name for d in self.depots)
