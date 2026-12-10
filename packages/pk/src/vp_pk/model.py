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


class Depot(_Frozen):
    """First-order absorption site feeding ``target`` with rate constant ka."""

    name: str = Field(pattern=NAME)
    target: str = Field(pattern=NAME)
    ka: pint.Quantity

    @model_validator(mode="after")
    def _check(self) -> Self:
        _positive(self.ka, Dimension.RATE, f"ka of depot {self.name}")
        return self


class LinearPKModel(_Frozen):
    compartments: tuple[Compartment, ...] = Field(min_length=1)
    eliminations: tuple[Elimination, ...] = ()
    exchanges: tuple[Exchange, ...] = ()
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
