# Requirements (P0-02)

Extracted from `SPEC.md`. Each requirement has an ID, the SPEC section it comes from, the
phase that delivers it and its current status. Tests name the requirements they cover with a
`Covers:` line at the top of the file; `uv run vp-trace` builds `docs/TRACEABILITY.md` from
those lines, and CI fails if a test cites an unknown ID, if a requirement marked **Done** or
**Partial** has no test, or if the matrix is out of date.

Status: **Done** (built and tested for its current scope), **Partial** (some of it built and
tested; the gap is in the note), **Planned** (not started), **Process** (met by how we work,
checked by review rather than by a test).

<!-- vp-trace:requirements:start -->
| ID | Requirement | SPEC | Phase | Status | Note |
|---|---|---|---|---|---|
| REQ-001 | No invented numbers: every value used in a calculation comes from a knowledge-base record with source, units, population and variability | §0 rule 1, §6 | 0 | Done | No-literals lint in engine packages; coefficients are records |
| REQ-002 | A value that cannot be sourced is an `UNSOURCED_PLACEHOLDER` that fails CI | §0 rule 1 | 0 | Done | |
| REQ-003 | Every output carries an interval and a confidence grade; a bare number is never shown | §0 rule 2, §9 | 0 | Done | `Estimate` type |
| REQ-004 | Applicability domain: outside it the result is "Extrapolated: not validated" or blocked | §0 rule 3 | 0 | Done | Q5 rule tables; anything unlisted is blocked |
| REQ-005 | "Decision support only. Not a prescription." always visible; the app never says "give this dose" | §0 rule 5, §11.1 | 0 | Done | |
| REQ-006 | "Research use only" watermark until certified | §12 | 0 | Done | |
| REQ-010 | Units on every quantity; raw floats banned at module boundaries; no silent conversions | §2, §14 | 0 | Done | |
| REQ-011 | Stiff solvers with explicit tolerances | §2 | 1 | Done | |
| REQ-012 | Mass balance holds at every output time (relative tolerance 1e-6), checked by a property test over random regimens | §8.1 | 1 | Partial | Compartment engine done; whole-body PBPK not yet |
| REQ-013 | Solver agrees with analytical one- and two-compartment solutions | §10 | 1 | Done | |
| REQ-014 | Every simulation stores a reproducibility snapshot; a re-run gives identical output | §3 | 0 | Partial | Doctor-screen results carry a snapshot and re-run identically (A-0037); saved runs store request, result and snapshot, and a replay endpoint re-runs and compares (REQ-096). Other result types not yet stored |
| REQ-020 | Knowledge-base parameter records with source, locator, population, distribution, versioning | §6 | 0 | Done | |
| REQ-021 | Two-person verification for dosing-critical records; AI cannot be one of the two | §6 | 0 | Done | Enforced in the database (M-14) |
| REQ-022 | Engine parameters resolve to verified records, otherwise the run is downgraded or blocked | §6 | 0 | Done | Unverified caps the grade at C |
| REQ-023 | Automatic checks: unit consistency, plausibility, cross-source agreement, source quality | §6, Q4, Q7 | 0 | Done | |
| REQ-024 | AI-assisted extraction is a draft for people to verify, never auto-published | §6 | 0 | Done | Drafts import as unverified |
| REQ-025 | "Show evidence": every parameter links to its source and the exact table or figure | §6, §11.1 | 0 | Done | |
| REQ-026 | Each source's licence is recorded and checked before use | §6 | 0 | Partial | Licence register done; per-article review pending |
| REQ-027 | Immutable, tamper-evident audit log | §3, §12 | 0 | Done | Writes from the API not yet audited |
| REQ-030 | Patient inputs as in SPEC §4.1, missing values imputed only visibly | §4.1 | 1 | Planned | |
| REQ-031 | Derived physiology with equation, source and validity range shown | §4.2 | 1 | Partial | BSA, LBM, eGFR, QTc; reference adult organ volumes and flows (30 to 100 y, sourced drafts); scaling to the individual pending |
| REQ-032 | The patient becomes a distribution: unknowns sampled from population variability | §4.3 | 2 | Partial | Monte Carlo engine done; population records pending |
| REQ-033 | Time-varying patient state | §4.4 | 3 | Planned | |
| REQ-034 | Pharmacogenomic phenotypes from current CPIC tables | §4.1 | 2 | Partial | CYP2D6 only; other genes pending |
| REQ-040 | Whole-body PBPK engine (perfusion-limited, eliminating organs, IV and oral) | §8.1 | 1 | Partial | Whole-body assembly with liver and kidney elimination, IV and first-order oral, runs on the sourced reference adult; first sourced drug model (midazolam IV, draft records) drives the doctor screen; expert tab keeps user-typed values (grade D); segmented GI, permeability-limited tissues and Kp prediction pending |
| REQ-041 | PopPK / Bayesian TDM | §8.2 | 7 | Partial | MAP estimation with combined assay error, Laplace interval and SIR posterior sampling, checked against exact integration; doctor screen takes measured levels and shows before/after ranges and curves. Only liver intrinsic clearance is updated (A-0030); below-LLOQ levels, full MCMC and a TDM validation set are pending |
| REQ-042 | DDI: reversible, time-dependent and induction mechanisms; static model as cross-check | §8.3 | 2 | Partial | Mechanisms, static model, enzyme turnover coupled to the whole-body model (time-varying CL_int), expert Interactions screen with paired Monte Carlo ratios; transporters, gut wall, PD interactions and clinical DDI validation pending |
| REQ-043 | Transporter DDIs | §8.3 | 2 | Planned | |
| REQ-044 | PD: Emax, effect compartment, indirect response | §8.4 | 5 | Partial | Library (sigmoid Emax, exact effect compartment, indirect response I to IV) tested against closed forms, wired to the Monte Carlo by POST /api/v1/demo/pd and shown on the Effect (expert) tab; still no SOURCED drug PD model, so every result there is grade D on the reader's own numbers |
| REQ-045 | Immune and hypersensitivity risk | §8.5 | 5 | Partial | HLA check for carbamazepine and oxcarbazepine from CPIC 2017 tables, word for word (A-0041); abacavir and allopurinol pending their tables; no cross-reactivity, immunogenicity or cytokine-release model |
| REQ-046 | Safety and toxicity engine | §8.6 | 5 | Planned | |
| REQ-047 | Routes of administration, each validated separately | §7.3 | 4 | Partial | Registry of all 24 routes; IV bolus and IV infusion modelled; oral simplified and blocked per drug; 21 routes blocked; none validated (A-0035, A-0036) |
| REQ-048 | Biologics (TMDD, FcRn) | §7.1 | 8 | Partial | TMDD full and QSS structure with tests (A-0039); drug-class registry (A-0040); no FcRn, no biologic drug model, nothing runnable for a patient |
| REQ-050 | Monte Carlo (at least 1,000 runs by default) with 5th to 95th percentile bands | §9 | 2 | Done | |
| REQ-051 | Global sensitivity (Sobol) showing what drives the uncertainty, in the UI | §9 | 2 | Done | |
| REQ-052 | Confidence grade A to D computed by rules | §9 | 0 | Done | |
| REQ-060 | Validation: fold error, GMFE, pass/fail against acceptance criteria | §1, §10 | 1 | Partial | Metrics done; clinical datasets pending |
| REQ-061 | CI fails on GMFE regression beyond the threshold | §10, Q10 | 1 | Partial | Check implemented; no validated drugs yet |
| REQ-062 | Probe-drug validation (midazolam, caffeine, ...) | §10 | 1 | Partial | Midazolam IV clearance consistency check (fold 1.02, VALIDATION.md 2.1), not a validation; digitised concentration-time data still needed |
| REQ-070 | Document ingestion with clinician review | §5 | 6 | Partial | FHIR R4 bundle, CSV labs and text-based lab report PDFs (page image and box per value, A-0043) with source locations, unit checks, staleness, conflicts and accept/edit/reject review (A-0038); no OCR/DOCX/CDA; review log returned but not stored in demo mode |
| REQ-071 | Report export (PDF/HTML) with patient, regimen, results, uncertainty, grade, citations and snapshot ID | §11.3 | 7 | Partial | Doctor-screen HTML report (offline, no scripts; print to PDF from the browser); no native PDF yet; not stored server-side |
| REQ-072 | What-if: clone a scenario, change one thing, compare side by side or overlaid | §11.3 | 7 | Partial | Doctor screen: keep A, change inputs, run B; changes, ranges and both charts on one scale; no dose optimiser yet |
| REQ-080 | Units on every number, confidence badge, uncertainty band on every chart | §11.1 | 1 | Partial | Demo pages |
| REQ-081 | Patient safety banner on every screen | §11.1 | 0 | Partial | Placeholder until patients exist |
| REQ-082 | WCAG 2.2 AA; colour only for meaning | §11.1 | 0 | Done | axe checks in light and dark |
| REQ-083 | Light and dark mode | §11.1 | 0 | Done | |
| REQ-084 | Evidence Library with search, verification status and verify/dispute workflow | §11.3 | 0 | Done | |
| REQ-085 | Regimen Builder with live interaction pre-check | §11.3 | 1 | Partial | Static DDI pre-check demo only |
| REQ-086 | Simulation results workspace (concentration plots with bands, sensitivity) | §11.3 | 1 | Partial | Simulate page: doctor screen (headline ranges, check against real patients, full working with sources, body map of organ levels with a time slider and each organ's curve), whole-body expert tab, simple model tab. Effect, safety, interaction matrix and sensitivity panels on the doctor screen still to come |
| REQ-090 | Roles and permissions (clinician, pharmacist, curator, verifier, admin) with SSO (OIDC) | §12 | 0 | Done | |
| REQ-091 | Patient data can stay inside the hospital network | §2, §12 | 0 | Done | Internal network for database and API |
| REQ-092 | Encryption in transit and at rest, retention, de-identified research mode | §12 | 9 | Planned | Deployment hardening |
| REQ-093 | Risk register kept up to date with each feature | §12 | 0 | Process | Checked by review, not by a test |
| REQ-094 | Hosted review demo: one opt-in container (VP_HOSTED_DEMO=1) on a private host, made-up and draft data only, with an on-screen "no real patient data" banner; never a clinical deployment | §12 (W-55) | 0 | Partial | Private Hugging Face Space (W-55, H-022); access control is the host's; republished automatically after every green CI run on the working branch (W-60) |
| REQ-095 | Design system: the user's UI rules (17 polish, 9 UX) applied to every page, with an automated check wherever a rule is checkable | User request 2026-12-13 (W-56) | 0 | Done | docs/DESIGN_SYSTEM.md section 4; judgement rules reviewed by eye |
| REQ-096 | Saved patients and runs: a local reference label (no direct identifiers), versioned immutable inputs with a change note, saved runs with replay, every write audited with ids and hashes only; database deployments behind login only, never in the hosted demo | §3, §11.3, §12 (W-57) | 1 | Done | Saved patients on Patients and Home, "Save this run" on the doctor screen, re-run check per saved run. Encryption at rest and retention are REQ-092 |
| REQ-097 | Multi-drug regimens: up to 4 other medicines and up to 4 enzymes simulated together with the victim drug, each medicine also alone, with an interaction matrix and a timeline of every dose | §8.3 ("N drugs work naturally"), §11.3 (Regimen Builder timeline, interaction matrix) | 2 | Partial | Expert Interactions screen; the other medicines are typed (no checked model), the victim is IV only, the other medicines do not affect each other (A-0042) |
| REQ-098 | UI overhaul design system: one token source (colour, type, spacing, radius, motion), every listed text/background pair at WCAG 2.2 AA in light and dark (checked in CI), and a lint that rejects literal colours, sizes, spacing and radii in components | UI overhaul brief §3 (2026-12-14) | 0 | Partial | apps/web/src/design/tokens.json; `vp-tokens --check` and `vp-lint-web-tokens` in CI. Storybook component library (brief §4) with axe in light/dark/compact, interaction tests and screenshot comparison over every story (`pnpm e2e-storybook`, in CI). Shell and screens follow (brief §5 to §8) |
| REQ-099 | Medication display rules (ISMP): leading zero, no trailing zero, a space between number and unit, thousands separators, mcg not µg, units not U or IU, superscript powers, both forms for weight-based doses, Tall Man lettering for look-alike names | UI overhaul brief §6.3 (2026-12-14) | 0 | Partial | apps/web/src/ui/format.ts; e2e/format.spec.ts. Tall Man list holds only the brief's example pair until a sourced list is added (W-63) |
| REQ-100 | App shell: 44 px top bar with breadcrumbs, search and settings; sticky patient banner; menu that collapses to an icon rail; resizable context panel; footer with the decision-support notice and save status; command palette (Ctrl or Cmd+K); keyboard shortcuts with a "?" list; layout remembered per browser | UI overhaul brief §5 (2026-12-14) | 0 | Partial | apps/web/src/components/Layout.tsx, src/shell; e2e/app-shell.spec.ts. Pages fill the banner, context panel and save status as each screen is redone (step 5) |
| REQ-101 | Population-PK (compartmental) drugs: one- and two-compartment plasma models built from published parameters with their covariate scaling, between-subject variability, the covariate ranges of the source population and the published exposure targets; plasma only, no tissue levels | SPEC §7 (a model the sources can actually support), §11.3 | 1 | Done | `vp_pk.compartmental` (checked against the textbook closed forms), `vp_drug.population` and `vp_drug.poppk_specs`. One shipped model: vancomycin from Wei et al. (2022), records in `kb/drafts/poppk_vancomycin.json`, served by `vp_api.poppk` and shown on the Simulate screen's "Published model" tab. Checked against the pharmacist's own sum (AUC over a day = the day's dose / clearance) and against the paper's own finding that a standard regimen underdoses this population. Every other drug family that was read is listed with the reason it was left out (A-0045, A-0046, H-028 to H-031) |
| REQ-102 | Every input screen shows, beside the box, what a usual value is for a healthy adult, what range of patients the model behind the screen was built from, and where each range came from; the two are never merged, and a field with no sourced range shows none | SPEC rules 2 and 3, UI brief §6 (never hide safety information) | 1 | Done | `vp_api.ranges` serves them from `kb/drafts/reference_intervals.json` and the physiology bundle; the web `NumberField` shows them under each input |
| REQ-103 | A saved or printed report writes every number and unit exactly as the screen does, carries the same safety text, and says when it was written | SPEC §11.3, §12, ISMP display rules | 1 | Done | `vp_reporting.display` is the one Python formatter; `packages/reporting/tests/display_cases.json` holds the cases it and the screen must agree on |
| REQ-104 | A typed number that no measurement could produce is refused in the words the screen uses, naming the field and the range it accepts, before any simulation runs, and the engine never answers a screen with a bare server error | SPEC §14 (no silent clamping), docs/FAULT_LIST.md F-041, F-042 | 1 | Done | `vp_api.ranges.ACCEPTED` is the one table of input bounds, read by both the form and `vp_api.clinician._plausible` |
| REQ-105 | Every refusal the server sends a screen is a sentence in the screen's own units and labels: no Python repr, library name, type tag or documentation URL, and no fraction quoted for a field the screen labels in percent | SPEC §11 (decision support a clinician can act on), docs/FAULT_LIST.md F-058, F-059 | 1 | Done | `vp_api.messages.plain` at every engine error site and on FastAPI's own validation handler |
| REQ-106 | Anything a person reads: a printed report and an on-screen result spell every assumption, domain flag and grade reason out in words, with the project's own code in brackets at most; no machine code leads a sentence, and no internal ticket number or repository path appears | SPEC §11.3 (decision support a clinician can act on), docs/FAULT_LIST.md F-055 | 1 | Done | `vp-assumptions` generates the text for both renderers from docs/MODEL_ASSUMPTIONS.md and `--check` fails CI when they disagree |
<!-- vp-trace:requirements:end -->
