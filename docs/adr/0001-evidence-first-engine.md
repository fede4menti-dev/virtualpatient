# ADR-0001: Every engine number comes from the Evidence KB, enforced by tooling

- Status: accepted (Phase 0)
- Date: 2026-12-09
- Spec: §0 rule 1, §6

## Context
SPEC rule 1 forbids hard-coded physiological, pharmacological or clinical values. Code review alone cannot hold that line across thousands of lines and many sessions.

## Decision
- Engine packages (`patient`, `drug`, `routes`, `pk`, `pd`, `immune`, `ddi`, `safety`, `uncertainty`, `validation`) may contain only the literals 0 and 1. Anything else needs a `# literal-ok: <reason>` comment, which is for numerical-method constants only (tolerances, plot resolution), never clinical values. Enforced by `vp-lint-literals` in CI.
- A value that cannot yet be sourced is written as `UNSOURCED_PLACEHOLDER(...)` or `PendingDecision(...)`. `vp-placeholders --check` fails CI while any remain in engine code.
- Engine functions take every constant as a parameter. The caller resolves it from a pinned KB snapshot via `EvidenceResolver`, which records provenance for the reproducibility snapshot.
- Verification status is derived in SQL from append-only verification events (migrations 0001 and 0005), so application code cannot mark a record verified.

## Consequences
- Slower to write: each equation needs its inputs as KB records first.
- A reviewer can audit every number from the run's snapshot back to a source.
- Guideline defaults (for example ICH M12's static-model defaults) also become KB records citing the guideline section, not constants.
