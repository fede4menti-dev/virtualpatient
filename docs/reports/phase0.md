# Phase 0 report: Foundations

- Date: 2026-12-10
- Branch: `claude/phase0-foundations` (not merged to `main`; awaiting your review per SPEC §13)
- Status: **complete with listed gaps**. Ready for review before Phase 1 is formally started.

## 1. What was built

| Area | What exists | Where |
|---|---|---|
| Repo and CI | uv workspace (Python 3.12), pnpm web app, GitHub Actions: ruff, mypy strict, layer contract, rule guards, tests with Postgres 16, web build and Playwright | `pyproject.toml`, `.github/workflows/ci.yml`, `tools/check_all.sh` |
| Rule 1 guards | No-literals lint, `UNSOURCED_PLACEHOLDER` / `PendingDecision` gate, units-boundary lint | `tools/src/vp_tools/` |
| Units | One pint registry, dimension-typed quantities, bare floats rejected at boundaries | `packages/units` |
| Core types | `Estimate` (always an interval, a grade and provenance), Q5 domain rule tables, rule-based grade ceiling | `packages/core` |
| Evidence KB | Postgres schema, immutable versioned records, licences, sources, snapshots; status derived from verification events; two-person rule for AI-drafted dosing-critical values; draft importer; quality grade (Q7) | `packages/db`, `packages/evidence` |
| Audit | Hash-chained, insert-only audit log; reproducibility snapshot with canonical hash | `packages/audit` |
| Auth | Keycloak realm (5 roles), OIDC code + PKCE in the browser, JWT + RBAC in the API | `deploy/keycloak`, `apps/api/src/vp_api/auth.py`, `apps/web/src/auth` |
| API | Health, identity, evidence catalogue + verify / dispute / resolve / deprecate, demo endpoints | `apps/api` |
| Web | Shell (research-use bar, patient banner, safety footer, light/dark), Evidence Library with the verification workflow; demo Simulate, Patients (CYP2D6) and Regimens (DDI pre-check) pages | `apps/web` |
| Dev stack | One command: Postgres, Keycloak, migrations + draft import, API, web; database and API on an internal network | `docker-compose.dev.yml`, `tools/dev-up.sh` |
| Process docs | Requirements (51) + generated traceability matrix, risk register (17 hazards), regulatory position, model assumptions, data sources, ADRs 0001 to 0005, validation benchmarks | `docs/` |

Built ahead of Phase 1 review (W-22), with tests: a linear PK engine checked against closed forms, NCA (AUC), GMFE and the acceptance check, Monte Carlo with percentile bands, Sobol sensitivity, the reversible / time-dependent / induction DDI mechanisms and the M12 static model, CYP2D6 phenotype from CPIC tables, and patient equations (BSA, LBM, eGFR, QTc) as KB records.

## 2. Test results

| Suite | Result |
|---|---|
| Python, full gate with the database tests (`tools/check_all.sh`, `VP_REQUIRE_DB=1`) | **432 passed**, 0 failed, 0 skipped; mypy clean on 83 files; layers kept; all guards OK |
| Web, Playwright incl. axe WCAG 2.2 AA in light and dark | **72 passed**, 0 failed |
| Numerical campaign (2026-12-10) | about 21,800 solves vs exact solutions: 0 hangs, 0 crashes, 0 silent wrong answers; mass balance error at most 6.6e-11 (limit 1e-6) |
| Live stack (Docker) | Login per role, evidence from the database, two-person rule checked live (alice + bob), clinician sees no verify controls, API has no route to the internet |
| Traceability | 24 requirements Done, 13 Partial, 13 Planned, 1 Process; every Done/Partial requirement has at least one test |

## 3. Validation report

- **Numerical verification:** done for the linear engine (VALIDATION.md §1).
- **Clinical validation:** not started. It needs the probe-drug studies (Phase 1) and verified KB records (Q3).
- **Benchmarks (P0-16):** ICH M12 was read from the primary text; its static model and thresholds are recorded with page numbers (VALIDATION.md §4.1). The existing static-model code matched the guideline. Guest 2011 and the EMA PBPK guideline could not be read here; both are flagged, and nothing depends on them yet.

## 4. Demo note

Quick look, without login or a database:

```bash
cd ~/Documents/GitHub/virtualpatient && uv run vp-api-demo
```
```bash
cd ~/Documents/GitHub/virtualpatient/apps/web && npx pnpm@10.28.0 dev --open
```

Full stack with login (needs Docker Desktop):

```bash
cd ~/Documents/GitHub/virtualpatient && bash tools/dev-up.sh
```

Then open http://localhost:8081. The script prints the test logins. Try:
1. Log in as `carol` (clinician): she can search the Evidence Library but has no verify buttons.
2. Log in as `bob` (verifier) and verify a CYP2D6 record: it reads "1 of 2 people".
3. Log in as `alice` and verify the same record: it becomes Verified.

## 5. Gaps and risks carried into Phase 1

| Item | Effect | Plan |
|---|---|---|
| No verifiers (Q3) | Every result capped at grade C | Your call; workflow is ready |
| Guest 2011 limits not read | DDI validation reports fold error only | PDF from a library login |
| No Redis / worker yet | Monte Carlo runs inside the API request | Add with the first long job (ADR-0002), with per-job time limits |
| Production start-up check (H-017) | A dev setting could reach a clinical install | Refuse to start with demo mode or dev clients in a clinical profile |
| Whole-body PBPK not built | Only the linear compartment engine exists | First Phase 1 task |
| Data-source licences (P0-15) | Some primary licence texts unread | Read before importing each source |
| Q4 no-interval conflict rule | Raises a pending decision when sources give no CI | Decide on the first real case |
| SOUP list (IEC 62304) | Not generated | Generate from the lock files in Phase 1 |

## 6. Decisions needed from you

1. Approve Phase 0 and the start of Phase 1 (SPEC §13 asks for review between phases).
2. Make the repository private.
3. Q11 to Q13: stack deviations, web shell in Phase 0, equation coefficients as KB records. All built as proposed.
