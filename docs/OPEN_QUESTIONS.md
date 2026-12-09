# Open questions

Per SPEC rule 6, these are not filled with defaults. Each lists what it blocks and my recommendation (a recommendation is not a decision).

| ID | Question | Blocks | My recommendation |
|---|---|---|---|
| Q1 | Where does the code live? This cloud container is ephemeral and no GitHub repo is attached. Which repo should I push to, and is GitHub Actions OK for CI? | P0-01, P0-03, keeping any work | Create a private GitHub repo and attach it to the session |
| Q2 | ~~Primary jurisdiction~~ **ANSWERED 2026-12-09: UK first.** | | Consequences: dm+d for medicines, SNOMED CT UK edition (via NHS TRUD), MHRA / UK MDR, UK GDPR, NHS clinical safety standards DCB0129/DCB0160 (exact requirements to confirm in P0-17) |
| Q3 | Who are the curators/verifiers? Two-person verification needs at least two people with pharmacology competence | All KB content from Phase 1 on | Identify them now; until then every record stays `unverified` and outputs grade ≤ C |
| Q4 | Conflict handling. **PARTLY ANSWERED 2026-12-09**: resolve conflicts by weighing methodology and limitations, pick the strongest, best-supported and most coherent source. See ARCHITECTURE §4.6. Still open: what counts as a conflict (trigger) | P0-10 | Trigger = confidence intervals do not overlap, plus a fold threshold only where no CI is reported |
| Q5 | Severity policy: which domain gaps → "Extrapolated" vs "Blocked"? Is grade D shown behind a warning or blocked (SPEC allows both)? | DES-020, DES-031 | Default BLOCK; allow "show behind warning" only per-model with documented justification |
| Q6 | "Re-running a snapshot gives identical output": bit-identical everywhere, or bit-identical on same image + CPU arch and within tolerance elsewhere? | DES-041 | The latter; true cross-hardware bit-identity is impractical with BLAS/libm |
| Q7 | `quality_grade` scale for KB records: GRADE, a custom scale, something else? | P0-08 | Small custom ordinal scale (study design × population match × extraction precision), defined with a pharmacologist |
| Q8 | For trivially derived values from measured inputs (e.g. BMI), are bounds from measurement uncertainty required, or is "measured, no model uncertainty" acceptable as a labelled exception to rule 2? | DES-030 | Allow the labelled exception, still show it explicitly |
| Q9 | Project licence and distribution model (proprietary, open source, internal only)? | OSP Suite integration (GPL), share-alike data (e.g. ChEMBL, PharmGKB are CC BY-SA as far as I know, to be confirmed), SNOMED affiliate licence, DrugBank | Decide before ingesting any share-alike data |
| Q10 | Acceptance thresholds: 2-fold for ≥ 80% or ≥ 90% of drugs? GMFE regression threshold that fails CI? | P0-16, Phase 1 validation | Set after P0-16 reviews current guidance |
| Q11 | OK to include a minimal web shell + Evidence Library screen in Phase 0 (not explicit in SPEC §13)? | P0-19 | Yes: banner/footer/watermark should exist before any results screen |
| Q12 | Approve the stack deviations in ARCHITECTURE §12 (Celery, Keycloak, `packages/core`, Alembic, import-linter)? | P0-01, P0-14 | Approve |
| Q13 | R1 strict reading: equation coefficients (CKD-EPI 142, 0.9938...) stored as verified KB records, not in code (ARCHITECTURE §4.2). Agree? | P0-08, all Phase 1 equations | Agree; it is the only reading consistent with R1 |
