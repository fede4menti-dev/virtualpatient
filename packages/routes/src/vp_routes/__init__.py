"""Absorption models per route of administration.

Architecture layer L3 (see docs/ARCHITECTURE.md §2.1)."""

from vp_routes.registry import ROUTES, RouteInfo, RouteStatus, availability, route

__all__ = ["ROUTES", "RouteInfo", "RouteStatus", "availability", "route"]
