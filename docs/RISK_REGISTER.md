# Risk register (ISO 14971 format)

Status: **DRAFT v0.1**, written by the engineering agent. Must be reviewed and owned by a
qualified Clinical Safety Officer (DCB0129) before any clinical use. Severity and probability
are qualitative placeholders for that review, not assessed values.

Scales (to be confirmed by the CSO): Severity S1 negligible … S5 catastrophic (death).
Probability P1 improbable … P5 frequent. "Pre" = before controls, "Post" = residual.

| ID | Hazard | Sequence of events → hazardous situation | Potential harm | Sev | Pre P | Controls (design items) | Verification | Post P |
|---|---|---|---|---|---|---|---|---|
| H-001 | Unit error | mg entered/stored as µg (or L/h vs mL/min) → 1000× wrong exposure shown → clinician trusts it | Overdose / underdose | S5 | P3 | Single registry, dimension-typed quantities, bare numbers rejected, no implicit conversions, units-boundary lint (DES-001/002) | `packages/units/tests`, `vp-lint-units` in CI | TBD |
| H-002 | Wrong value in knowledge base | Transcription error in a clearance value → every simulation with that drug is wrong | Wrong dose decision | S5 | P3 | Immutable versioned records, source locator mandatory, two-person rule for dosing-critical records in DB triggers, disputes reset verification (DES-010/014) | `packages/db/tests/test_db_integrity.py` | TBD |
| H-003 | Invented / unsourced number in code | Developer (human or AI) hard-codes a "typical" value → untraceable error | Wrong dose decision | S5 | P3 | No-literals lint in engine packages, UNSOURCED_PLACEHOLDER fails CI, coefficients stored as KB records (DES-011/012) | `vp-lint-literals`, `vp-placeholders` in CI, `tools/tests` | TBD |
| H-004 | Silent extrapolation | Model used outside validated population (e.g. neonate) → plausible-looking but invalid output | Wrong dose decision | S5 | P4 | DomainVerdict on every output; unknown gaps BLOCKED (Q5); extrapolated can never be grade A; Blocked results cannot be shown as estimates (DES-020/030) | `packages/core/tests` | TBD |
| H-005 | Hidden uncertainty | Single number shown without bounds → false confidence | Wrong dose decision | S4 | P3 | `Estimate` cannot exist without p05/p95, grade and reasons (DES-030) | `packages/core/tests` | TBD |
| H-006 | Arbitrary choice between conflicting sources | Two studies disagree, code picks one silently | Wrong dose decision | S4 | P3 | Resolver raises on ties; conflict resolution requires written appraisal (ARCHITECTURE §4.6, DES-015/016) | `packages/evidence/tests` | TBD |
| H-007 | Disputed value still used | Curator flags a value, simulations keep using an older version | Wrong dose decision | S4 | P2 | Disputed/deprecated latest version excludes the whole record from snapshots | `test_disputed_latest_version_excludes_record` | TBD |
| H-008 | Irreproducible result | Same inputs give different outputs later; incident cannot be investigated | Delayed detection of harm | S3 | P3 | Pinned KB snapshot, canonical snapshot hash, clean git tree required, seeded RNG (DES-041) | `packages/audit/tests` | TBD |
| H-009 | Audit trail tampered | Record of who changed what is altered after an incident | Loss of accountability | S3 | P2 | DB-computed hash chain, UPDATE/DELETE/TRUNCATE blocked, verify_chain(), INSERT-only app role (DES-040) | `test_tampering_detected` and related | TBD |
| H-010 | Patient data leak | PHI sent to an external service (e.g. LLM extraction) | Privacy harm, regulatory breach | S3 | P3 | No outbound network from runtime by default; ingestion LLM must be local or under DPA (SPEC §5); no PHI in repo (.gitignore, review) | To be added in Phase 6 | TBD |
| H-011 | Output read as a prescription | Clinician treats the prediction as a recommended dose | Wrong dose decision | S5 | P3 | No dose-recommendation endpoint; persistent "Decision support only" footer and research-use watermark (DES-060) | Playwright checks (P0-19, pending) | TBD |
| H-012 | Wrong patient context | Simulation run against the wrong patient or an old patient version | Wrong dose decision | S5 | P2 | Patient banner on every screen; patient version pinned in snapshot | Phase 1 | TBD |
| H-013 | Population mismatch | Value from adults applied to a child because population was left blank | Wrong dose decision | S5 | P3 | Records with empty population rejected; every stated population key must match (W-15) | `test_empty_population_rejected`, `test_population_must_match_exactly` | TBD |
| H-014 | Numerical solver error | Stiff ODE solved inaccurately or mass not conserved | Wrong exposure | S4 | P3 | Stiff solvers with explicit tolerances, mass balance checked on every solve, analytical-solution tests (SPEC §8.1, §10); refinement error estimate on every solve; exact propagation of sub-resolution segments (LSODA hang, VALIDATION.md N-8); CI hard timeout. Still needed: per-job worker timeout | Phase 1 | Partially verified: 47 PK tests incl. property tests vs exact solution |
