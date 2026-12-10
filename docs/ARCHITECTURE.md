# VirtualPatient: Architecture

Status: **DRAFT v0.1, awaiting product-owner approval** (SPEC §14).
Scope: whole system, with Phase 0 parts specified in detail and later phases specified only to the level needed so Phase 0 does not paint us into a corner.

Traceability: design items are tagged `DES-xxx`. Requirements (`REQ-xxx`) are extracted from SPEC.md into `docs/REQUIREMENTS.md` in Phase 0 (task P0-02). Tests cite the `REQ`/`DES` IDs they cover.

---

## 1. Design drivers

| Driver (SPEC rule) | Architectural consequence |
|---|---|
| R1 No invented numbers | Engine code cannot contain domain constants. All values, **including equation coefficients**, come from the Evidence KB via a resolver (DES-010). CI scanner rejects numeric literals in model packages (DES-011). |
| R2 No hidden uncertainty | The engine never returns a bare value. Output type is `Estimate` = distribution summary + grade + provenance (DES-030). The API schema has no field that can carry a lone float result. |
| R3 Applicability domain | Every equation/model declares a machine-readable domain. Every call returns a domain verdict (`IN`, `EXTRAPOLATED`, `BLOCKED`) that feeds the grade (DES-020). |
| R4 Established methods | Model registry: each model has a citation and a validation entry; no model is callable without both (DES-021). |
| R5 Decision support | No API endpoint or UI component produces a dose recommendation. Optimiser returns a Pareto set, never a single pick. Banner + "Research use only" watermark are layout-level, not page-level (DES-060). |
| R6 Ask, don't assume | Open questions tracked in `docs/OPEN_QUESTIONS.md`; code blocked on them uses `UNSOURCED_PLACEHOLDER` / `PendingDecision` sentinels that fail CI. |
| Reproducibility (§3) | Pure, deterministic engine core; all inputs captured in a content-addressed snapshot (DES-040). |
| PHI on-prem (§2, §12) | No outbound calls from the runtime by default; all external data enters only through the offline KB ingestion pipeline (DES-050). |
| SaMD path (§12) | IEC 62304 class assumed **C** (worst case) until a formal classification says otherwise; traceability and risk register from day 1. |

---

## 2. Repository layout

Monorepo. Python packages are a **uv workspace** (one lockfile, each package independently importable and testable). Frontend is a **pnpm** workspace.

```
virtualpatient/
  SPEC.md  README.md  LICENSE(TBD)
  pyproject.toml            uv workspace root, ruff/mypy/pytest config
  uv.lock
  apps/
    api/                    FastAPI app (vp_api)
    worker/                 Celery worker entrypoint (vp_worker)
    web/                    React + TS + Vite
  packages/
    units/          vp_units
    evidence/       vp_evidence
    audit/          vp_audit
    core/           vp_core        shared result types: Estimate, DomainVerdict, Grade, Provenance
    patient/ ingest/ drug/ routes/ pk/ ddi/ pd/ immune/ safety/
    uncertainty/ validation/ reporting/
  kb/                       KB seed content (YAML/JSON records + source PDFs index, NO PHI)
  validation_data/          digitised clinical datasets (with source records)
  infra/
    compose/                docker-compose.dev.yml, keycloak realm export, pg init
    ci/
  tools/
    lint_no_literals.py     R1 enforcement
    lint_units_boundary.py  raw-float boundary enforcement
    traceability.py         REQ ↔ test matrix generator
  docs/
    ARCHITECTURE.md REQUIREMENTS.md MODEL_ASSUMPTIONS.md VALIDATION.md
    RISK_REGISTER.md REGULATORY.md DATA_SOURCES.md OPEN_QUESTIONS.md
    adr/                    architecture decision records
```

Note: I added `packages/core` (not in SPEC §3) to hold result/provenance types shared by every engine package, to avoid circular imports between `uncertainty`, `pk` and `evidence`. See ADR-0003.

### 2.1 Layering (enforced by `import-linter` in CI)

