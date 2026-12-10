# ADR-0003: Add `packages/core` for shared result and provenance types

- Status: accepted
- Date: 2026-12-09
- Spec: §3 (module list), §9 (confidence)

## Context
`Estimate` (value + interval + grade + provenance), `Grade`, `DomainVerdict` and `PendingDecision` are used by every engine package. Defining them in `uncertainty` or `pk` would create import cycles.

## Decision
A new lowest-layer package `vp_core`, depending only on `vp_units`. The import-linter layer contract places it under every engine package.

## Consequences
- One module that SPEC §3 does not list.
- `Estimate` has no bare-value constructor, so the type system enforces rule 2 (no number without an interval, a grade and a source).
