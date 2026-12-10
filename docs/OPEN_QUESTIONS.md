# Open questions

Per SPEC rule 6, these are not filled with defaults. Each lists what it blocks and my recommendation (a recommendation is not a decision).

| ID | Question | Blocks | My recommendation |
|---|---|---|---|
| Q1 | ~~Where does the code live?~~ **ANSWERED 2026-12-09: github.com/fede4menti-dev/virtualpatient (private).** CI provider still to confirm (GitHub Actions assumed). | | |
| Q2 | ~~Primary jurisdiction~~ **ANSWERED 2026-12-09: UK first.** | | Consequences: dm+d for medicines, SNOMED CT UK edition (via NHS TRUD), MHRA / UK MDR, UK GDPR, NHS clinical safety standards DCB0129/DCB0160 (exact requirements to confirm in P0-17) |
| Q3 | Who are the curators/verifiers? **DEFERRED 2026-12-09 (product owner: future).** Consequence: every KB record stays `unverified`, so every output is capped at grade C until verifiers exist. Workflow is still built and tested in Phase 0. | Clinical use, grades A/B | Revisit before Phase 1 validation report |
| Q4 | Conflict handling. **ANSWERED 2026-12-09**: resolution policy in ARCHITECTURE §4.6; trigger = confidence intervals do not overlap. Still open: fold threshold for sources that report no CI (stays a `PendingDecision` in code) | P0-10 (no-CI case only) | Decide with the first real conflicting data |
| Q5 | Severity policy. **ANSWERED and CONFIRMED 2026-12-10**: judgement applied at design time, frozen into versioned rule tables (`vp_core.DomainRuleTable`); anything unlisted is BLOCKED; no AI call at run time | DES-020, DES-031 | Done |
| Q6 | Reproducibility. **DECIDED 2026-12-10 (delegated to Claude)**: bit-identical on the same container image and CPU architecture; elsewhere every output within relative 1e-6 (the SPEC §8.1 mass-balance tolerance), checked by re-running stored snapshots | DES-041 | Done |
| Q7 | KB quality grade. **DECIDED 2026-12-10 (delegated)**: 3-axis ordinal scale (study design, population match, extraction precision), 1 to 4, worst axis wins (`vp_evidence.quality`) | P0-08 | Pharmacologist review of the axis definitions |
| Q8 | Measured values. **DECIDED 2026-12-10 (delegated)**: allowed as a labelled exception (`BoundsKind.MEASURED_EXACT`), always shown as "measured", never as a prediction | DES-030 | Done |
| Q9 | Distribution. **ANSWERED 2026-12-09/10: open source now (AGPL-3.0-only + CLA), possibly proprietary later.** Done: LICENSE, CLA.md (draft, needs legal review), CLA bot. Consequences: KB data kept separate from code with per-record licence; share-alike data stays share-alike even in a later proprietary version; SNOMED CT content NOT committed; DrugBank excluded; OSP Suite compare-only | | |
| Q10 | Acceptance. **DECIDED 2026-12-10 (delegated)**: ≥ 90% within 2-fold; 1.25x and 1.5x reported; CI fails on > 10% relative GMFE worsening per drug (`vp_validation.acceptance`) | P0-16, Phase 1 | Recheck against FDA/EMA guidance in P0-16 |
| Q11 | OK to include a minimal web shell + Evidence Library screen in Phase 0 (not explicit in SPEC §13)? | P0-19 | Yes: banner/footer/watermark should exist before any results screen |
| Q12 | Approve the stack deviations in ARCHITECTURE §12 (Celery, Keycloak, `packages/core`, Alembic, import-linter)? | P0-01, P0-14 | Approve |
| Q13 | R1 strict reading: equation coefficients (CKD-EPI 142, 0.9938...) stored as verified KB records, not in code (ARCHITECTURE §4.2). Agree? | P0-08, all Phase 1 equations | Agree; it is the only reading consistent with R1 |