```
L0  units, core
L1  evidence, audit
L2  patient, drug
L3  routes, pk, pd, immune
L4  ddi, safety
L5  uncertainty, validation
L6  reporting, ingest
L7  apps/api, apps/worker
```

A package may import only from lower layers. Engine packages (L2 to L5) are **pure**: no DB, no network, no clock, no global RNG. They receive a resolved parameter set and a seeded RNG and return values. All I/O lives in L1 and L7.

---

## 3. Units (`vp_units`), DES-001

- One process-wide `pint.UnitRegistry` built from a **checked-in definitions file** (not pint's default, which can change between pint versions). Registry version is part of the reproducibility snapshot.
- Typed quantity aliases with dimensionality checked at construction:
  `Mass`, `Volume`, `Concentration` (mass/volume), `MolarConcentration`, `Flow` (volume/time), `Clearance`, `Time`, `Rate`, `Dimensionless`, etc.
- Pydantic v2 integration: `Annotated[Quantity, Dimension("[mass]/[volume]")]` with serialisation as `{"value": ..., "unit": "..."}`. Unit strings are parsed only against the project registry.
- Mass ↔ molar conversions require an explicit molecular weight argument that is itself a sourced quantity. No implicit conversion anywhere.
- **Boundary rule** (DES-002): public functions/methods of every package may not take or return `float`, `int` (except counts/indices typed as `Count`), or `np.ndarray` of physical values. Enforced by `tools/lint_units_boundary.py` (AST scan of public signatures) plus mypy strict.
- Inside the ODE right-hand side we strip units for speed. Stripping is done in exactly one place per engine (`to_solver_units` / `from_solver_units`) with a fixed internal unit system recorded in the snapshot, and round-trip tested.

## 4. Evidence Knowledge Base (`vp_evidence`)

### 4.1 Data model, DES-010

Postgres schema `evidence`. Records are **immutable rows; edits create a new version**.

```
parameter_record
  record_id (uuid, stable across versions), version (int), PK(record_id, version)
  name, entity_type (drug|enzyme|transporter|tissue|population|equation_coefficient|threshold|...)
  entity_ref (FK to entity table, e.g. drug_id / enzyme code)
  value_kind (point | distribution | table | function)
  value, unit (validated against vp_units registry)
  distribution: type (normal|lognormal|uniform|empirical|...), params, cv, ci_low, ci_high, ci_level, n
  population: jsonb with typed schema (age range, sex, disease codes, ancestry, pregnancy, genotype)
  source_id → source
  source_locator (table/figure/page/line)
  extraction_method (manual|assisted), extracted_by → user
  verification_status (unverified|verified|disputed|deprecated)
  dosing_critical (bool)
  quality_grade (scale TBD, see OPEN_QUESTIONS Q7)
  supersedes (record_id, version) nullable
  created_at, content_hash
verification_event
  record_id, version, actor, action (verify|dispute|deprecate|resolve), comment, at
  rule (DB trigger): dosing_critical ⇒ a verify by someone other than extracted_by
  (extractor + 1 independent verifier = two people). Non-critical: one verify by any curator.
source
  source_id, kind (doi|pmid|fda_label|ema_epar|smpc|guideline|dataset), identifier,
  title, year, url, licence_id → licence, retrieved_at, file_sha256 (stored copy if licence allows)
licence
  licence_id, name, url, terms_summary, allows_storage, allows_redistribution, reviewed_by, reviewed_at
conflict
  record_a, record_b, kind (value_disagreement|population_overlap|unit), fold_difference, status, resolution
kb_snapshot (+ kb_snapshot_member)
  snapshot_id = sha256 over sorted (record_id, version, content_hash, status) of the LATEST
  version of every record that is verified or unverified; disputed/deprecated excluded
  entirely (an older version is never silently substituted); fixtures excluded unless asked
  created_at, created_by, note, include_fixtures
```

The two-person rule is enforced **in the database** (trigger + derived status view), not only in application code, so no API bug can bypass it.

How many people (migration 0005, after M-14): a dosing-critical record extracted by hand needs one verifier who is not its extractor (two people in all). A dosing-critical record drafted with AI assistance needs **two different people**, because the AI cannot be one of the two. Other records need one check. Verifications count only since the last dispute or resolve, and the same person twice counts once. `evidence.record_verification` exposes the count ("1 of 2") to the UI.

### 4.2 Equation coefficients are evidence, DES-012

The `142`, `0.9938`, `9270` etc. in SPEC §4.2 are published coefficients. They are stored as `equation_coefficient` records linked to an `equation` entity (citation, formula in LaTeX + sympy form, validity domain, units of each term). Python implements only the **functional form**; coefficients arrive via the resolver. Consequence: changing a coefficient is a KB change with verification, not a code change, and it changes the snapshot hash.

Pure unit-conversion factors (e.g. 60 min/h) are handled by pint and are not KB records.

### 4.3 Resolver, DES-013

`EvidenceResolver.resolve(query, context) → ResolvedParameter`
- `query`: entity + parameter name + required dimension.
- `context`: patient population descriptor (age, sex, disease, genotype, pregnancy...).
- Picks the best-matching **verified** record for the population. If none:
  - unverified record exists → returns it flagged; grade capped at C.
  - nothing → returns `MissingEvidence`; caller decides block vs extrapolate per model policy.
- Every resolution is recorded into the run's provenance list (record_id, version), which powers "Show evidence" and the "Why?" drawer.
- Resolver reads only from a pinned `kb_snapshot`, never from "latest".

### 4.4 Automatic checks, DES-014

On every record write and nightly over the whole KB:
1. Unit parses and matches the parameter's declared dimension.
2. Plausibility range: a **separate** set of sourced range records per parameter type (ranges are evidence too).
3. Cross-source agreement: flag records whose value differs from the population-matched consensus by more than **X-fold** (X is not given in SPEC; OPEN_QUESTIONS Q4).
4. Licence check: source must link to a reviewed licence that allows the use.

### 4.6 Conflict resolution policy, DES-015 (decided by product owner 2026-12-09)

When sources disagree, the winner is chosen on the strength of evidence, not on recency or the majority:
1. **Is it a real conflict?** First check that the sources describe the same population, assay and conditions. Different populations are separate records, not a conflict.
2. **Appraise each source** with a recorded rubric: study design, sample size, population match, analytical method (validated assay?), dosing/sampling design, stated and unstated limitations and possible bias, and how precisely the value could be extracted (table vs digitised figure).
3. **Choose** the source with the strongest methodology and the most support from independent evidence, which is also coherent with the rest of the KB (mechanism, related parameters).
4. **Record the reasoning**: a written rationale, linked to the conflict record and visible under "Show evidence". Losing records stay in the KB, marked as superseded for that use, never deleted.
5. **If it is still too close to call** after appraisal, the reviewer either pools the sources (if compatible) or widens the uncertainty distribution to cover both. That decision is recorded too.

The rubric scores feed `quality_grade` (Q7). Automated tools can draft the appraisal; a human makes the choice.

### 4.5 `UNSOURCED_PLACEHOLDER`, DES-011

A sentinel class. Any code path or KB record containing it: (a) makes `pytest -m kb_integrity` fail, (b) makes the resolver raise at runtime, (c) is listed in a generated `docs/PLACEHOLDERS.md` so you can see every gap. `tools/lint_no_literals.py` flags numeric literals in L2 to L5 packages, with an allowlist limited to structural values (0, 1, array indices, exponent 2 in a squared error) each needing an inline `# literal-ok: <reason>` comment that is reviewed.

## 5. Results, domain and grade (`vp_core`)

### 5.1 `Estimate`, DES-030
```
Estimate
  quantity_name, unit
  median, p05, p95 (and optional full sample handle)
  grade: A|B|C|D
  grade_reasons: list[GradeReason]
  domain: DomainVerdict
  provenance: list[RecordRef]  + equation refs + model refs
```
There is no constructor that accepts a single value without bounds. A deterministic calculation from fixed measured inputs (e.g. BMI from measured height and weight) still reports bounds from the measurement uncertainty records, or is marked `bounds_unavailable` with grade impact. **Open question Q8**: confirm this is the intended behaviour for trivially derived values.

### 5.2 Applicability domain, DES-020
Each equation/model publishes a `Domain` object: covariate ranges, allowed populations, drug classes, routes, dose ranges. `check(context) → DomainVerdict(IN | EXTRAPOLATED(reasons) | BLOCKED(reasons))`. Which gaps are EXTRAPOLATED vs BLOCKED is a per-model **severity table**, drafted with AI judgement at design time, then frozen as versioned, deterministic code (OPEN_QUESTIONS Q5). **Default for any gap not explicitly listed: BLOCKED.** No model is consulted at simulation time, so the same inputs always give the same verdict. Out-of-range use **never clamps**; it returns a verdict and the caller must handle it (mypy forces handling via a sum type).

### 5.3 Confidence grading, DES-031
A rule engine (pure function, versioned, unit-tested per rule) that maps {model validation status for this population, verification status of all resolved params, domain verdicts, imputed inputs} to A/B/C/D plus reasons. Run grade = worst output grade unless rules say otherwise. Rules live in code (they are policy, not measured values) and each rule cites SPEC §9.

## 6. Audit and reproducibility (`vp_audit`)

### 6.1 Audit log, DES-040
- Postgres schema `audit`, single append-only table: `seq, at, actor, actor_role, action, object_type, object_id, payload_hash, payload (jsonb, PHI-minimised), prev_hash, hash`.
- `hash = sha256(prev_hash || canonical_json(row))`: tamper-evident chain. Nightly job verifies the chain.
- App DB role has `INSERT` only on `audit`; `UPDATE`/`DELETE`/`TRUNCATE` revoked; trigger also rejects them. Separate read-only role for the viewer.
- Optional periodic anchoring (write the head hash to WORM storage) for hospital deployments.

### 6.2 Reproducibility snapshot, DES-041
```
sim_snapshot
  snapshot_id = sha256(canonical inputs)
  patient_id + patient_version, regimen (canonical json)
  kb_snapshot_id, model_registry_versions, units_registry_hash
  solver: method, rtol, atol, max_step, first_step
  rng: algorithm (numpy PCG64), seed, sample design (MC/LHS), n
  code: git commit, dirty=false enforced, uv.lock hash, container image digest
  platform: python, numpy/scipy versions, BLAS vendor
```
"Identical output" across machines needs a pinned container image and BLAS (floating-point results can differ across CPUs/BLAS builds). Guarantee: **bit-identical on the same image + CPU architecture**; elsewhere identical within a documented tolerance. OPEN_QUESTIONS Q6.

## 7. Auth and access, DES-050

- **Keycloak** (self-hosted, Apache-2.0) as OIDC provider in dev and as the default on-prem IdP; it brokers hospital SAML/AD. API validates JWTs only; no passwords stored in our DB.
- Roles from SPEC §12: `clinician`, `pharmacist`, `curator`, `admin`. Plus `verifier` as a permission (curators who may verify), because the two-person rule needs to know who can verify. Permission matrix in `docs/REQUIREMENTS.md`.
- PHI separation: schema `patient` encrypted at rest (disk/volume encryption + pgcrypto for direct identifiers). De-identified research mode reads a view without direct identifiers.
- Egress: runtime containers have no outbound network in the reference compose file. KB ingestion from public sources runs as a separate, offline-capable job that produces signed KB bundles imported into the hospital deployment.

## 8. Runtime architecture

```
 Browser (React) ──HTTPS──▶ API (FastAPI) ──▶ Postgres 16 (evidence, patient, sim, audit, auth-map)
                              │    ▲
                         enqueue   │ results
                              ▼    │
                           Redis (broker) ──▶ Celery workers (engine, Monte Carlo, process pool)
 Keycloak (OIDC) ◀────────── API (JWT validation)
```

**Task queue: Celery, not Arq** (ADR-0002). Reason: Monte Carlo PBPK is CPU-bound; Celery's prefork workers run it in separate processes natively, with mature retries, time limits, rate limits and monitoring (Flower). Arq is asyncio-first and would need us to bolt on a process pool. Happy to revisit.

## 9. Simulation pipeline (Phase 1+; shown so Phase 0 types fit)

```
Patient(version) + Regimen + KB snapshot
  → patient.derive()          physiology Estimates + domain verdicts
  → drug.load()               resolved drug params
  → routes.build()            absorption sub-models
  → pk.assemble()             ODE system (compartments, flows, clearances)
  → ddi.couple()              time-varying enzyme/transporter states (Phase 2)
  → uncertainty.sample()      LHS/MC parameter sets (seeded)
  → pk.solve() × N            solve_ivp stiff, explicit rtol/atol, mass-balance check each run
  → pd / safety / immune      downstream models
  → uncertainty.summarise()   median, p05, p95, Sobol
  → grade + provenance + snapshot
```
Invariant checks (mass balance ≤ 1e-6 relative) run on **every** solve, not just in tests; a violation fails the run.

## 10. Frontend (Phase 1+, shell in Phase 0)

React + TS + Vite, TanStack Query, Zustand, Tailwind, Radix/shadcn, Plotly (decision deferred to Phase 1: Plotly gives uncertainty bands and zoom for free; visx gives tighter control). Layout shell with persistent patient banner, "Decision support only. Not a prescription." footer, KB snapshot/model version/audit indicator, and "Research use only" watermark ships in Phase 0 so every later screen inherits it. API types generated from FastAPI's OpenAPI schema (`openapi-typescript`) so units and grades are typed end to end.

## 11. Quality and regulatory process

- **CI gates** (GitHub Actions or the hospital's CI, see Q1): ruff, mypy --strict, import-linter, no-literals lint, units-boundary lint, pytest (unit + hypothesis), KB integrity, migrations up/down, frontend lint/typecheck/vitest, Playwright smoke, traceability report, `UNSOURCED_PLACEHOLDER` gate, later the validation suite with GMFE regression gate.
- **Docs as process records**: RISK_REGISTER (ISO 14971 hazards → controls → verification tests), REQUIREMENTS with trace matrix (IEC 62304), ADRs for design decisions, MODEL_ASSUMPTIONS for every assumption with an expert-review flag.
- **SOUP list** (IEC 62304 term for third-party software): every dependency with version and its risk role, generated from `uv.lock` / `pnpm-lock.yaml`.

## 12. Deviations from SPEC §2 (need your OK)

| Item | SPEC | Proposed | Why |
|---|---|---|---|
| Python | 3.12 | 3.12, pinned via uv | Container has 3.13; uv pins 3.12 exactly as spec'd. No deviation, just noting. |
| Queue | Arq or Celery | Celery | CPU-bound workloads (§8). |
| Extra package | n/a | `packages/core` | Shared result types, avoids cycles. |
| Auth server | "SSO (OIDC/SAML)" | Keycloak | Self-hostable, OIDC + SAML brokering, fits on-prem. |
| Migrations | not stated | Alembic | Standard with SQLAlchemy. |
| Layer lint | not stated | import-linter | Enforces pure engine core. |

## 13. OSP Suite (PK-Sim/MoBi) position

My understanding is that the OSP Suite is licensed under **GPLv2** (to be confirmed by reading the actual licence files in Phase 0, task P0-15). If so, linking it into our codebase would put GPL obligations on our distribution. Proposed: **compare-only**, run as an isolated validation-time process (R + `ospsuite` in its own container) that never ships in the clinical runtime. Final call after the licence check and, ideally, a lawyer.

## 14. Known risks to the plan itself

1. **The KB is the bottleneck, not the code.** Two-person verification of thousands of parameters needs real curators with pharmacology training. Without them, every output will grade C/D. This is by design, but it sets the pace of the project.
2. **Rule R1 vs equation coefficients.** Treating coefficients as KB records is strict but adds friction. I think it is the only honest reading of R1.
3. **"Any drug, any route"** is a schema goal, not a simulation goal. Most combinations will correctly grade D for a long time.
4. **Regulatory**: SaMD classification determines a lot of process cost. Needs a regulatory specialist, not me.
