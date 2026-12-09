# Phase 0: Foundations, task list

Status: **DRAFT, awaiting approval**. Nothing below is built yet.
Exit criteria (SPEC §13): all tasks done, CI green, docs updated, Phase 0 validation report (`docs/reports/phase0.md`), short demo note, your review.

Phase 0 contains **no physiology or pharmacology numbers at all**. Any seed KB records are test fixtures clearly marked `fixture`, never resolvable in a non-test snapshot.

| ID | Task | Deliverable | Acceptance (tested by) |
|---|---|---|---|
| P0-01 | Repo scaffold | uv workspace (Python 3.12 pinned), pnpm workspace, package skeletons for all SPEC §3 modules + `core`, pre-commit | `uv sync` and `pnpm i` clean on fresh clone |
| P0-02 | Requirements + traceability | `docs/REQUIREMENTS.md` (REQ IDs from SPEC), `tools/traceability.py` producing REQ ↔ DES ↔ test matrix | CI publishes matrix; untraced REQs listed |
| P0-03 | CI pipeline | ruff, mypy --strict, import-linter layers, pytest + hypothesis, coverage, frontend lint/typecheck/vitest, Playwright smoke, secret scan (gitleaks), SOUP list | Deliberately broken PR fails each gate (one test per gate) |
| P0-04 | R1 guards | `UNSOURCED_PLACEHOLDER` sentinel, `tools/lint_no_literals.py`, `docs/PLACEHOLDERS.md` generator | Fixture with placeholder fails CI; literal in engine package fails lint |
| P0-05 | Units system | `vp_units`: checked-in registry file, dimension-typed aliases, Pydantic (de)serialisation, explicit MW-based mass↔molar conversion, `tools/lint_units_boundary.py` | Property tests: round-trip serialisation, dimension mismatch raises, no implicit conversion path; boundary lint catches raw float |
| P0-06 | Core result types | `vp_core`: `Estimate` (no bare-value constructor), `DomainVerdict`, `Grade`, `Provenance`, `PendingDecision` | Type tests (mypy) + unit tests that bare values cannot be constructed |
| P0-07 | DB + migrations | Postgres 16 schemas `evidence`, `patient`, `sim`, `audit`, `auth_map`; SQLAlchemy 2 models; Alembic | Migrations up/down on empty DB in CI |
| P0-08 | Evidence KB schema | Tables from ARCHITECTURE §4.1, immutable versioning, equation + coefficient entities | Tests: edit creates version; old version unchanged; content hash stable |
| P0-09 | Verification workflow | Verify / dispute / deprecate / resolve; two-person rule **in DB** (constraint + trigger) and in service layer; dosing-critical needs 2 verifiers ≠ extractor | Tests: self-verify rejected at DB level even via raw SQL; dosing-critical with 1 verifier stays unverified |
| P0-10 | Automatic KB checks | Unit/dimension check, plausibility-range hook (ranges themselves are KB records), cross-source conflict detector (threshold = PendingDecision until Q4 answered), licence check | Tests with fixture records |
| P0-11 | Resolver + KB snapshots | `EvidenceResolver` pinned to `kb_snapshot`; provenance capture; unverified → grade cap; missing → `MissingEvidence` | Tests: snapshot hash deterministic; new verified record changes hash; resolver never reads outside snapshot |
| P0-12 | Audit log | Hash-chained append-only table, INSERT-only DB role, update/delete trigger block, chain verifier job | Tests: tamper row → verifier detects; UPDATE/DELETE rejected |
| P0-13 | Reproducibility snapshot schema | `sim_snapshot` model + canonical JSON + hashing (no engine yet) | Property test: canonicalisation is order-independent and stable |
| P0-14 | Auth + RBAC | Keycloak in compose (realm export, test users per role), FastAPI JWT validation, permission matrix, audit on every write | Tests per role × endpoint; unauthenticated → 401 |
| P0-15 | Data sources + licences | `docs/DATA_SOURCES.md`: each SPEC §6 source with licence URL, terms summary, storage/redistribution allowed, share-alike/attribution duties, status (verified by reading the licence text, date). Includes OSP Suite licence decision | Every source has a status; none marked "assumed" |
| P0-16 | Benchmarks check | Confirm current FDA/EMA/ICH guidance on PBPK qualification, DDI acceptance (Guest 2011), static DDI model (ICH M12), credibility (ASME V&V 40 / FDA CM credibility). Write into `docs/VALIDATION.md` with citations | Each criterion cited; anything I could not confirm is flagged for expert review |
| P0-17 | Process docs | `RISK_REGISTER.md` (ISO 14971 format, initial hazards incl. unit error, wrong KB value, silent extrapolation, PHI leak), `REGULATORY.md`, `MODEL_ASSUMPTIONS.md`, ADRs 0001 to 0004, README with SPEC §1 scope statement | Review by you |
| P0-18 | API skeleton | FastAPI app: health, auth, Evidence CRUD + verification endpoints, audit viewer (read), OpenAPI → TS types | API tests; OpenAPI diff check in CI |
| P0-19 | Web shell | Layout with patient banner placeholder, persistent "Decision support only. Not a prescription." footer, "Research use only" watermark, KB snapshot/model/audit indicator, light/dark, Evidence Library list + verify/dispute screen (minimal) | Playwright: footer + watermark present on every route; axe-core a11y check passes |
| P0-20 | Dev environment | `docker-compose.dev.yml`: postgres, redis, keycloak, api, worker, web; no outbound egress for api/worker | `docker compose up` → smoke test passes |
| P0-21 | Phase 0 report | `docs/reports/phase0.md`: what was built, test results, open questions, risks | Your review |

Suggested order: 01 → 02 → 03 → 04/05/06 → 07 → 08 → 09/10/11 → 12/13 → 14 → 18 → 19 → 20; 15/16/17 run in parallel throughout.

## Open questions (blocking or shaping Phase 0)

See `docs/OPEN_QUESTIONS.md`.
