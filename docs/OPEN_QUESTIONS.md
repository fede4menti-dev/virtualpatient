# Open questions

Per SPEC rule 6, these are not filled with defaults. Each lists what it blocks and my recommendation (a recommendation is not a decision).

| ID | Question | Blocks | My recommendation |
|---|---|---|---|
| Q1 | ~~Where does the code live?~~ **ANSWERED 2026-12-09: github.com/fede4menti-dev/virtualpatient (private).** CI provider still to confirm (GitHub Actions assumed). | | |
| Q2 | ~~Primary jurisdiction~~ **ANSWERED 2026-12-09: UK first.** | | Consequences: dm+d for medicines, SNOMED CT UK edition (via NHS TRUD), MHRA / UK MDR, UK GDPR, NHS clinical safety standards DCB0129/DCB0160 (exact requirements to confirm in P0-17) |
| Q3 | Who are the curators/verifiers? **DEFERRED 2026-12-09 (product owner: future).** Consequence: every KB record stays `unverified`, so every output is capped at grade C until verifiers exist. Workflow is still built and tested in Phase 0. | Clinical use, grades A/B | Revisit before Phase 1 validation report |
| Q4 | Conflict handling. **ANSWERED 2026-12-09**: resolution policy in ARCHITECTURE §4.6; trigger = confidence intervals do not overlap. Still open: fold threshold for sources that report no CI (stays a `PendingDecision` in code) | P0-10 (no-CI case only) | Decide with the first real conflicting data |
| Q5 | Severity policy. **ANSWERED 2026-12-09, PROVISIONAL**: product owner wants AI judgement, and "if in doubt, BLOCKED". Implemented as: Claude drafts a per-model severity table at design time using judgement; the table is fixed, versioned, deterministic code; any gap not listed in the table = BLOCKED. No AI call at simulation time. Awaiting confirmation of this interpretation | DES-020, DES-031 | Confirm |
| Q6 | "Re-running a snapshot gives identical output": bit-identical everywhere, or bit-identical on same image + CPU arch and within tolerance elsewhere? | DES-041 | The latter; true cross-hardware bit-identity is impractical with BLAS/libm |
| Q7 | `quality_grade` scale for KB records: GRADE, a custom scale, something else? | P0-08 | Small custom ordinal scale (study design × population match × extraction precision), defined with a pharmacologist |
| Q8 | For trivially derived values from measured inputs (e.g. BMI), are bounds from measurement uncertainty required, or is "measured, no model uncertainty" acceptable as a labelled exception to rule 2? | DES-030 | Allow the labelled exception, still show it explicitly |
| Q9 | Distribution. **ANSWERED 2026-12-09: open source now, possibly proprietary later.** Still open: which licence (AGPL-3.0 + CLA vs Apache-2.0). Consequences: KB data kept separate from code with per-record licence; share-alike data stays share-alike even in a later proprietary version; SNOMED CT and dm+d content NOT committed to the repo (users bring their own licence/TRUD download); DrugBank excluded; OSP Suite compare-only | LICENSE file, CLA, contributor policy | AGPL-3.0 + CLA |
| Q10 | Acceptance thresholds: 2-fold for ≥ 80% or ≥ 90% of drugs? GMFE regression threshold that fails CI? | P0-16, Phase 1 validation | Set after P0-16 reviews current guidance |
| Q11 | OK to include a minimal web shell + Evidence Library screen in Phase 0 (not explicit in SPEC §13)? | P0-19 | Yes: banner/footer/watermark should exist before any results screen |
| Q12 | Approve the stack deviations in ARCHITECTURE §12 (Celery, Keycloak, `packages/core`, Alembic, import-linter)? | P0-01, P0-14 | Approve |
| Q13 | R1 strict reading: equation coefficients (CKD-EPI 142, 0.9938...) stored as verified KB records, not in code (ARCHITECTURE §4.2). Agree? | P0-08, all Phase 1 equations | Agree; it is the only reading consistent with R1 |
