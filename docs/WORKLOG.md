# Worklog (autonomous session 2026-12-09)

Branch: `claude/phase0-foundations`. `main` is untouched, so nothing here is merged until you review it.

## Done
- P0-01 scaffold (on main), P0-05 units, P0-06 core types, P0-04 rule-1 guards + CI wiring.
- P0-10 automatic KB checks: unit/dimension, sourced plausibility ranges, CI-overlap conflict rule (Q4); no-CI case is a PendingDecision.
- P0-18 API skeleton + P0-14 auth core: FastAPI app factory, OIDC JWT verification (RS256/ES256 only; iss/aud/exp/sub required), role → permission matrix, 15 tests with locally generated keys. Keycloak container + realm export still to do (P0-14/P0-20).
- P0-15 (first pass): DATA_SOURCES.md, 11 sources checked by web search (primary texts still to read). OSP Suite GPLv2 confirmed → compare-only stands. emc SmPCs not usable for automated reuse.
- P0-17 (partial): RISK_REGISTER.md draft (14 hazards mapped to controls and tests), MODEL_ASSUMPTIONS.md.
- P0-13 reproducibility snapshot (canonical JSON + hash, dirty trees refused).
- P0-11 KB snapshots + evidence resolver (pinned snapshot, provenance capture).
- P0-07 DB + migrations, P0-08 evidence schema, P0-09 verification workflow (DB level), P0-12 audit log. 19 raw-SQL integrity tests.

## Decisions made without you (please review)
| ID | Decision | Why | Reversible? |
|---|---|---|---|
| W-1 | Work on a branch, not `main` | Unsupervised run; you review before merge | Yes |
| W-2 | Our own pint definitions file instead of pint's default | pint defaults can change between versions and silently change parsing | Yes |
| W-3 | `mcg` and `U` are NOT accepted as units | `U` is ambiguous (units vs enzyme units); `mcg` should be mapped at ingest with an audit trail, not silently | Yes |
| W-4 | "mL/min/1.73 m²" is not a unit: indexed values get their own type in vp_patient | It is a normalisation, not a unit; treating it as one hides a BSA assumption | Yes |
| W-5 | Units-boundary lint bans float/ndarray but allows `int` | SPEC bans "raw floats"; ints are counts/versions/indices | Yes |
| W-6 | `PendingDecision` is listed but does not fail CI; `UNSOURCED_PLACEHOLDER` fails CI | SPEC says unsourced values fail CI; pending decisions are expected during development | Yes |
| W-8 | Added package `vp_db` (Alembic, hand-written SQL migrations, no autogenerate) | Integrity rules must live in SQL triggers; autogenerate cannot express them | Yes |
| W-9 | Verification status is derived from an append-only event log (view), never stored as a flag | A mutable status column could be flipped without trace | Yes |
| W-10 | After a dispute is resolved, the record must be re-verified | Safer: the original verification predates the doubt | Yes |
| W-11 | Audit hash chain is computed inside PostgreSQL (client cannot forge seq/hash/time) | Single source of truth even with buggy clients | Yes |
| W-12 | CI runs a Postgres 16 service and sets VP_REQUIRE_DB=1 so DB tests can never be silently skipped there | SPEC: integrity rules enforced in CI | Yes |
| W-13 | KB snapshots include unverified records (flagged), not only verified | With verifiers deferred (Q3), verified-only snapshots would block every run; ARCHITECTURE already said unverified → grade cap C | Yes |
| W-14 | If a record's latest version is disputed, the whole record is excluded (older verified version is not used) | Avoids silently using a value someone has just questioned | Yes |
| W-15 | Resolver rejects records with an empty population, and only matches when every population key the record states is present and equal in the patient context | "Applies to everyone" and "sex unknown, so probably fine" are exactly the assumptions SPEC rule 6 forbids | Yes |
| W-16 | Two verified records matching the same query raise `AmbiguousEvidenceError` | Conflicts must go through the §4.6 appraisal, never be picked arbitrarily | Yes |
| W-17 | Added a `verifier` role on top of SPEC's four roles | The two-person rule needs to know who may verify | Yes |
| W-18 | Admin role gets no clinical or evidence-editing permissions | Separation of duties: the person who manages accounts should not also be able to change evidence | Yes |
| W-19 | Unknown roles in a token are ignored, never mapped | Avoids privilege mix-ups from IdP misconfiguration | Yes |
| W-20 | `AGPL-3.0-only` rather than `-or-later` | Keeps the choice of any future AGPL version with you; with the CLA you can still relicense | Yes |
| W-21 | CLA bot is the GitHub Action (signatures on branch `cla-signatures`) instead of the cla-assistant.io app I first mentioned | Nothing for you to install or configure | Yes |
| W-7 | Q8 implemented provisionally as `BoundsKind.MEASURED_EXACT` | Needed for the Estimate type; labelled, so easy to remove | Yes |
| W-22 | Started the PK numerical engine (linear compartment ODE engine, closed forms, NCA, GMFE) ahead of the Phase 1 review, because you asked me to start running and iterating on the maths overnight. It contains no clinical values, only verified mathematics | Branch only; Phase 1 review still applies to it | Yes |
| W-23 | "Adjust the math" means fixing numerics against exact mathematics, never tuning clinical numbers to fit data | All findings in VALIDATION.md §1 | Yes |
| W-24 | Your Riemann-sum idea is implemented as the trapezoid / log-trapezoid AUC (the second-order and exact relatives of a Riemann sum), with a test proving the convergence order | `vp_pk/nca.py`, VALIDATION.md | Yes |
| W-25 | Segments too narrow for the ODE solver use the exact matrix exponential, and the count is reported in every result | Prevents a hang (N-8) | Yes |
| W-26 | Web stack versions: React 19, React Router 7 (not 8, which is newer but less proven), TypeScript 7, Vite 8, Tailwind 4, Playwright pinned to 1.63.0 to match the browser in this container | `apps/web/package.json` | Yes |
| W-27 | The "Research use only" watermark is a background image; the readable label is a separate bar at the top. axe flagged faint watermark text as a contrast failure | `Watermark.tsx` | Yes |
| W-28 | Recommended production solver: LSODA at rtol 1e-8, atol 1e-10 (fastest, no failures, worst error 3.5e-8 in 1,216 cases); Radau as an independent cross-check for validation runs. BDF not used as default (loud failures on 7% of stiff cases) | VALIDATION.md campaign | Yes |
| W-29 | Decided Q6, Q7, Q8, Q10 at your request (see OPEN_QUESTIONS.md); Q7 and Q10 still need expert and guidance review | Delegated | Yes |
| W-30 | Q6: your Monte Carlo approach implemented as `vp_uncertainty.run_monte_carlo`; re-running is not needed for determinism (the campaign showed 100% bit-identical re-runs), so the many simulations sample the patient's uncertain parameters instead. "Certainty" is reported as probabilities with confidence intervals, not as "% accuracy", which only clinical validation can measure | `packages/uncertainty` | Yes |
| W-31 | Q7: author and institution reputation is not scored. Replaced by checkable integrity signals (retraction, expression of concern, peer review, regulator review, conflict-of-interest disclosure) and by independent replication | Prestige is a weak proxy for correctness and biases against new and smaller groups; evidence-grading systems such as GRADE judge the study, not the authors | Yes |
| W-32 | Q9: switched to proprietary; CLA and CLA bot removed; `cla-signatures` branch left in place for you to delete | You asked; reversible for future versions | Yes |
| W-33 | Mosteller BSA and Fridericia QTc state no validity range in their sources. Classified as EXTRAPOLATED (grade at best C) with gap RANGE_NOT_STATED_IN_SOURCE, not BLOCKED | Both are in routine adult use; blocking them would block every patient. This is a judgement against "if in doubt, blocked", so it needs your confirmation | Yes |
| W-34 | Equation coefficients live in `kb/drafts/patient_equations.json` as unverified draft records, each stating how it was checked: CKD-EPI 2021 read in the primary text (PMC8822996, Table 2, with 95% CIs); Mosteller, Janmahasatian and Fridericia coefficients confirmed in at least two secondary sources because the primary texts were not accessible; Janmahasatian validity ranges read in the primary abstract | DES-012 (coefficients are evidence). Every result using them is capped at grade C until two people verify the records | No |
| W-35 | Demo Simulate page: nothing pre-filled except run settings; a "Fill in made-up example" button fills clearly labelled invented numbers | Rule 1 forbids invented numbers presented as real; an explicit button makes the choice visible | Yes |
| W-36 | Demo sensitivity panel ranks parameters by Sobol total index for one metric: AUC over the last dosing interval. N = 128 rows per matrix (N·(d + 2) = 512 to 640 extra runs, about 1.5 to 3 s) | Exposure (AUC) is the standard PK summary; one metric keeps the panel readable. Intervals are shown, so a too-small N is visible, not hidden | Yes |
| W-37 | The Regimens page hosts an interaction pre-check demo (static mechanistic model on typed numbers, always grade D) until the real Regimen Builder exists. No inhibitor-strength label (weak/moderate/strong) is shown: those cut-offs come from FDA guidance and are not yet sourced records | Makes the DDI engine visible and testable in the browser without inventing drug data or thresholds | Yes |
| W-38 | Draft bundles can be imported into the database as unverified records (`vp-kb setup`), with stable ids so re-imports are idempotent and changes become new versions. New nullable columns keep the extractor's check basis, secondary sources and notes (migration 0004) | Lets the real verification workflow run on the drafts; verifiers need the extractor's notes | Yes |
| W-39 | Imported literature sources point to one licence row, "literature citation (licence not yet reviewed)", left unreviewed on purpose | A source row needs a licence; marking it reviewed would be false. It stays flagged until someone reads each article's terms | Yes |
| W-40 | Development stack (`tools/dev-up.sh`): Postgres, Keycloak, API, web behind nginx. Database and API on an internal network with no internet; ports bound to 127.0.0.1 only; random passwords generated into a git-ignored `.env`; demo endpoints on (development only). Redis and the worker are left out until the first background job exists. A `vp-dev-cli` login client with password grant exists for smoke tests only | Matches SPEC §12 (PHI stays inside) while keeping the dev stack one command; no dead services | Yes |
| W-41 | Web login is OpenID Connect Authorization Code with PKCE, written without a library (about 150 lines); token kept in sessionStorage for the tab only and sent only to same-origin `/api` | Avoids a new dependency for a security-critical path that is short enough to read in full; sessionStorage is cleared when the tab closes | Yes |
| W-42 | You asked for a link to open the app. I set it up for GitHub Codespaces (`.devcontainer/`): GitHub runs it on a cloud machine under your account and the link is private to your login. I did not deploy it to a public host | A public link would publish a research-only medical tool to anyone and needs a hosting account, possibly paid: your call. Codespaces is free within your monthly allowance and charges nothing unless you set a spending limit. The web dev server accepts `*.app.github.dev` only when running inside Codespaces (tested: other hosts refused) | Yes, if you want a public link |
| W-43 | Doctor screen asks only sex, age, serum creatinine, drug, route, dose, number of doses and interval, plus a four-item exclusion checklist (acutely unwell, liver disease, interacting medicine, pregnant). Any ticked item BLOCKS the run; nothing is pre-selected, and "None of these apply" must be ticked | These are the situations the midazolam model has no sourced physiology for (Q5: anything uncovered is blocked). Asking rather than defaulting follows rule 6 and §14 (no silent defaults) | Yes: a pharmacist should review the checklist wording |
| W-44 | Doctor screen runs 1,000 Monte Carlo samples with seed 1, shows the level 1 h after the last dose, the level at the end of the window, and AUC over the window (24 h after the last dose, or one interval if longer) | 1,000 is SPEC §9's default; a fixed seed makes reruns identical (Q6). No peak is shown because the bolus model's peak is an artefact (A-0028) | Yes, if you want other headline numbers |
| W-45 | The doctor screen is the default tab on Simulate; the free-entry whole-body form moved to "Whole body (expert: type every value)" | The doctor screen is the one clinicians should meet first; the expert tab stays for modellers and is still grade D | Yes |
| W-46 | Midazolam oral route is blocked, although Kvitne 2023 reports oral bioavailability | The oral model splits F into Fa · Fg · Fh, and no sourced Fa or Fg for midazolam is on record; fitting them to F would not be sourcing them | Yes: unblock once sourced Fa and Fg are in the KB |
| W-47 | Measured levels go on the doctor screen itself (optional section), not a separate TDM page; up to 20 levels per run | One screen keeps the regimen and the levels together, so the update always uses the doses actually simulated. 20 is far above routine TDM and keeps a run under about a minute | Yes |
| W-48 | The update shows the MAP ("most likely") clearance with the 5th to 95th percentile of the sampled posterior, a curve and band re-simulated from 1,000 posterior samples (seed 1), and each level's distance from the updated curve in assay SDs | Rule 2: never a bare number. The MAP alone hides how much the levels actually pinned down | Yes |
| W-49 | Warning thresholds: a level more than 3 assay SDs from the updated curve; posterior effective sample size under 10% of proposals; optimiser starts disagreeing by more than 0.001 on the log scale; a level within 1 h after a dose | Engineering choices to make misfit visible, not clinical rules; listed for expert review | Yes |
| W-50 | The interaction screen is a separate expert tab, not part of the doctor screen: every perpetrator value and fm is typed, which a doctor cannot be expected to know | Keeps the doctor screen free of values nobody at the bedside knows (your "simplify without losing accuracy" decision); the doctor checklist still blocks interacting medicines | Yes |
| W-51 | Interaction result shows the AUC ratio band (5th to 95th percentile of paired ratios), the static check at the inhibitor's peak, and both curves; no Cmax ratio, because the IV bolus peak is a model artefact (A-0028) | Same rule as the doctor screen | Yes |
| W-52 | Enzyme half-life (k_deg) is typed, with no default | Published k_deg for hepatic CYP3A vary several-fold between sources; picking one would be an invented number until a sourced record exists | Yes |
| W-56 | Design direction "clinical instrument": hue-218 tinted neutrals, one teal signal colour, red and amber only for meaning, Atkinson Hyperlegible fonts (OFL), the result arriving like a monitor reading (pulse, trace sweep, staged arrival) | Your brief ("futuristic clinical feel" plus the 27 UI rules); legibility of doses and record keys (slashed zero, distinct I/l/1); colour-for-meaning rule in SPEC §11.1. Full mapping in docs/DESIGN_SYSTEM.md | Yes |
| W-57 | Saved patients use a local reference label, not a name or NHS number; clinical inputs are versioned and immutable; nothing is deleted through the app | Data minimisation (UK GDPR Art. 5(1)(c)): the simulator needs the clinical inputs, not who the person is, and the hospital record already holds identity. Immutability keeps every saved run traceable to the inputs it used (SPEC §3). Erasure and retention will need an audited owner-level purge (REQ-092) | Yes |
| W-58 | Body map: a schematic body (not an anatomical drawing), organs shaded in 5 log steps of one hue; by default the shade compares organs at the chosen time, with "the whole run" as the other choice; the first hour after each dose is flagged | With one scale for the whole run every organ fell in the same step at most times (levels fall about 1000-fold over a day; organs differ a few-fold), so the map told you nothing about where the drug is. The list and the per-organ curve give the actual values | Yes |
| W-59 | Multi-drug regimens: limits of 4 other medicines and 4 enzymes; each medicine is also run alone (paired with "together") instead of every combination; the matrix shows only what the model computes, with the rest as "Not modelled"; the earliest first dose of any medicine sets time 0 | 4 and 4 keep a run near a minute (each extra medicine adds one full Monte Carlo run). Alone and together answer "which medicine causes most of it" without 2^N runs. Writing "Not modelled" instead of a blank or 1.0× avoids an empty cell reading as "no interaction" (H-026). One clock for every medicine keeps the timeline and the curves on the same axis | Raise the limits once runs move to the job queue; add pairwise runs if a clinician asks for them |
| W-60 | The private review demo republishes itself after every push to `claude/phase0-foundations` where all CI checks pass (your decision, 2026-12-14). Pull requests, other branches and failed runs never publish; the publish step still refuses a public Space | You asked for automatic publishing so a refresh shows the latest work. Tying it to a green CI run keeps broken builds off the Space; the private-Space check keeps H-022 in place | Remove the `publish-demo` job from `ci.yml` to go back to publishing only on request |
| W-61 | UI overhaul brief, three open points settled by the brief's own words: IBM Plex Sans and Plex Mono replace Atkinson Hyperlegible; doses show "mcg", never "µg" (display only, the engine and API keep their units); the overhaul stays frontend-only, and nothing in UI_BACKEND_REQUESTS.md is started without your yes. Where the brief and the v1 design rules differ, the brief wins and the matching v1 tests were rewritten, not loosened: text floor 12 px (was 13), colours checked against the token file (was one hue), motion at most 200 ms with no overshoot (was pulse, sweep and rubber band) | Brief §3, §6.3, §0; "the safety rules win" | Yes |
| W-62 | Body map shades now use viridis (brief §3.3) instead of one teal hue. Viridis cannot keep its faintest step 2:1 against the body at both ends, so the M-31 test now requires every organ outline at 3:1 against the body (WCAG 1.4.11) and the value in text, instead of a 2:1 fill | Brief asks for a perceptually uniform viridis/cividis scale | Yes |
| W-63 | Tall Man lettering (brief §6.3) is wired into drug search, but the list holds only the brief's own example pair (hydrOXYzine / hydrALAZINE). The full ISMP and FDA lists exist but I have not checked their terms of reuse, so I did not copy them in from memory (spec rule 1). Needs a sourced list. | 2026-12-14 |
| W-64 | Storybook's own accessibility panel now runs on request instead of on every story, because two axe runs in one page clash. The automated axe pass over every story is the Playwright suite in `apps/web/e2e-storybook`, which runs in CI. | 2026-12-14 |

## Review of W-1 to W-27 (2026-12-10, at your request)

Each decision was checked against the code and tests. All 27 were already implemented; four had gaps, now closed:

| ID | Contribution to the app | Gap found | Now |
|---|---|---|---|
| W-4 | Stops a hidden BSA assumption when using eGFR-type values for dosing | Type did not exist | `vp_units.IndexedQuantity`: X_abs = X_idx · BSA_patient / BSA_ref, reference BSA always explicit |
| W-6 | Lets development continue while questions are open, without risking a release with unanswered ones | No release gate | `vp-placeholders --release` fails on any PendingDecision |
| W-13 | Runs are possible before verifiers exist, but can never look better than grade C | Cap only in docs | `vp_core.grade_ceiling`: rule-based, reason codes for the UI |
| Q5 | "If in doubt, blocked", deterministic and auditable | Only the verdict type existed | `vp_core.DomainRuleTable`: frozen, hashed, unlisted gap = BLOCKED |

Also: canonical hashing moved to `vp_core` so every layer hashes the same way (one implementation, `vp_audit` re-exports it).
The other 23 were checked and kept as they are; each has a test or a CI step behind it (e.g. W-9/W-10/W-11 in `test_db_integrity.py`, W-15/W-16 in `test_resolver.py`, W-18/W-19 in `test_auth.py`).

## Saved patients and runs (2026-12-13)

* Database migration 0006: `patient.patient` (local reference label), `patient.version` (inputs, one immutable row per change, change note required), `sim.run` (request, result, snapshot, grade). UPDATE, DELETE and TRUNCATE rejected by triggers; app role SELECT and INSERT only.
* API `/api/v1/patients`: list, create, read, new version, inputs hash, save run, read run, replay. Login and the patient permissions required; served only with a database, so neither demo can store anything (H-022, H-024).
* A saved run is re-simulated on the server from the stored version, so the stored result is tied to exactly those inputs. The screen then says whether it matches the result on screen.
* Web: Saved patients on Patients (versions, runs, "Check it re-runs the same"), Recent patients on Home, "Save this run" under each doctor-screen result. In the demos each place says saving is off and why.
* Tests: 18 database and API tests (`packages/db/tests/test_patient_store.py`, `apps/api/tests/test_patients_api.py`), 8 browser tests (`apps/web/e2e/saved-patients.spec.ts`). Decision W-57, hazard H-024, requirement REQ-096.

## Body map (2026-12-13)

* Server: the doctor-screen result now carries `tissues`: every organ's 90% band in µg/L (converted on the server, the screen does no unit maths), the organ-to-plasma ratio used, a per-time flag for the first hour after each dose (after the end of an infusion), and a note on what an organ level is. Saved runs now return their stored result as stored, so older runs stay readable as the format grows.
* Screen: "Levels in the organs" under the plasma chart: schematic body, time slider with play, organ list with median and 90% range, legend, and the chosen organ's curve. Keyboard: every organ shape and list row is a button.
* Tests: 5 API tests (`test_clinician_tissues.py`), 1 stored-result test, 9 browser tests (`body-map.spec.ts`) including axe in light and dark. Two older doctor tests were scoped to what they check (the report message, the two plasma charts), because the body map adds a third chart and a readout.
* W-58, H-025.

## Multi-drug regimens (2026-12-13)

* Engine: the interaction run now takes up to 4 other medicines and up to 4 enzymes. Each medicine has its own start time and schedule on one regimen clock, and can act on several enzymes. The victim is simulated without, with all of them, and with each one alone, on the same 1,000 simulated patients. Before changing anything I stored the old engine's results; the new engine gives the same curves and ratios to the last digit for the single-medicine cases.
* Checks: two half doses of one medicine act like one full dose; "together" is at least each medicine alone and at most the static worst case; 10 kinds of impossible input are refused with a message naming the medicine or enzyme (the same enzyme twice, shares of clearance above 100%, a medicine acting on an enzyme not listed, and so on).
* Screen (Simulate, Interactions): add or remove enzymes and medicines, set each medicine's effect on each enzyme, a timeline of every planned dose before running (and of the doses simulated after), an interaction matrix (row: whose exposure changes; column: which medicine changes it; "All together" last), one chart per medicine and per enzyme.
* Example result (made-up values): 2.35× with the first medicine alone, 1.12× with the second alone, 4.21× together (90% of simulated patients: 3.44× to 4.38×), static worst case 5.73×. Together is more than 2.35 × 1.12 ≈ 2.6 because blocking one route of clearance makes the remaining routes matter more.
* A run with two other medicines takes about a minute here (three Monte Carlo runs).
* W-59, A-0042, REQ-097, H-026.

### A saved report that stayed quiet about an impossible input (F-205)

Feeding the doctor screen one impossible number at a time, thirteen of fourteen were
refused before the button would run. The fourteenth, a serum creatinine of 3,000 µmol/L,
runs on purpose: the accepted band is 1 to 5,000 µmol/L, and the box says it is outside
the usual range. The report the run produces does not, and that file is the thing people
save and print. It now carries the same sentence, built on the server from the same
ranges, with no new number invented to do it. The wording lives twice, in the browser and
on the server, so a test reads the screen's copy and compares; changing one word of the
screen's makes it fail, which I checked.

Two things I expected to find and did not: the grade is D, "must not inform any
treatment", at an ordinary creatinine and at an impossible one alike, so there is no false
confidence to fix; and the report already said the eGFR equation's source gives no
validity range and the result is extrapolated.

## Mistakes I made (and fixed)

- **M-68. I ran the gate over a working tree I was still editing, and then believed the
  result.** `tools/tests/test_web_ranges_sync.py` failed in that run because the test read the
  screen asking for a range while the server had not yet been given it: the two halves of one
  fix landed in the middle of the run. It passes on the finished tree. A gate run is only
  evidence about the tree as it stood when each check read it, so from now on the gate runs
  after the editing stops, not alongside it.
- **M-69. I did exactly what M-66 tells me not to, in the other direction.** M-66 was reading
  19 failures as real when the demo API was up. This time I stopped the servers, started the
  full suite, and then started the API again halfway through to probe its arithmetic. The same
  19 tests failed again, for the same reason, and one of my own new tests passed earlier in
  that run only because the API happened to be up when it ran. Two wasted six-minute runs. The
  rule is not "stop the servers before the run": it is that nothing may touch port 8000 while
  a web suite is running. And a test of mine that needs a served range mocks it, rather than
  relying on a server being there.

| # | Mistake | Fix | Lesson |
|---|---|---|---|
| M-1 | Dimension check used `q.check("[]")`, which pint cannot parse for dimensionless | Special-cased dimensionless; caught by test | Test every enum value, not a sample |
| M-2 | A test asserted pint's unit string order (`milligram * hour` vs `hour * milligram`) | Compare parsed units instead of strings | Never assert on formatting that the library controls |
| M-3 | First mypy CI command (`mypy packages/*/src`) failed on module paths | Configured `packages` in pyproject and run plain `mypy` | Run the exact CI command locally before pushing |

| M-4 | ARCHITECTURE §4.1 and PHASE0_PLAN said dosing-critical needs **2 verifiers besides the extractor**, but I told you in chat it's the extractor + **1** independent verifier | Code and docs now follow what I told you (extractor + 1 independent verifier = SPEC's "two-person"). Flagging it so you can choose the stricter version if you prefer | Re-read earlier docs before implementing a rule |
| M-62 | Claimed the model contradicted an observed bioavailability, by crossing the model's p95 clearance with the literature's highest F | Rewrote VALIDATION.md 2.6 and its tests; the real result is agreement to 6% on the median | A constraint made from two distributions' tails is worth far less than it looks; check a value's spread before building on it |
| M-63 | Let the test suite grow until CI killed it: 1,276 tests took 29:13 against a 30-minute limit, and the job was cancelled seconds after the last test passed, which also skipped the demo publish, so two good commits never reached the hosted demo | Measured the suite (the four forked workers earn their keep: 4.61 s against 18.42 s for one; a second pytest on the same runner bought only 17%), then split the API tests across four runners with `vp-shard`. Counting files was not enough: round-robin gave 56, 228, 367 and 546 s, because one file can hold a single 100-second test, so the split balances by each file's measured duration and the four shards now take 242, 215, 224 and 226 s. Guarded by tests that no file can be dropped and that the table is what does the balancing | A green run that finishes at 29:13 of 30 is already failing; watch the margin, not just the colour |
| M-64 | Pushed a CI change whose workflow file GitHub could not parse, because `continue-on-error` is not allowed on a job that calls a reusable workflow; the run failed with no jobs and no logs | Moved the tolerance inside the called workflow, granted the OIDC token the called workflow needs, and wrote a test over the key list that fails on the exact mistake | YAML parsing locally proves nothing about whether GitHub accepts a workflow; test the schema it actually enforces |
| M-65 | Bounded the cost of a run by the length of the window alone, when the work is the window times the patients simulated; it refused a 600-hour settling check that runs 60 patients in under a second | Bounded hour-patients instead, and served the window limit per patient count | Defensible arithmetic applied to the wrong quantity is still wrong, and only an existing test said so: when a limit is added, check it against the cheapest thing it could refuse, not only the most expensive |
| M-5 | Put the test PostgreSQL data dir in the scratchpad; its permissions were reset mid-run and the server crashed | Moved to /var/lib/postgresql/vptest | Keep long-running services out of directories the harness manages |
| M-6 | Committed c0a98fb while ruff still reported an (auto-fixable) import-order error, so CI fails on that commit | Fixed in the next commit | Gate every commit on the full check script (now `tools/check_all.sh`), not on reading output by eye |
| M-7 | The placeholder gate scanned line by line, so a `PendingDecision(` or `UNSOURCED_PLACEHOLDER(` call split over two lines was invisible to CI, which would defeat SPEC rule 1 | Gate now scans whole files; regression test added for multi-line calls | When writing a guard, test it against the formatter's real output, not only one-liners |
| M-8 | My closed-form Bateman reference formula returned NaN (0 · ∞) when elimination is faster than absorption | Symmetric, overflow-free form; property test covers k > ka | Write reference formulas in a numerically stable form from the start and test both parameter orderings |
| M-9 | Two tests I wrote were wrong but never ran green before I described them (loose-tolerance test checked the wrong compartment; tight-tolerance threshold was tied to old settings). I also ran a 25-min test job without a timeout | Tests corrected with the reason written next to them; CI now has a hard timeout | Never report a test as meaningful until it has run; always put a timeout on long runs |
| M-10 | My error estimate divided by the cumulative dose, hiding error on long regimens (N-10). Also an earlier edit left two field docstrings attached to the wrong fields in `SimulationResult` | Normalised by drug in the body; regression test; docstrings fixed | Test quantities on multi-dose regimens, not only single doses; re-read surrounding code after scripted edits |
| M-11 | A chained git command failed halfway, so file deletions and licence changes landed in the wrong commits | Rebuilt the unpushed commits with correct contents before pushing | Stage each commit with one explicit `git add` and check `git show --stat` before pushing |
| M-12 | Demo "probability in target" judged the whole curve after the last dose, washout tail included, so it read 5.8% where the fair figure was 56.6%. A second flaw: on a coarse plot grid the check could miss the exact IV peak and trough (48 h plot gave 0.89, 200 h plot gave 0.925 for the same inputs) | Judge only the last dosing interval; always evaluate at every dose time plus 121 points across that interval; tests: plot length no longer changes the answer, and the result matches a closed-form 10^6-draw estimate within 4 standard errors | Any "probability of X" must state the exact window and be tested against a closed-form case before it is shown |
| M-13 | Three display slips, all caught by looking at live screenshots before committing: (1) I left two placeholder expressions in the first draft of `sobol.py` (`... if False else None`); (2) the sensitivity panel rounded a 0.8% driver to "0%"; (3) the CYP2D6 working read "= >= 0.5" for an unknown copy number. Also the first Sobol first-order estimator was uncentred, giving intervals about 4 times wider than needed | Removed (1) before commit; (2) one decimal below 10%; (3) reads "... >= 0.5", with a test; centred estimator with a shift-invariance test that fails on the old code (A-0013) | Re-read every new file once before running it; screenshot every new UI state, light and dark, before committing |
| M-14 | The two-person rule let **one** person verify a dosing-critical record drafted by AI: the rule only required "verifier is not the extractor", and the extractor was the AI. I had told you the AI can never be one of the two people, so the database did not match what I said. Found in a live test of the new Docker stack | Migration 0005: AI-assisted dosing-critical records need two different people; status is derived, so the earlier single check now correctly reads "1 of 2". Tests for both cases, same-person-twice and dispute reset | When a rule names "people", test it with every kind of extractor, including the AI |
| M-15 | Two slips caught before commit: I put a lint-suppression comment inside an SQL string (it would have broken the migration), and two of my new test expectations were wrong (a search for "cyp2d6 phenotype" also matches the paper's title, by design; one wording changed with M-14) | Suppression moved to config; the test expectations corrected to the intended behaviour, not the code changed to fit them | Check where a comment lands in multi-line strings; when a test fails, decide first whether the code or the expectation is wrong, and say which |
| M-16 | An API test assumed every draft record fits on one page of 100 (`total == len(items)`), and the Evidence page asked for 500 records and would have shown a partial list under the full count once the knowledge base grew. Both surfaced when the reference physiology took the drafts to exactly 500 records | Test now checks the real invariant (total = every draft record, page = min(total, 100)) plus a new test that paging reaches every record exactly once; the page now says "Showing the first X of N" when cut short (e2e test). No production code was wrong, but the page was one bundle away from hiding records | Never write a test whose pass depends on how much data exists; any capped list must say it is capped |
| M-17 | Twice I picked the next log number from a partial search (M-15 earlier, W-40 today) and created duplicates; the second time I also first put the row in the wrong table | Caught before commit both times; renumbered | Take the next number from every row of that table, and check where the row landed |
| M-18 | The doctor screen's first AUC was wrong twice. Single dose: 50 against Dose / CL = 31.5 µg·h/L, because the plot grid was too coarse in the first minutes after the bolus. Repeated doses: 236 against the bound 189.5, because the trapezoid bridged the jump at each new dose | Dense log-spaced points after every dose and a point just before every repeat dose (A-0028); tests for both cases, the repeated-dose one confirmed to fail on the old grid | Check any exposure number against Dose / CL on single and repeated doses before showing it |
| M-19 | Two slips caught before commit: the "check against real patients" card showed the observed clearance as 31.0 ± 9.90 L/h, more precise than the paper prints (31 ± 9.9); and I first wrote Kvitne 2023's pages from memory (1003; PubMed says 981-987) | Card shows values as published; page numbers taken from PubMed | Never print a source value with more digits than the source; take every citation detail from the record, never memory |
| M-20 | Two more slips from this round. (1) When I fixed M-16 I missed a second test with the same flaw: the draft catalog test asked for 500 records in one page, and failed once midazolam took the drafts to 520. (2) The new run object handed raw numbers (times, concentrations) from one module to another; the units lint caught it | (1) The test now pages through every record and checks each appears once; (2) the run object carries pint quantities and each consumer converts explicitly | When fixing a class of bug, search the whole repo for the pattern, not just the file that failed |
| M-21 | The first Bayesian TDM build reported a clearance range about 10 times too narrow on a 3-dose run (90% range 48.6 to 51.3 L/h; the exact posterior gives about 45.8 to 53.5), and its sampler kept only 12 of 1,000 samples. The curvature used a fixed finite-difference step of 1e-4, and the demo solver (rtol 1e-6) leaves noise of about 2e-5 in the objective, which the step amplified by 1/h² = 1e8. My unit tests ran the solver at rtol 1e-10, so they never saw the noise, and the API test only checked that the range narrowed, not by how much. I caught it by running the screen in a browser | Step scaled to each parameter's prior SD (0.05 · ω); new tests use a forward model with solver-level noise (1-D and 2-D against exact integration) and the exact live scenario through the API (ESS must exceed half the proposals). All three fail on the old step | Test numerical methods at the tolerances production uses, not only at tight ones; check a width against an exact value, not just its direction |
| M-22 | CI's web job failed once on the CYP2D6 accessibility test (dark mode): it clicked "the last How calculated on the page" before the CYP2D6 result had rendered, so it sometimes opened another panel and then waited for a closed one. It passed locally, so I had not seen it | The test now waits for the result and clicks the "How calculated" inside it; same fix for a second test with the same pattern; 195 repeated runs pass | Scope locators to the element under test; "the last match on the page" depends on render timing |
| M-23 | First version of the interaction screen measured the AUC ratio over a fixed 24 h after the victim's dose. With a strong inhibitor the victim clears several times more slowly, so the window cut off much of its exposure: median ratio 4.4 where the static model gives 6.1. I had also used the perpetrator's trough as a lower bound for the dynamic ratio, which is wrong for time-dependent inhibition and induction (the enzyme lags the concentration). A later edit then crashed on solver round-off (−2e-12 mg/L) and reported "0% of exposure captured" because a tail at zero was treated as unknown | Window now grows until 99% of a slow patient's exposure is held (A-0033); trough bound removed, replaced by a direction check; round-off at or below solver tolerance reported as zero and larger negatives refused (A-0032); a tail at zero counts as zero. That last fix was itself incomplete: on the live server the round-off came out at +1e-12 (not falling), so the tail still read as unknown and the window ran to its 336 h maximum. Now any value at or below the solver noise floor (atol / venous volume) counts as zero whatever its sign, in a separate function with deterministic tests for both signs. A test also fails if the window is put back to 24 h (checked by mutation) | Check summary ratios against a closed-form or static value before trusting a window; bounds need a proof, not intuition; never branch on the sign of a value at solver round-off, and test such rules with fixed inputs, not live runs |
| M-24 | In the effect-compartment step weight g(x) I swapped the two branches of a guard, so every normal step used x = 1. Also put a check that could never fail into the indirect-response validator, and wrote test units the project's registry does not define (mmHg, an empty unit) | The linear-ramp test, written first, failed (0.276 against 0.0535) before anything was committed; guard fixed, the dead check removed, tests use mmol/L and "dimensionless" | Keep writing the exact-solution test before the code: it caught this one; a step input alone would not have (zero slope) |
| M-25 | When I added the IV infusion route, the doctor screen still gave infusion runs the bolus note ("a brief spike at each dose that is not a real peak", A-0028) and listed A-0028 instead of A-0035. My infusion tests checked the numbers and the headline labels but not the notes. I caught it by reading a real generated report | Note and assumption list now depend on the route; a test checks both routes | When a feature adds a new case, review every text the result carries for that case, not only the numbers |
| M-26 | First TMDD build recorded the output at a dose time before adding that dose (the segment before the dose wrote its end point), breaking the rule used everywhere else that output at a dose time includes the dose. It also silently ignored doses after the last output time | Caught by a test written first (level at the dose time must equal Dose/V); outputs at segment ends are now taken only at the start of the next segment, and a dose after the last output time is refused. I also first set the QSS-vs-full tolerance at a binding speed where the true approximation error is about 5%; I checked that the error falls tenfold per tenfold faster binding (so it is the approximation, not a bug) and turned that into the test | Write the dose-time and limit-case tests first for every new engine, as for the linear one |
| M-27 | I recommended a free Hugging Face Docker Space from memory. Hugging Face has since made Docker Spaces paid (free accounts have a cpu-basic quota of 0); you found it when creating the Space | Checked current docs and forum posts on 2026-12-13; the container work still serves any container host. Hosting choice re-opened (W-55) | Check current pricing and terms online before recommending any paid or free service |
| M-28 | First publish failed: push.sh sent the Hugging Face token as a Bearer header, but Hugging Face git asks for basic auth (token as password) | Found in the Action log; now sends basic auth. The settings and "Space is private" checks had passed | Test an external push path end to end before calling it ready |
| M-29 | I told you the doctor screen "doesn't return" tissue levels yet. It did: every tissue's 90% band was already in the response under `detail.tissues`; only the screen did not show them | I answered from memory of the screen, not from the API code | Read the response model before describing what an endpoint returns. Task #20 became "show them", with the server giving them in the screen's unit |
| M-30 | Two CI web runs (cf17ce8, 977674e) failed and I pushed the next commit without reading why. (1) My P5 check said "Switch to dark mode" wraps. It does not: the check rounded the bottoms of the icon and the text, which sit 0.5 px apart (661.5 vs 662), and on CI they rounded to two different "lines". (2) With no API behind the proxy, Saved patients showed a second red alert ("Bad Gateway") next to the page's own "demo server is not running" alert | (1) A measurement that rounded at a boundary. (2) I tested the saved-patients screens only with the API answering 404, never with no API at all | (1) P5 now waits for fonts, measures only the text and calls it a new line only when the text moves more than half a line; a probe with buttons forced to 90 px confirmed it still catches a real wrap. (2) No answer from the API (network failure, 502, 504) is a quiet line, "could not be reached", with e2e tests for both; any other failure is still an alert. Rule: read a failed CI run before pushing again |
| M-31 | My body-map commit (00e5730) said the organ colour scale was "validated for colour-blind readers". I had not run the validator. When I did, the scale failed: its faintest step was 1.18:1 against the page (1.05:1 against the body fill, light mode) and 1.54:1 in dark mode, so organs with the lowest level nearly vanished | I wrote the claim from intent, not from a check | Re-stepped both themes so every step passes the validator against the page and the body fill (faintest step 2.04:1 and 2.37:1); an e2e test reads the rendered colours and fails if the order or the 2:1 floor breaks (it fails on the old scale). Rule: run a check before a commit message says it passed |
| M-32 | When I changed the interaction request to take several medicines, I ran only the interaction test file; an older infusion test still sent the one-medicine format and failed in the full check (caught before any commit) | That test now sends the new format and checks the same thing (a negligible medicine gives a ratio of 1 with an infusion victim) | When a request format changes, search every caller of that endpoint before running the tests |
| M-33 | The first generated token file used a plain `@theme` block. Tailwind only emits theme variables it sees used in class names, so the body-map shades, which the code builds at run time (`var(--color-seq-N)`), were not defined and the organs lost their fill. The new body-map test caught it before commit; the generator now writes `@theme static`. | Check that a token referenced only at run time is really in the built CSS |
| M-34 | To stop my own preview server I ran `pkill -f` with a pattern that also matched the shell running the command, so the shell was killed and the next check printed nothing. No files were affected. I now stop servers by their process id. | 2026-12-14 |
| M-35 | Two committed component screenshots (the table in dark mode and the 15-drug timeline) were made before my last unit-format and header fixes, so CI compared against stale pictures. CI's renders were right; I copied them in. The timeline story now uses names long enough to wrap on every machine, so font-width differences cannot flip it. I now refresh baselines after the last visual change, not before. | 2026-12-14 |
| M-36 | Commits 5f9f4c5 and 64c6068 failed CI: the new Regimen Builder showed "Could not load the drug list" as an alert, so three older Regimens/HLA tests found two alerts. I had run the suite locally with my demo server up, which answered the drug list and hid it. The message is now a caution status (the user can still add medicines without a model), there is a test for that failure, and I now run the browser suite with no server running, as CI does. | 2026-12-14 |
| M-37 | Automatic publishing to the Space failed on 6c21209: Hugging Face refuses plain-git binary files over about 100 KB, and the snapshot included the Storybook screenshot baselines. They are test files, now left out of the snapshot, and the publish script names any binary over 90 KB before pushing instead of failing at Hugging Face. | 2026-12-14 |
| M-38 | Charts and several labels showed "µg/L" (and "µg·h/L"), against the ISMP rule I had already written into the formatter: the chart printed its unit as passed, and an older helper (`showUnit`) turned the server's "ug" into "µg". No test read the visible wording, so it went unnoticed since step 2. The chart and the helper now go through the ISMP formatter, server sentences are converted for display, and a new rules test scans all visible text (SVG included) on results and what-if for µg/ug, U/IU, missing leading zeros, trailing zeros, qd/qod/cc. Three older tests asserted the old "µg/L" wording; I changed their expectations to "mcg/L" because the wording, not the fix, was wrong. | 2026-12-14 |
| M-45 | My own fix for F-082 (float the context panel instead of letting it take a column from the content) covered the page at 1440 px, so the "Add to timeline" button could not be clicked at all. My live probe caught it before any commit. Where the panel floats it now starts closed and the reader opens it from its tab; it docks only above 110rem, where there is room for both. Rule: after changing how a panel is positioned, click something underneath it at every width in the audit, not only look at the screenshot. | 2026-12-28 |
| M-46 | Cutting the `.vp-context-tab` rule out of `index.css` by splicing text from one selector to the next merged two rule sets inside `@media print`: the selectors that hide the nav, banner and footer when printing lost their `display: none` and took the next rule's `background: white` instead, so a printed report carried the whole app's chrome. Caught by the existing print test, not by me. Rule: never remove a CSS block by slicing between selector names; remove the exact block including its braces, then run the test that covers that media query. | 2026-12-28 |
| M-47 | My own fix for F-094 put the context panel's open tab at the top right of the viewport, where it covered the shortcuts, density and theme buttons at 1024 to 1440 px: the same mistake as M-45, one step later. The toggle now sits in the top bar beside those buttons, where it takes no width from the body column and covers nothing. Rule: a control that must not take layout width belongs in a bar that already exists, not floated over one. | 2026-12-28 |
| M-50 | Moving the age range out of the field label (F-093) left the old label in three specs I did not search: two interaction tests and two whole-body tests failed only in the full run, and the whole-body screen still had the range in its label at all. Both are fixed, and the whole-body age box now carries its range as a hint like every other. Rule: after changing a label, grep every spec and every page for the old text, not only the screen I was working on. | 2026-12-28 |
| M-48 | Writing the F-114 test, I appended it to `packages/units/tests/test_pydantic_types.py`, a file that did not exist: the heredoc created it with nothing but the test and no imports. Nothing was lost (git confirmed the file was untracked), and I gave it a proper header, but an append is not a safe way to reach a file I have not read. Rule: before appending to a test file, check it exists and read its imports. | 2026-12-28 |
| M-49 | The F-114 fix refused NaN with a 422 that FastAPI then could not serialise, because pydantic puts the offending input in the error and NaN is not JSON: the reader would have been sent a 500 for a request the server had already refused in words. The test caught it, not me. The validation handler now writes any non-finite float out as text. Rule: a new rejection path is not finished until a test reads the status code and the body the client would actually receive. | 2026-12-28 |
| M-44 | Changing the organ ramp from viridis to one accent hue broke the visual rule "the scale rises in lightness step by step": a light-mode ramp now runs the other way. I rewrote the rule, not the ramp. That is only right because the fault itself (F-087) overturned it: viridis put its most eye-catching swatch on the lowest band, so colour pointed away from meaning. Rule: when a test fails after a change, say in the commit which of the two was wrong and why, and never touch a test whose rule still holds. | 2026-12-28 |

## Phase 0 status (updated 2026-12-10)
| Task | State |
|---|---|
| P0-01 scaffold, P0-03 CI | Done (CI: lint, format, mypy strict, layer contract, 4 rule guards incl. traceability, tests with Postgres 16, web build + Playwright) |
| P0-02 requirements traceability | Done: `docs/REQUIREMENTS.md` (51 REQs), `vp-trace` builds `docs/TRACEABILITY.md`, CI fails on an untested Done/Partial REQ or a stale matrix |
| P0-04 rule-1 guards, P0-05 units, P0-06 core types | Done |
| P0-07 DB, P0-08 evidence schema, P0-09 verification, P0-12 audit | Done (enforced in SQL; two-person rule for AI drafts, migration 0005) |
| P0-10 KB checks, P0-11 snapshots + resolver, P0-13 sim snapshot | Done (no-CI conflict rule still a pending decision, Q4) |
| P0-14 auth | Done: Keycloak realm, OIDC code + PKCE login in the web app, JWT + RBAC in the API |
| P0-15 data sources | First pass; primary licence texts still to read for several sources |
| P0-16 benchmarks | Done with gaps: ICH M12 read from the primary text; Guest 2011 and EMA PBPK guideline not readable here (VALIDATION.md §4) |
| P0-17 process docs | Done (drafts for review): risk register (17 hazards), REGULATORY.md, MODEL_ASSUMPTIONS.md, ADRs 0001 to 0005 |
| P0-18 API | Done: health, me, evidence catalogue + verification actions, demo endpoints |
| P0-19 web shell | Done; Evidence Library live against the database |
| P0-20 dev environment | Done without Redis and worker (no background job yet; ADR-0002). `tools/dev-up.sh` |
| P0-21 report | Done: `docs/reports/phase0.md` |
| Phase 1 groundwork (ahead of review, W-22) | Linear PK engine, closed forms, NCA, GMFE, Monte Carlo, Sobol, demo pages |

- **M-66. I ran the whole web suite with the demo API still running, and read 19 passes as 19
  failures.** Every one was in the spec file about what the screens say when the API cannot be
  reached: with the demo API up on port 8000 it could be reached, so the notices those tests
  look for never appeared. My own note on how to run that suite says to stop the demo servers
  first. I then spent a six-minute run proving the failures were not caused by my changes, and
  another wondering why CI was green, before checking the one thing the note tells me to check.
  Stop the demo servers before a full run, and when a whole spec file fails at once, suspect
  the harness before the code.
- **M-67. I renamed two labels that were not part of the fault, and a passing test paid for
  it.** The Evidence screen was missing seven source kinds; I added them and also reworded the
  two that were already there, for consistency. That broke a test asserting the old wording,
  and the fix for that would have been to edit the assertion. The wording went back to what it
  was. A fix is scoped to the fault: an improvement that happens to be nearby is a separate
  decision, and one that makes me edit a passing test is usually the wrong call.
- **M-51**: numbered a new fault F-125 when the list already had an unfixed F-125 of its own, so
  two different faults shared a number for one commit. Renumbered the new one F-189, the next
  free number. Rule: read the last `### F-` heading in docs/FAULT_LIST.md and count the headings
  before adding one, rather than counting the ticks.
- **M-52**: wrote the model code before the tests on the vancomycin work, which SPEC §14 asks
  for the other way round. The tests did find a real fault afterwards (the exposure window
  held only one dose where it should have held two), so nothing shipped wrong, but a test
  written after the code is a test shaped by the code. Rule: for a new model, the first file
  in the commit is the test file.
- **M-53**: ran the whole Playwright suite with the demo API still running on port 8000 and
  read 19 saved-patients failures as a regression I had caused. They were the mock-against-real
  server clash of M-36, which I had already written down once: `savesPatients()` asked the real
  /health, which answered honestly that saving is off, so the screens said that instead of the
  unreachable wording the tests mock for. With the server stopped the same specs pass. Rule,
  now a habit rather than a note: `pkill -9 -f "bin/vp-api-demo"` and
  `pkill -f "exec vite --port 5173"` immediately before any full suite run, every time.
- **M-59** (the write-up below was my first diagnosis, and it was wrong; both halves are
  kept because the second only makes sense after the first): trusted a local visual run to
  speak for CI. The sort-button fix passed the
  Storybook baselines here every way I ran it, including a clean rebuild and a frozen
  install with CI's own command, and still failed in CI, where the columns moved and a
  patient name was truncated. The cause: this container forces Playwright onto the
  Chromium it already has (Chrome for Testing 158), while CI installs the one Playwright
  1.63 ships, and the two hand out a fixed table's spare width differently. The fix was to
  stop depending on that: the sort button keeps its own text width instead of `w-full`, so
  nothing about the column depends on how the surplus is shared. The lesson is that a
  visual baseline passing here is evidence, not proof, and that layout which leans on a
  table's leftover width is the kind that will differ.

  That fix did not work: CI failed again with the same 21051 pixels, so `w-full` was never
  the cause. What the two CI runs did establish, with the run on the commit before them,
  is that moving the cell's vertical padding onto the button is what moves CI's columns,
  for a reason I could not reproduce here and so cannot state. The answer was to stop
  trying to change the button's box at all. The target grows instead: an absolutely
  positioned overlay inside the button covers the header cell, out of flow, so it cannot
  change any measurement in any browser. A click on the corner of the cell now sorts it,
  which a test checks, and the whole cell being clickable is better to use as well. The
  measuring test counts an overlay a control owns as part of its target, which is what a
  finger meets. Second lesson, the useful one: when a fix cannot be reproduced locally,
  prefer the change that cannot have the effect by construction over the one that merely
  does not have it here.
- **M-58**: wrote a database test that could only pass where there is no password. The new
  migration test took its URL from `str(engine.url)`, and SQLAlchemy masks the password as
  `***` when it renders a URL, so CI failed with "password authentication failed for user
  postgres" on a URL my test had built. Worse, my first attempt to reproduce it locally
  "passed" both with and without the fix, and I nearly concluded the diagnosis was wrong:
  the local cluster was started with `--auth=trust`, which ignores passwords entirely, so
  it could not tell a right password from `***`. Two rules. Take the URL from the fixture,
  never from `str(url)`. And a local server that stands in for CI has to check passwords:
  `tools/pg_local.sh` now uses scram over TCP with a password, and with that the old code
  fails two tests and the fix passes three.
- **M-57**: nearly wrote up a fault that was my own test. Six fast clicks on Simulate sent
  six 1,000-patient runs, which I read as a missing guard against overlapping runs. The
  clicks were `click({ force: true })`, and force ignores `disabled`: the button does
  disable itself while a run is in flight, and it aborts the previous run besides. Clicking
  the way a person can, without force, sends one request and the next five are refused.
  Rule: never use `force` when the question is what a user can do. Force answers a
  different question, and it answers it wrongly.
- **M-56**: fixed one value where a class of values was wrong. A CI log said one draft's
  source kind was a word the database refuses; I corrected that word, pushed, and the next
  run failed on the column beside it for exactly the same reason (F-200). Both sides kept
  their own copy of each word list and nobody had compared any of them, so the one typo was
  a symptom and the class was "every shared vocabulary". Rule: when a mismatch between two
  copies of the same list turns up, do not fix the instance. Name the class, write the
  check that walks all of it, and let the check find the rest. Here that was
  `test_draft_vocabularies.py`, which found the second one in a second and would have found
  it before the first push.

## How to check this work
- CI: GitHub → Actions, branch `claude/phase0-foundations`.
- Locally: `tools/check_all.sh`. It ends with `GATE OK:` when everything passed, and says
  so when the database tests were skipped.
- The 88 database-backed tests skip unless a PostgreSQL 16 is reachable, and CI does not
  skip them, which is how F-200 got through twice. One command starts a throwaway one:

      source tools/pg_local.sh && uv run pytest -q
      tools/pg_local.sh stop

  On your Mac it needs `brew install postgresql@16` once. The cluster holds nothing: the
  tests make their own databases in it and it is thrown away. No real data goes in it. It
  asks for a password over TCP, as CI's server does, so a test that mangles its own URL
  fails here instead of two pushes later (M-58).

## Phase 1 progress (2026-12-10)
- Whole-body perfusion-limited PBPK engine (liver and kidney elimination, IV and first-order oral), exact checks against the well-stirred liver, renal clearance, F = Fa·Fg·Fh and partition equilibrium.
- Sourced reference adult body: 464 draft records (Schlender 2016, Hurtado 2012, Wayson 2018) extracted by a re-runnable script; volumes and flows for both sexes, 30 to 100 y; masses sum to body weight within 1%, flows to cardiac index × BSA within 2%.
- Simulate page, "Whole body" tab: reference body + user-typed drug values, Monte Carlo bands for plasma and every tissue, formulas shown, log axis. Grade D with four reasons; hazard H-018.
- Still to do: individual scaling (A-0023), Kp prediction (blocked, below), segmented GI (A-0018), permeability-limited tissues, probe-drug validation, creatinine → GFR wiring in the whole-body tab.

## Phase 1 progress (2026-12-11): doctor screen and midazolam
- First sourced drug model: midazolam IV, 20 draft records from Björkman 2005 (fu, B:P, CL_u,i per kg liver, Kp for 13 tissues, measured in rat and adjusted for human fu as the paper describes) and Kvitne 2023 (observed IV clearance 31 ± 9.9 L/h, n = 33). Every value carries its table locator; none is verified.
- Doctor screen (Simulate, default tab): about 8 inputs, no drug value typed. Headline ranges (5th to 95th percentile of 1,000 simulated patients), the published clearance beside the predicted one, and a fold-out with every value, its source, the formulas and the assumptions. Grade D with four reasons; hazard H-019.
- First check: predicted plasma CL 31.5 L/h (reference female 30 y) against 31 L/h observed, fold 1.02 (VALIDATION.md 2.1). Not a validation: one summary number and probably not independent.
- Creatinine now drives GFR (CKD-EPI 2021, de-indexed with the reference body's BSA).

## Phase 7 progress (2026-12-11): Bayesian TDM
- MAP Bayesian estimation (`vp_uncertainty/bayes.py`) with combined additive and proportional assay error, Laplace interval and SIR posterior sampling; checked against exact integration (VALIDATION.md 2.2).
- Doctor screen: optional "Measured drug levels" section. Shows clearance before and after, the updated curve with the levels as dots, headline ranges after the update, each level's fit in assay SDs, and warnings (H-020).
- Fixed M-21 (interval 10 times too narrow on repeated doses) before commit.
- Still to do: below-LLOQ levels, priors on more than clearance (needs sourced spread), full MCMC option, clinical TDM validation.

## Phase 4 progress (2026-12-11): routes

- **IV infusion** on the doctor screen and the expert tabs (A-0035). Same dose gives the same total exposure as a bolus (within 2%), and three infusions give three times one. A level drawn during an infusion is flagged.
- **Route registry** (A-0036): all 24 SPEC §7.3 routes, each modelled or blocked with a reason. The doctor screen lists the blocked ones.
- Nothing here is validated: the other 21 routes need their own models and sources.

## Phase 7 progress (2026-12-11): report and what-if

- **Reproducibility snapshot** on every doctor-screen result (A-0037): bundle hashes, code commit, solver, seed and samples. The same request gives an identical response (tested).
- **HTML report**: patient, regimen, results with 5th to 95th percentiles, the chart, grade and reasons, notes, assumptions, every source and the snapshot. No scripts and no network loads, so it can be saved or printed to PDF.
- **What-if compare**: keep a run as scenario A, change something, run again. It shows what changed, both sets of results and both charts on one scale, and does not pick between them.
- Found and fixed M-25 (infusion runs carried the bolus note) by reading a real report.

## Phase 6 progress (2026-12-11): document import

- **FHIR R4 and CSV import** with clinician review (A-0038). Each field shows where it came from (resource and path, or CSV row) and the raw text. Units are converted or refused, never assumed. Stale, undated and future-dated values are flagged, and conflicts (two weights; "no known allergies" against a listed allergy) are shown at the top.
- **Review rules are enforced on the server**: every critical field needs a decision, each conflict keeps one value, and blocking values must be edited or rejected. Nothing is imputed.
- **Creatinine in mg/dL is refused**, not converted, because creatinine's molar mass isn't in the knowledge base yet.
- **The doctor screen fills sex, age and creatinine** from the reviewed file and lists medicines, so the clinician can check the checklist against them.
- **Not built:** PDF, OCR, DOCX and CDA. In demo mode the review log isn't stored.
- **W-53:** the assessment date is pre-filled with today's date, visible and editable. The staleness threshold has no default.
- **W-55:** a hosted review demo on a **private Hugging Face Space** (you chose the free option A, 2026-12-13; **re-opened**: Docker Spaces are no longer free, M-27). One container serves the web app and the API (`deploy/space/`, `vp-hosted-demo`); it only starts with `VP_HOSTED_DEMO=1`, shows a red "never enter real patient details" banner, and is published from committed code only by `deploy/space/push.sh`. Risk H-022.
- **W-54:** LOINC codes are used as identifiers. I haven't checked the LOINC licence yet; it needs confirming before any release (DATA_SOURCES).

## Phase 8 progress (2026-12-11): biologics structure

- **TMDD model** for biologics (A-0039): the full Mager & Jusko form and its quasi-steady-state approximation. Tests check:
  - that it matches the exact one-compartment solution when there's no target;
  - mass balance on random systems;
  - that clearance falls with dose;
  - that QSS converges to the full model.
- **Drug-class registry** (A-0040): biologics are "structure only". No biologic has sourced values, so nothing runs for a patient.
- **Not built:** FcRn, the SC route, immunogenicity.

## Phase 5 progress (2026-12-11): HLA hypersensitivity check

- **HLA check** on the Regimens page (A-0041): carbamazepine and oxcarbazepine rows from the CPIC 2017 guideline (doi:10.1002/cpt.1004), copied word for word with the table named.
- **Pending:** abacavir and allopurinol. Their CPIC tables are not in PubMed Central, so no rule is shown rather than one from memory.
- **Special populations (Phase 3) stay blocked:** renal and hepatic impairment, pregnancy and children need sourced effect sizes that aren't on record yet. Ages outside 30 to 100 are already refused.

## Hosting (2026-12-13): private Hugging Face Space

- One container for the web app plus the API (`deploy/space/Dockerfile`), started by `vp-hosted-demo` only when `VP_HOSTED_DEMO=1` is set (W-55, H-022).
- **Phone layout:** the menu now sits above the page on narrow screens; before, it took half a phone screen and pages spilled off the edge. Tests check that every page fits a 390 px wide screen.
- **Publishing:** the GitHub Action `deploy-space` runs only when the `space-deploy` branch is pushed. It reads the Hugging Face token from a GitHub secret (never seen by me) and refuses to publish unless the Space exists and is private.
- Checked here by rebuilding the container's steps in a clean copy and running a full midazolam simulation at phone size: 4.3 s, no console errors. Docker itself is not available in this container, so the first real build happens on Hugging Face.

## Design pass (2026-12-13): the 27 UI rules

- New design system, documented rule by rule in `docs/DESIGN_SYSTEM.md` (W-56): tinted
  neutrals, teal signal colour, Atkinson Hyperlegible fonts, instrument-style readouts with a
  range bar, staged result arrival, trace sweep, rubber-band crosshair, sticky action bar on
  phones, progress bar with a seconds counter, link-preview image and icons.
- Charts now draw at their real pixel width, so chart text stays at least 13 px on a phone
  (before, a 720-wide drawing was shrunk to about half size on a phone). Axis ticks read
  10,000 instead of 1.00e+4. The "Median" label follows the line when it leaves the plot.
- While a new run is going, the previous result stays visible but dimmed and labelled as the
  previous result (H-023), instead of disappearing.
- Automated checks: 34 browser tests in `e2e/ui-rules.spec.ts` (sideways scroll, text size
  including chart text, one-line buttons, focus ring, svh, motion properties, reduced motion,
  colour hues, urgency words, meta tags, axe after motion) and a gate check that colour values
  live only in the token file (`vp-lint-web-colours`).
- Found by the new checks and fixed: Tailwind was generating a `transition` utility from words
  in a test file (test files are now excluded from the class scan); button and fold
  transitions ran under reduced motion; axe saw low contrast mid-animation (tests now run with
  reduced motion and check axe again after motion settles).

## UI overhaul step 2 (2026-12-14): design tokens

- `apps/web/src/design/tokens.json` is the single source for colour, type, spacing, radius,
  shadow, motion and layout sizes; `uv run vp-tokens --write` generates `tokens.css`, which
  resets Tailwind's own scales so only the tokens exist.
- CI: `vp-tokens --check` (stale CSS, or any of 41 listed colour pairs below WCAG 2.2 AA in
  either theme) and `vp-lint-web-tokens` (replaces `vp-lint-web-colours`; also rejects off-scale
  type sizes, radii, weights, shadows, off-grid spacing, arbitrary values and literal sizes in
  CSS). Every existing screen was moved onto the tokens mechanically, so both pass with no
  exceptions list.
- IBM Plex fonts, Lucide icons (ISC licence), a Compact density setting (`data-density`), an
  8-colour chart palette without red or amber, viridis for the body map.

## UI overhaul step 3 (2026-12-14): component library

- Storybook 11 (`pnpm storybook`, `pnpm build-storybook`) with a theme and density switch.
  Components in `apps/web/src/ui`: Quantity, QuantityRange, ConfidenceBadge, SeverityAlert,
  PatientBanner, EvidencePopover, ProvenanceField, DataTable (virtualised, sort, resize, pin,
  keyboard rows, CSV), RegimenTimeline (zoom, drag or arrow keys to move a dose, Enter to edit),
  UncertaintyChart (thresholds, dose markers, 2.5th to 97.5th band, shared crosshair, small
  multiples, PNG/SVG/CSV download), InteractionMatrix ("Not assessed" shown differently from
  "None found"), DrugSearch (generic, brand, class or code; Tall Man), JobProgress, EmptyState,
  Skeleton, plus the existing BodyMap.
- `pnpm e2e-storybook` (new CI step): every story passes axe in light, dark and compact with no
  console errors, matches its reviewed screenshot (50 baselines, 2% pixel tolerance), and nine
  interaction tests cover the components with behaviour.
- Fixed while reviewing the screenshots: units with powers now read "1.73 m²" (was "1.73m^2"),
  the minimum-effective line is dotted so it is not confused with the target-window edges, and
  table headers no longer wrap.
- The token lint now ignores comment lines (it flagged the word "rounded" in a doc comment).

## UI overhaul step 4 (2026-12-14): app shell

- One sticky header holds the research-use label, a 44 px top bar (product mark, breadcrumbs,
  Search with Ctrl or Cmd+K, shortcuts, density, theme, login) and the 36 px patient line
  (`src/ui/PatientBanner`, fed by pages through `useBannerPatient`).
- The menu collapses to an icon rail with tooltips (button or `[`); the right context panel
  opens when a page puts content in it (`ContextPanelContent`), resizes by drag or arrow keys,
  and hides with `]`. Both choices and the panel width are remembered in the browser.
- Command palette (cmdk): every screen with its `g` key, new simulation, theme, density, menu,
  panel, shortcuts. `?` lists every shortcut. Single-key shortcuts never fire while typing.
- Footer: decision-support notice, research use, KB and model, API state, and save status
  ("Unsaved changes" also makes the browser ask before leaving).
- The background watermark is fainter (opacity 0.035); the readable research-use label is
  unchanged and now stays on screen while scrolling.
- Tests: `e2e/app-shell.spec.ts` (10 tests: sizes, breadcrumbs, palette and shortcuts with axe,
  `g` keys not firing in fields, rail persistence, density, sticky header, save status).
- Not wired yet (step 5): pages filling the banner, context panel and save status.

## UI overhaul step 5a (2026-12-14): results workspace

- The doctor screen's result is now a workspace (brief §8 item 5): a run header (drug and route,
  report and compare actions, confidence badge with its reasons, simulated-patient count,
  reproducibility snapshot), the key-metric strip, an alerts list, the plasma chart with one
  marker per dose, the body map, and tabs for measured levels, the real-patient check and the
  full working. Every value and source from before is still on screen or one tab away.
- Alerts say plainly that no QT, organ-toxicity or dose-limit checks exist yet, so "no alert"
  cannot be read as "safe". Kidney-equation flags and TDM warnings are shown as warnings.
- The context panel ("Why this result") holds the kidney formula and source, the assumptions
  used and a link to the full working. The patient banner shows the simulated patient (age,
  sex, eGFR with its method) and says weight, liver and allergies are not recorded.
- A new result scrolls its header to the top, below the sticky header (`scroll-padding-top`),
  and takes focus.
- New `src/ui/Tabs` (WAI-ARIA tabs, arrow keys, Home and End) with a story and test.
- Tried and dropped: chart and body map side by side on wide screens. The main column is
  capped for line length, so both became cramped; they stay stacked.
- Tests: `e2e/results-workspace.spec.ts` (header, alerts, dose markers, banner and tabs,
  heading below the sticky header, context panel, axe in light and dark, comfortable and
  compact). Before and after: `docs/ui-audit/before/02-doctor-healthy-adult__*` and
  `docs/ui-audit/after/02-doctor-healthy-adult__*`.
- No backend change needed.

## UI overhaul step 5b (2026-12-14): Regimen Builder

- `/regimens` is now the Regimen Builder (brief §8 item 4): drug search over the drug models,
  "Other medicine (no model)" for anything else, one row per medicine (dose with an explicit
  mg or mcg unit, route, number of doses, interval, first-dose time, infusion length), the
  dose timeline for every medicine, and a live pre-check in the context panel.
- Switching mg and mcg converts the value and says so ("Converted 2.5 mg to 2,500 mcg");
  doses are shown exactly as typed, never rounded to significant figures.
- Routes a drug model cannot take are grouped apart; choosing one is flagged with the model's
  reason. Remove has Undo. Nothing is pre-filled.
- Pre-check: warnings stay open (no model, blocked or unmodelled route, same medicine twice);
  info stays folded with its count (brief §6.1): fields not entered, drug pairs not assessed,
  no dose-limit data, allergies not checked. Nothing silent reads as "safe".
- A complete single intravenous regimen goes to Simulate with "Simulate this regimen"; the
  doctor screen fills the regimen fields only and says so; patient fields and the checklist
  stay for the clinician. Anything else names why it cannot go yet.
- The static interaction calculator moved into an expert fold on the same page; the HLA check
  stays below.
- Not done, needs data or a later step: drag a whole schedule (a single dose drag moves the
  first-dose time), site picking on a body map (injection sites have no models yet), real
  interaction cells (UB-6 and curated DDI data).
- Tests: `e2e/regimen-builder.spec.ts` (8 tests, axe light and dark). Before and after:
  `docs/ui-audit/before/01-empty-regimens__*`, `docs/ui-audit/after/04-regimen-builder-three-drugs__*`.

## UI overhaul step 5c (2026-12-14): Patient Builder

- A section progress strip (Body, Kidney, ECG, Genetics) stays under the sticky header and
  counts what is entered ("2 missing", "complete", "not entered, optional"); each item jumps to
  its section. It also says which SPEC sections are not in the builder yet (conditions,
  allergies, current medicines, pregnancy and lactation, lifestyle) instead of hiding them.
- The derived-physiology column stays in view on wide screens; grades use the confidence badge
  with its reasons.
- The banner shows the patient being built (age, sex, weight when typed, eGFR with its method
  once derived) and says what is not recorded.
- Safety fix (brief §6.4, audit Critical class): switching the creatinine unit used to keep
  the number and read it in the new unit (70 µmol/L became 70 mg/dL). It now clears the value
  and names the old one. It does not convert, because no conversion factor is sourced in the
  knowledge base (rule 1).
- Clear has Undo.
- Layout fix for every page: `main` had `overflow-x: auto`, which made it a scroll container,
  so nothing inside could stick to the page. It is now `overflow-x: clip`; wide tables keep
  their own scroll wrappers.
- Not done: soft plausibility blocks ("680 kg, did you mean 68 kg?") need sourced plausible
  ranges; the backend's validity-range checks still block or flag out-of-range values.
- Tests: `e2e/patients.spec.ts` (+4: unit switch never reinterprets, progress, banner, undo).
  After: `docs/ui-audit/after/05-patient-builder-healthy-adult__*`.

## UI overhaul step 5d (2026-12-14): Import Review

- Progress: "N of M reviewed" with a bar, above the table.
- Keyboard review (brief §8.3): focus a row, then J/K (or arrows) move, A accepts, R rejects,
  E opens the edit fields with focus in "New value". Keys never fire while typing in a field,
  and the app-wide "?" list now includes them.
- Conflicts stay pinned at the top; each conflicting field id is a button that jumps to its
  row, and conflicting rows say "in conflict" in words, with a side bar.
- Every check names its level in words (Blocking, Warning, Note), never colour alone.
- Edit fields have visible labels (New value, Unit, Reason for the change) instead of
  placeholders.
- Denser rows: the decision is one line on wide screens; confidence sits under the source
  locator; dates no longer break.
- Compact mode bug found by the new axe test: click targets were sized in grid units, which
  shrink to 3 px in compact, so the decision radios fell to 18 px (WCAG 2.2 needs 24). A new
  token, `--spacing-target` (24 px in every density; `min-h-target`, `min-w-target`), is
  generated from tokens.json and used for these targets here and in the HLA panel.
- Not done: the PDF viewer with highlighted boxes (UB-5: import reads FHIR and CSV only, with
  no page or box positions).
- Tests: `e2e/import.spec.ts` (+4: progress, keyboard flow, conflict jump, labelled edit
  fields; axe now light, dark, comfortable and compact with an edit open),
  `e2e/regimen-builder.spec.ts` (+1: drug list failure is a caution).
  After: `docs/ui-audit/after/06-import-review-conflicts__*`.

## UI overhaul step 5e (2026-12-14): Compare

- Compare is now a page of its own: scenario A and the latest run are shared between Simulate
  and Compare (kept in this browser tab; the page says a reload clears them). With nothing to
  compare it says what is missing and links to Simulate.
- Each scenario shows its drug and dose, grade badge with reasons, number of simulated
  patients and snapshot ID.
- Results table: A and B as median (5th to 95th percentile), plus "B against A" in words with
  an icon: "Ranges overlap", "B higher: ranges do not overlap" or "B lower". A note says this
  compares two ranges and is not the range of the change for one patient.
- Not done, by design: ΔAUC, ΔCmax and a difference chart with uncertainty. Subtracting
  percentiles of two separate runs does not give the percentiles of the difference; that needs
  paired runs on the same simulated patients (UB-8).
- Changing more than one input at a time gets a caution: the change in results cannot be put
  down to one of them.
- Charts: one concentration scale, one time axis (new `xMaxAtLeast`: a longer B no longer gets
  a different x axis; past its own data a chart shows no readout), one crosshair, and one log
  switch for both (new controlled `log` prop), starting on log so the bolus spike does not
  flatten the curve.
- Real check with the demo engine: tripling the dose triples every median and range in this
  linear model, AUC_B / AUC_A = 96.1 / 32 = 3.0.
- Tests: `e2e/compare.spec.ts` (10 incl. axe light/dark, comfortable/compact), ISMP rules test
  in `e2e/ui-rules.spec.ts`, `ismpText` unit test. After:
  `docs/ui-audit/after/07-compare-dose-1-vs-3-mg__*`.

## UI overhaul step 5f (2026-12-14): Evidence Library

- The table now loads every record, page by page (500 per request, up to 2,000), instead of
  the first page only. With 520 records the old page showed 500 and said nothing.
- New filters: "Kind of source" (label, paper, guideline, and so on, each with its count) and
  "Dosing-critical only". They only switch on when the whole list is loaded; otherwise they
  are greyed out with a note, so a filter never hides records it has not seen.
- Uses the shared DataTable: sticky header, sort, CSV download, pinned first column. Columns
  are ordered Parameter, Status, Value, Dosing-critical first, so Status (the safety column)
  stays visible at 1440 px with a record open.
- Detail drawer: opens from the parameter name, moves focus to its heading, closes with Escape
  or the Close button, and shows the status chip and "N of 2 people" under the heading.
- Not done, needs the backend (UB-12): a "has a conflict" filter.
- Tests: 6 new in `e2e/evidence.spec.ts` (paging to 520, facets with counts, facets off on a
  partial list, keyboard drawer, sort and CSV, axe in compact with a record open), 15 in all.
  After: `docs/ui-audit/after/08-evidence-midazolam-record-open__*`.

## UI overhaul step 5g (2026-12-14): Validation

- New Validation page (was a placeholder). It states up front that no drug model is validated
  yet and every result is capped at grade D, then shows:
  - the pass rules with their formulas (fold error, GMFE) and thresholds from Q10;
  - each drug model from the server with status "Not validated", studies "None yet", GMFE
    "Not available";
  - a drug x route coverage table: simulated routes say "Simulated, not validated", blocked
    routes say "Blocked" with the server's reason (icon plus words, never colour alone);
  - an empty state for predicted against observed, linking to the Doctor screen's one-number
    clearance cross-check, and saying that is not a validation.
- No chart with invented points on the page. The new `PredObsChart` (log axes, identity line,
  dashed 2-fold band, optional 1.25-fold band, focusable points with tooltip, table view) is in
  Storybook with points labelled as a made-up example, ready for real data (UB-13).
- The page's thresholds are copied from `acceptance.py`; `tools/tests/test_web_acceptance_sync.py`
  fails if they drift apart.
- Tests: `e2e/validation.spec.ts` (9: status never "validated", rules text, coverage with
  reasons, empty state, load error, axe light/dark x comfortable/compact), 5 sync tests.
  After: `docs/ui-audit/after/09-validation-no-studies-yet__*`.

## UI overhaul step 5h (2026-12-14): Reports

- New Reports page (was a pointer to Simulate): a print preview of the latest run on A4 or US
  Letter, built in the browser from the same result and the same formatter as the screen, so
  every number reads exactly as it did there (a test reads the screen's headline and finds each
  value in the report). "Print or save as PDF" prints only the sheet: no menu, banners, toolbar,
  chart buttons or footer; `@page` takes the chosen paper size.
- The sheet carries what SPEC §11.3 item 10 asks: research and decision-support lines, grade
  with every reason, patient, regimen, results with 5th to 95th percentiles, peak note, the
  plasma chart (log scale), alerts, notes and the clearance cross-check, measured-level update
  when present, assumptions, the citation list and the full reproducibility snapshot.
- The sheet stays white in dark mode (new `.vp-light` token scope; it is paper).
- The results screen gets a "Print report" link next to the existing download.
- The server's downloadable HTML report still writes "ug/L" and trailing zeros ("60.0 yr").
  That is backend code, so it is UB-14 for your approval; the page says so beside the button.
- Real run (female, 45 y, creatinine 70 µmol/L, midazolam 1 mg IV): screen and report both show
  5.29, 0.0265 and 32 for the three medians; the A4 PDF is 3 pages.
- Tests: `e2e/reports.spec.ts` (11: empty state, same numbers as the screen, every section,
  ISMP scan, paper width 210 mm and 8.5 in plus the `@page` rule, print media shows the sheet
  only, white in dark mode, link from results, axe x 4). After:
  `docs/ui-audit/after/10-report-midazolam-1mg-a4__*`.

### Mistake M-39: trailing zeros on the results screens
- What: eight places formatted numbers with `toPrecision`/`toFixed` instead of the shared ISMP
  formatter, so the screens could show "6.30", "18.0 to 47.5", "4.20×", "0.0%" and, for big
  chart readouts, "1.23e+3". The ISMP test missed it because it only flagged a trailing zero
  when the unit sat in the same text node, and here the unit is in the next element.
- Fix: Doctor, Interaction, Regimens (DDI result), BodyMap, SavedPatients, BandChart readout,
  WholeBody and the sensitivity percentages now use `formatNumber`. The ISMP rules gained
  "number on its own ending in zero" and "exponent notation"; the checker moved to
  `e2e/fixtures/ismp.ts` so the Reports test uses the same one.
- Six test expectations had the wrong forms written into them ("18.0", "4.30×", "4.20×",
  "3.10× to 4.90×", "38.0 to 45.0", "0.0%", "5.50×", "5.70×"); they now expect the ISMP forms.
  This corrects what the tests demanded, it does not loosen them.
- Rule for next time: every number on screen goes through `ui/format.ts`; no `toPrecision` or
  `toFixed` for display.

## UI overhaul step 5i (2026-12-14): Patient list

- The Saved patients list on the Patients page is now the shared table: sortable columns
  (natural order, so "Bed 4" comes before "Bed 12"), newest first by default, sticky header,
  CSV download. Search by reference or by who saved it, with matches highlighted, and an
  "Only patients with saved runs (N)" filter; when nothing matches it says so and offers one
  button to clear both.
- Opening a patient shows the record beside the list instead of below it: focus moves to its
  heading, Escape or Close shuts it. Runs in the record show the grade badge (icon and words)
  and plain route names ("intravenous bolus", not "iv bolus").
- Home's "Recent patients" is unchanged (five newest, links into the list).
- One route-name list now serves Validation, Reports and the patient record (`ui/routeNames.ts`).
- Not done, needs the backend (UB-15): last simulation and risk flags per patient in the list.
- Tests: 7 new in `e2e/saved-patients.spec.ts` (search and filter, sort and CSV, open and close
  with focus, axe light/dark x comfortable/compact with a record open), 18 in all. After:
  `docs/ui-audit/after/11-patient-list-record-open__*` (made-up patients, mocked list: the demo
  has no patient database).

## UI overhaul: brief §10 screen order done
All nine screens in the brief's order have had their pass: Results, Regimen Builder, Patient
Builder, Import Review, Compare, Evidence, Validation, Reports, Patient list. What is still open
needs the backend (UB-1 to UB-15 in `docs/UI_BACKEND_REQUESTS.md`, waiting for approval) or
data (validation studies, more drug models).

## PDF lab report import (2026-12-14, UB-5, you asked for it)
- **Reader:** `vp_ingest/pdf_text.py` reads the text layer of a lab report PDF with pdfplumber
  0.11 (MIT; pulls in pdfminer.six (MIT), pypdfium2 (Apache-2.0/BSD-3) and Pillow (MIT-CMU)).
  PyMuPDF was avoided because it is AGPL, which does not fit the proprietary licence (Q9).
  reportlab (BSD) is a dev-only dependency, used to make test PDFs and the example file.
- **What it reads:** serum creatinine, weight, height, sex and date of birth, each with its
  page, box and line. Rules are in A-0043; the hazard is H-027.
- **API:** `kind: "pdf"` with the file as base64 (up to 10 MB, 20 pages). The import response
  adds page images (PNG, 150 dpi) and a box per value. Still stateless; nothing stored or logged.
- **Screen:** "Load made-up lab report (PDF)" or upload a `.pdf`. The page sits above the
  review table with zoom (fit, 150%, 200%) and stays pinned while the rows scroll. Clicking a
  box selects its row; moving between rows moves the highlight on the page.
- **Example:** `apps/web/public/examples/made-up-lab-report.pdf`, written by
  `uv run python -m vp_tools.example_lab_pdf` (a test checks it matches the generator). It
  includes a urine creatinine and an eGFR line (not read) and an older creatinine with its own
  date (a conflict to resolve).
- **Checks:** 23 reader tests, 2 API tests, 8 browser tests (incl. axe light and dark).

### Mistake M-40: what I told you about mg/dL creatinine in a CSV
When you asked how to submit your own blood results I said a CSV row with code 2160-0 and
unit mg/dL would work. It does not: the import blocks creatinine in mass units, because
converting needs creatinine's molar mass and that is not a sourced record yet (A-0038). The
same holds for PDFs. I should have checked `checks.normalise` before answering. Correct
advice: convert by hand (µmol/L = mg/dL × 88.4) and type it, or edit the value on the review
screen.

### Mistake M-41: I read a trimmed test summary as green
I ran the browser suite with `--reporter=line 2>&1 | tail -40` and read "220 passed" off the
end. `tail` had thrown away the failures; when I ran the same suite with the whole output
kept, 15 doctor-screen tests were failing and had been for several commits. The cause was
mine too: when I moved the age range out of the field's label and into the sourced hints
under the box, I did not update the eight specs that look the field up by its old label.
Fixed by updating those specs and by always writing the reporter's output to a file and
grepping it for the failure count, never tailing it.

### Mistake M-42: a scripted edit put the same CSS block in twice
My insertion of the new field styles into `apps/web/src/index.css` matched twice, and the
second copy landed inside `@media (prefers-reduced-motion: no-preference)`, splitting the
`.vp-btn, .vp-input { transition: ... }` rule. The result was
`.vp-btn, .vp-stale { opacity: 0.6 }`: every button on every screen was at six-tenths
opacity, which axe caught as a 2.86:1 contrast failure on the keyboard hint in the header.
Fixed by removing the duplicate and checking that every rule it carried is still present
once. Lesson: after a scripted insert, read back the region and count the occurrences.

### Mistake M-43

I ticked F-060 ("Enter starts an 80-second run that cannot be cancelled") after adding a
Stop button to the Doctor screen, but the fault names the Interactions tab, and neither the
Enter guard nor a Stop button existed on any of the three expert forms. A tick on a fault
list is a claim that a reader cannot check without re-testing, so a half-fix ticked is worse
than one left open. From now on: before ticking, grep for the control the fault asks for on
every screen the fault names, not only the one I was looking at.

## Phase 7 progress (2026-12-28): the first published drug model

A screen where the clinician types only a patient and a regimen, and every pharmacokinetic
number comes from a published study instead of a box on the form. Simulate → "Published
model".

- **Vancomycin**, from Wei et al. (2022, Front Pharmacol 13:1005791, CC BY), read in full
  through PubMed Central and extracted record by record with a table or equation locator on
  each: `kb/drafts/poppk_vancomycin.json`, 18 records.
- **Covariate scaling as printed**: CL = 7.98 L/h × (eGFR/115.2)^0.80 × (weight/70)^0.30, and
  × e^0.13 when mannitol is given with it. The categorical term is new in `vp_drug.population`
  (`PatientFact`), and the app refuses to run until the clinician answers yes or no: there is
  no default, because a default would be a number nobody typed (SPEC rule 6).
- **The eGFR the model was fitted to**, not the one the app reports elsewhere: a separate
  equation function reproducing the paper's Equation 4 exactly as printed, including the two
  places where its arithmetic differs from the CKD-EPI 2009 equation it cites (A-0046).
- **Refusals instead of extrapolation**: age 18 to 89 years, weight 37.5 to 130 kg, eGFR 3.52
  to 244.48 mL/min, all the study's own measured ranges; the oral, bolus and intraventricular
  routes blocked with a reason each.
- **Checked against the pharmacist's own sum**: AUC over a day = the day's dose / clearance,
  262.8 against 263.0 mg·h/L. The regimen in that check (1 g every 12 hours) leaves this
  population below the published target, which is the paper's own finding.
- **What it will not pretend**: the central volume was fixed by the paper at 60.2 L from a
  study this project has not read, and that is said on the screen, in the grade reasons and in
  the assumption. Every result is grade D, single source, nothing verified by a second person.
- **The drugs that are not here** are listed with the reason each was left out: aminoglycosides
  and the carbapenems on licence (CC BY-NC), two other vancomycin models for publishing no
  covariate ranges, digoxin, theophylline and lithium for having no usable source yet.
- New hazards H-028 to H-031; new assumptions A-0045 and A-0046; REQ-101 moves from Partial to
  Done.
- Still to do here: a second person to check all 18 records against the paper, Jing et al. 2020
  to be read for the fixed volume, and validation against measured levels in another
  population before this model is worth more than grade D.

## Phase 5 progress (2026-12-29): the effect screen

What the library already had, and still has: sigmoid Emax, an exact effect compartment and
the four indirect response models, each checked against the closed form it comes from
(`packages/pd`, A-0034). What it did not have was any way to use them: no endpoint, no
screen, and no sourced drug PD model.

Two of those three are now done.

* `POST /api/v1/demo/pd` runs the pharmacokinetics through the same Monte Carlo the other
  expert screens use, then puts every simulated patient's concentration curve through the
  effect model and takes the percentiles of the EFFECT, not the effect of the percentiles.
* The **Effect (expert)** tab on /simulate asks for the regimen, how the body handles the
  drug, and the effect model: a direct sigmoid Emax, or one of the four indirect response
  models, optionally driven by an effect compartment rather than the plasma.
* The effect's unit is a label the reader writes, never a unit the registry parses (A-0047).
  The registry holds only SI and exact definitional conversions on purpose, and its
  fingerprint is in every reproducibility snapshot, so adding "mmHg" or "score points" to
  satisfy a text box would change that fingerprint for every past run. The arithmetic runs
  dimensionless and the label travels beside the numbers.
* The band is said, beside the result, to be the pharmacokinetic spread only: the effect
  model's own constants are one set of numbers the reader chose, so the band is "this effect
  model over patients who differ in clearance and volume", not "the uncertainty in the
  effect". Claiming otherwise would be the most tempting lie this screen could tell.
* One shared compartmental builder now serves both the simple-model screen and this one
  (`vp_api/pk_builder.py`), rather than two copies of the same regimen arithmetic.

What is still missing is the third thing, and it is the one that matters: **no drug in the
knowledge base has a sourced pharmacodynamic model**, so every result on this screen is
grade D on the reader's own numbers, and says so in two places. Finding an open-access
source with a drug's E0, Emax, EC50 and their published variability is the same research
effort the vancomycin model took, and it is the next piece of Phase 5.

Checks: 22 new endpoint tests (`apps/api/tests/test_pd_api.py`), 21 new browser tests
(`apps/web/e2e/effect.spec.ts`), axe clean in light and dark, no sideways overflow at
390 px.

## Phase 5 continued (2026-12-29): the first sourced effect model, and the first layer-2 check

The effect screen above runs on numbers the reader types in, which is why every answer there
is grade D. The gap it named -- no drug in the knowledge base has a sourced pharmacodynamic
model -- is now closed for one drug.

**The model.** Mepolizumab on blood eosinophil count, from Pouliquen et al. 2015
(doi:10.5414/CP202446, PMID 26445140, PMC4647865, CC BY 2.5). Two-compartment PK with an
indirect response model I on the eosinophil count: the drug inhibits production, not loss.
Eighteen records in `kb/drafts/poppkpd_mepolizumab.json`, each with the table and row it is
printed in. The literature search covered five candidate papers; three others reached a ship
verdict and I blocked all three, with the reason for each in `vp_drug.pd_specs.BLOCKED`
alongside five more. Warfarin was blocked because its paper writes "Dose" without saying
whether that is the racemic dose or the S-enantiomer half of it, and the two differ by a
factor of two in every concentration the model predicts. Depemokimab was blocked because
every parameter sits in supplementary tables I could not read.

**The screen.** Simulate > Published effect. It asks for a patient and a schedule and
nothing else: there is no parameter box, because there is no parameter the reader should be
typing. It lists all 17 numbers with the table each comes from and whether a second person
has checked it (none has yet, which is why the grade is C and not higher), refuses a patient
outside 18 to 63 years or 42 to 160 kg before anything is sent, and names the eight drugs
that are NOT modelled with the reason each was left out, so a reader who expects one can see
why it is missing.

**The first layer-2 check.** Everything in this project up to now has been layer 1: does the
code solve the equations it says it solves. `apps/api/tests/test_published_pd_validation.py`
asks a different question. At 75 mg into a vein every 4 weeks the model leaves 0.204 of the
starting eosinophil count at week 12; the paper's own week-12 analysis reports 0.14. That is
a fold error of 1.46, inside the 2-fold criterion (Q10). The Validation page now says so, and
says in the same breath that one comparison of one effect in one study is not a validation
set, that no GMFE is reported from it, and that nothing in it is a measured blood level.
`tools/tests/test_web_layer2_sync.py` fails if the page's figures drift from the test's.

Mistake noted: **M-54**. I drew the per-patient baseline with a hand-rolled
`rng.lognormal(mean=-0.5*sigma**2, ...)`, which makes the published value the *mean* of the
draws. NONMEM's `theta*exp(eta)` and the paper's `%CV = 100*sqrt(exp(omega^2)-1)` footnote
both make it the *median*, and the project's own `LogNormal.from_uniform` already had that
right. The simulated baseline came out 0.633 instead of 0.710, an 11% error in every
prediction, and I caught it only by checking the p50 at t=0 against the paper. Rule: never
hand-roll a distribution the project already has; if a published parameter is a typical
value, it is a median.

Checks: 13 model tests, 22 endpoint tests, 4 validation tests, 20 browser tests on the new
screen, 1 on the validation page, 4 sync tests. Full gate green; 441 browser tests and 18
Storybook baselines pass.

## Mistake M-55 (2026-12-29): a test that passed because a server was up

The Interactions case of `apps/web/e2e/interrupted-run.spec.ts` mocked
`**/api/v1/demo/interaction`. The screen calls `/api/v1/demo/clinician/interaction`. The
mock therefore caught nothing, the run went to the real demo server I had left running on
port 8000, and the test passed on that server's genuine slowness. Run with no server, as CI
runs it, the request failed at once, there was no run in flight to interrupt, and the test
read the resulting error as the interruption it was looking for. The full suite caught it;
I had read the earlier three-pass run as proof and moved on.

This is the third time this trap has caught me (M-36, M-53), so the rule is now sharper
than "stop the server first":

1. Stop the demo API and the dev server before every suite run, including single-spec runs
   while writing a test. A test written against a running server is a test of the server.
2. A spec that mocks an endpoint asserts that the request went out, with
   `page.waitForRequest`, before it asserts anything about what came back. A mock that
   catches nothing is silent; a missing request is not.
3. The URL goes in the spec copied from the `fetch(` line in `src/sim/*.ts`, not typed from
   memory of what the route is called.
4. Read the suite's own summary line, not the shell's exit code: the harness reported exit 0
   for a run whose last line said `1 failed`.

The same run also found a second thing worth keeping: the Interactions example cannot be
filled without the drug list from the server, so the spec now mocks
`/api/v1/demo/clinician/drugs` too.

## Two guards added after the CI run (2026-12-29)

The CI run that followed those commits found two things the local gate could not, and both
now have a check that fails in the right place.

**Draft vocabularies that had drifted from the database's (F-200).** Two columns, one
fault, and the first fix was a plaster that the next CI run exposed.

`kb/drafts/patient_equations.json` gave the levetiracetam label `"kind": "label"`; the
source table takes `fda_label`. I corrected the draft, pushed, and CI failed again one
column over: every record in `kb/drafts/reference_intervals.json` has
`entity_type: "reference_interval"`, which `parameter_record` did not take, so the whole
reference-interval knowledge base had been unimportable since the day it landed.

The shape of it was the same both times: each side kept its own copy of a word list and
nobody had compared them. `source.kind` was five words on the model against nine in the
database; `entity_type` had `reference_interval` on the model and not in the table, and
`transporter` and `other` in the table and not on the model. The importer passes both
through untouched, and locally the database tests are skipped, so a draft that no
database would accept passed every check here.

**What I should have done the first time**, and the mistake to not repeat: when a
mismatch like this turns up, do not fix the one value. Ask what class it belongs to and
check the whole class at once. Fixing `source.kind` alone cost a second CI run and a
second hour to find out what one test would have said straight away.

Migration `0007_entity_types` adds `reference_interval` to the table, and the model gains
`transporter` and `other`, so both lists now match word for word; nothing is removed, so
no stored row becomes invalid. `packages/evidence/tests/test_draft_vocabularies.py` walks
every list the two sides share, compares each in both directions, and reads the database's
out of the migrations: the upgrade half only (a `DOWNGRADE` holds the list being undone)
and anchored on the table, because `kind` is a column on three tables and one of them
takes only `clinician`. Both real mismatches were put back one at a time and seen to fail
it.

**A browser test that passed on a real server (F-201, M-55).** Described above. The new
`vp-lint-e2e-routes` reads every API-shaped string in the browser tests and every API path
the app has a literal for, resolving paths built from a base constant such as
`${BASE}/${id}/runs`, and fails on a mock that matches none of them. It found a second one
immediately: `regimen-builder.spec.ts` mocked `/api/v1/routes` for an app that calls
`/api/v1/demo/clinician/routes`. Both guards were seen to fail on the real mistakes before
being committed, and `tools/tests/test_lint_e2e_routes.py` checks the guard itself.

## Another tester pass (2026-12-29)

Drove the app as a person would rather than as a test would: walked every route, pressed
what is there, and typed what a tired person types.

**Clean**: all nine screens and the 404 page, with no console error, no failed request and
no sideways overflow at 1280 px.

**F-202, the file import is on the screen nobody looks on.** Someone who asks "where do I
put my blood test PDF?" opens Patient builder, which takes measurements by hand and says
nothing about reading a file; the home page even described that screen as "typed in or
imported from a FHIR record". The only file input in the app is on the doctor screen.
Patient builder now names what the reader accepts and links to it, and says plainly that
the preview does not read files. The import itself stays where it is: it fills in a run,
and the builder stores nothing, so moving it would make a file look saved.

**F-203, a decimal comma became a ten-fold dose.** Typing `2,5` in Dose gave `25`, and the
browser reported it valid with `valueAsNumber` 25, so nothing downstream could tell.
`88,4` gave `884`. Most of the world writes a decimal comma. This is the worst kind of
quiet mistake and it was in every numeric box in the app.

The first fix made it worse, which is worth writing down: turning the comma into a point as
it is typed gave `5`, because a number input cannot hold `2.` at all. The working version
catches the comma before the browser sees it, keeps what was in the box, and lets the next
digits be the fraction, with a note underneath saying a comma was read that way. Nine
browser tests cover it on the doctor screen's real boxes, including `,5` as 0.5, `2,`
standing as 2, and a comma left waiting not turning a later number into a fraction.

## A measuring pass, and one fault that was mine (2026-12-29, later)

**Not a fault, and worth recording as a mistake (M-57).** Six fast clicks on Simulate sent
six 1,000-patient runs, and I was about to write that up. The clicks used
`click({ force: true })`, and force ignores `disabled`. Clicked the way a person can, one
request goes out and the next five are refused; the button also aborts any run still in
flight. The app was right and the test was wrong.

**F-204, eighteen targets under 24px.** Measured every focusable element on every screen
rather than looking at them: eight links in Home's screen table at 54×18, both breadcrumb
links, seven radios and boxes whose labels were 20px high, and the link to Simulate that
F-202 had just added. Nothing looks wrong and all of them work with a mouse; on a phone an
18px-high link takes two or three tries. One shared rule, `.vp-hit`, gives 24px of hit area
without changing the text size, and goes on the label of a radio rather than the input,
because the label is the target. A browser test now measures the lot on every screen and
fails with the list; taking the rule away makes it report 28.

Then eleven more, found by running the same measurement against the app with its real
server up: the first test runs with no API, so it had only ever measured empty screens.
Evidence's seven column-header sort buttons were 20px high and Validation's four footnote
markers were 17x20, the worst of them, and the test passed throughout. A second test mocks
one record and one drug so both screens render their tables and measures them populated.
The sort buttons needed care rather than a minimum height: giving them one moved the
columns, growing the ID column by about 50px and truncating a patient name that used to
fit. The visual baseline caught it, which is what a visual baseline is for. Moving the
header cell's own vertical padding onto the button gives the same target without touching
a single horizontal measurement, and both baselines are unchanged pixel for pixel.

A column resize handle stays at 8px on purpose, because a 24px one would cover the sort
button beside it; WCAG 2.2 AA 2.5.8 allows that under Essential, and a third test presses
the arrow keys and checks the width really changes, so the exemption is earned.

Keyboard-only: 45 stops on the doctor screen, every one visible and every one with a focus
ring, and the skip link is 145×36 once focused.

## The body in 3D (2026-12-29, later)

You asked for a 3D human body in the UI, minimalistic and clinical, and said plainly not to
make it AI slop. So the first decision was what the body should be a picture *of*.

**What it is.** A reconstructed scan volume: a wireframe of horizontal cross-sections with
the organ volumes inside it. That is the visual language of a CT or MRI reconstruction, which
is how clinicians already see a body, and it is derived rather than decorated. It also avoids
the two things it could have been. A shaded mannequin would have been a lie: it would imply
the model knows this patient's build, and it does not. The PBPK reference individual is one
30-year-old European male, 176 cm and 73 kg (Hanke et al. 2018, doi:10.1002/psp4.12343), and
the body on the screen is him, not the patient in the form. A glowing blue hologram would
have been the other thing, and it is on every stock medical dashboard there is.

**Three choices that are not taste.** The camera is orthographic, because a perspective
camera makes the near leg bigger than the far one and two organs of the same size must look
the same size wherever they sit. Nothing is lit, because a shaded surface implies a lamp in
the room, and a gradient across an organ would read as a gradient of concentration, which the
model does not predict: each tissue is one well-stirred compartment. And the scene draws only
when something changes, with no idle loop, so the panel costs nothing while it is being read.

**What it never does.** It does not carry a value on its own. Every median and every 90%
range is still in the list beside it, all eleven tissues, in both views; a test counts them.
The flat diagram is one click away and is what a browser without WebGL gets, with the button
disabled and a line saying why. Turning works from four radio buttons, so the arrow keys turn
the body without a pointer, and dragging is the addition rather than the only way in.

**One honesty fix that changed the picture.** Four of the eleven tissues, muscle, fat and
bone, are spread through the body and have no one place. The first version drew a permanent
blob for each, which states a location the model does not have, and they cluttered the figure
badly. They are now drawn only while the reader has picked them, with a line saying the shape
is a stand-in and not where it is. The seven organs that are where they are drawn carry no
such warning.

Four faults found and fixed while building it, F-206 to F-209, all of them from looking at
renders rather than from a test: hairline contours, a stripe ladder instead of a body, organs
banded like barrels, and a body that vanished whenever skin held the lowest level.

**On the one test I had to throw away.** I wrote a check that the canvas was not blank by
reading its pixels, and it reported zero, because WebGL clears its drawing buffer once the
frame is composited. I replaced it with a comparison of two screenshots across a turn, which
passed. Then I emptied the scene to see it fail, and it passed again: it was measuring
nothing. What it reads now is what the renderer reports it submitted, exposed on the panel as
`data-drawn`, which is also worth having in devtools when the picture looks wrong. Emptying
the scene turns `88,872 triangles in 16 calls` into `0 triangles in 0 calls`, and the test
fails, which I checked. Three.js adds about 170 KB to the page, so the view is loaded only
when it is opened.

## The first observed data the project has (2026-12-29, later)

Everything in the knowledge base so far is a model *parameter*. To say anything about how
accurate this app is, you need measurements to compare predictions against, and there were
none. There are now twelve, for midazolam, in `kb/drafts/observed_midazolam_pk.json`.

**Where they came from.** Hanke et al. 2018 (doi:10.1002/psp4.12343) is open access and its
supplementary Table S4a lists seven midazolam study arms with observed AUC and Cmax. PMC
refused the supplement to an automated download, with a captcha; Europe PMC served it.

**How the extraction was checked, before anything was written down.** A wide table read with
`pdftotext -layout` fails by sliding a column, and the failure is silent. So the page was
re-extracted in raw reading order as well, and then every row was reconciled arithmetically:
the table prints Pred, Obs and Pred/Obs, and the printed ratio only comes out right if both
columns were read correctly. All fourteen ratios reproduce. Recomputing the paper's own GMFE
from the two columns gives 1.2742, range 1.0188 to 1.5193, against the printed 1.27, range
1.02 to 1.52. A column read the wrong way round could not do that.

**Then one of the four original studies turned out to be readable.** Heizmann et al. 1983 is
free in PMC as PMC1428091. Its PDF is behind the same captcha, but the seven page scans are
not, so they were fetched and read. Every Heizmann value Hanke reported is confirmed from the
original: AUC 550 after 0.15 mg/kg intravenously, 188 after a 10 mg tablet, 437 after 20 mg,
and peak concentrations of 137.8 and 263.8 ng/ml. Those five records now cite the original
rather than the compilation, and carry what the compilation did not: the standard deviations,
every individual subject's value, and the actual doses given, which make the mean intravenous
dose 10.132 mg and the group's mean weight 67.5 kg instead of a guess inside a 55 to 77 kg
range. One honest detail: the six values behind the 20 mg arm average 436.5 and the paper
prints 437. The record keeps 437, because that is what the source states, and says so.

Finding Hanke faithful on all five values that could be checked is also the best evidence
available that the other seven rows are faithful. It is not proof of them, and they say so.

**A rule I ran into and did not route around.** The draft schema refuses a record whose value
was not read in the primary text unless it carries two independent secondary sources. I had
one. The way through was not to weaken the rule but to be accurate about what was read: the
seven remaining rows cite Hanke, whose own table was read verbatim, and their notes say
plainly that the measurement originates with a study that has not been read. That is the same
convention the existing `midazolam.fu` record uses for a value Bjorkman took from his own
reference. The gate that actually matters is not in the knowledge base: no row counts toward
any accuracy claim until the validation runner says it may.

## Mistake M-60 (2026-12-29): I typed two PubMed IDs from memory and two were wrong

The observed-data bundle went in with five sources. Four of their PubMed IDs I wrote from
recall rather than resolving them, and two were other people's papers:

* Smith 1981 I gave as PMID 7238564. That is *Human pharmacokinetics of tolfenamic acid* by
  Pentikainen, Neuvonen and Backman. The right one is **6116606**.
* Gorski 1998 I gave as PMID 9728894. That is *Inhibition of chlorzoxazone metabolism ... by a
  single ingestion of watercress* by Leclercq, Desager and Horsmans. The right one is
  **9728893**, one off.

Both DOIs happened to be right, which is what made it look fine. The IDs were caught only
because a second database, digitising the same studies, printed different ones and I checked
who was right. Both are fixed, and all four were then confirmed against PubMed.

This is the exact failure this whole project is built to prevent, committed by me, in the file
whose entire purpose is provenance. An identifier recalled rather than looked up is an
invented number: it points somewhere, it looks plausible, and nothing about it reads as
uncertain. **The rule from here: no identifier, PMID, DOI, PMCID or accession, is ever written
from memory. It is resolved first, every time, even when it feels certain.** The project
already applies that to values; it now applies to the things that say where values came from.

## The seven values I could not read in the original are now confirmed anyway (2026-12-29)

Four scouts went looking for a second source. The useful find was the Open Systems Pharmacology
community observed-data database, a public workbook digitised from original papers. It was
downloaded and its PK-Parameter sheet read here, not taken on trust, and it gives the same
number for every one of the seven values that came from Hanke's table: Gorski's 127, Smith's
190.3 and 112.6 and 135.6 and 60, Chung's 49 and 23.

What matters more than the agreement is that it is not a copy. For each value it also records
the kind of average and how it scatters, which Hanke's table never prints: Smith's intravenous
AUC carries an SD of 49.2, Gorski's an SD of 61. A transcription of Hanke could not have
produced information Hanke does not contain. The two are separate readings of the same papers.

It also corrected something. Chung's 49 and 23 are **geometric** means with ranges of 22 to 103
and 9 to 41. Hanke's table presents them in the same column as everybody else's arithmetic
means, unlabelled. Comparing a prediction to a geometric mean as though it were an arithmetic
one is a real error, and only the second source showed it.

So the position now: five of the twelve read from the original paper, seven confirmed by two
independent digitisations of originals nobody here has read. None of them is a single
unchecked number.

## The oral route, opened (2026-12-31)

The oral route was blocked from the start, for a good reason: predicting an oral dose needs a
bioavailability, and inventing one would have been the worst kind of plausible number. It is
open now, on three records read from primary texts rather than fitted:

| Value | Figure | Source | What makes it awkward |
|---|---|---|---|
| `f_abs` | 1.0 | Gorski 1998, urinary 1'-hydroxymidazolam | None: absorption into the gut wall is complete |
| `F_gut` | 0.57 | Paine 1996, anhepatic intraduodenal extraction 0.43 | 5 subjects, during transplant surgery; the ONLY published gut term that is not a residual |
| `ka` | 3.18/h | van Rongen 2015 Table 2 | Fitted in a one-transit-compartment model, not a plain depot |

Bioavailability is then `F = f_abs x F_gut x F_hep`, and the liver term is NOT multiplied in:
it emerges from the engine's own gut-to-liver flow, so the oral route inherits the clearance
the intravenous route was validated on instead of carrying a second adjustable one (A-0050).
Checked, not assumed: the simulation's own AUC ratio is 0.337 against the analytic 0.338.

**What it costs to be honest about it.** Three oral arms joined the validation set and the
oral group does NOT meet acceptance: 2 of 3 within 2-fold against the 90% required, with
Heizmann's 20 mg arm out by 2.05-fold. That could have been hidden three ways, and all three
were available: exclude the arm, raise the gut term until it fits, or quote one blended GMFE
across both routes (1.539, which reads much better than 1.659). Instead acceptance was split
per route group, which SPEC 7.3 and 10 already required, the failure is reported in the
result a prescriber reads, and the cause is named: the model is linear while Heizmann measured
bioavailability rising 31 to 72 percent across 10, 20 and 40 mg. Written up in
docs/VALIDATION.md 2.7.

**The trap worth keeping in mind.** `ka` comes from a different absorption structure, so it
cannot be trusted on its own terms. It does not need to be: exposure is insensitive to it. A
test divides the absorption rate by eight and finds AUC unchanged within 2% while Tmax moves,
which is both why the AUC validation stands and why Cmax and Tmax after an oral dose are not
claimed as validated. That test has a guard test of its own, because an assertion that
something did not move is vacuous if the fixture never moved it (F-212).

## The interactions screen, on the oral route (2026-12-31)

Opening the oral route left the interactions screen quoting the wrong bound. Its static
cross-check is a clearance ratio, right for a dose into the blood, too small for one by mouth,
because an oral dose passes the liver first and its AUC turns out to depend on intrinsic
clearance alone:

    AUC_oral = F_gut . f_abs . Dose / (fu_b . CL_int)      so      AUCR_oral = 1 / f
    AUCR_iv  = CL(CL_int) / CL(CL_int . f)                 with    f = sum(fm . a) + 1 - sum(fm)

The screen showed 4.96 beside its own answer of 5.83, under a sentence promising the answer
would sit below it (F-216). The bound now follows the route and holds everywhere: oral 7.65
against 8.40, intravenous 4.78 against 5.31.

What is still missing is named rather than fixed: the gut wall is held fixed, so inhibiting an
enzyme that also sits there is under-predicted (A-0053, F-217). The warning says which way the
error runs and appears in the warnings list, not in small print. It is raised for inhibition
only, because induction pushes an oral dose the other way.

## The interactions screen could not reach the oral route (2026-12-31)

The screen sent `iv_bolus` whatever the drug offered, so the oral work above was unreachable
from the UI (F-219). Its tests could not catch it: the file held a fourth private copy of the
drug list that had drifted to one route, so a one-route screen looked right. It now reads the
drug's own routes, uses the shared fixture, and offers the infusion duration an infusion needs.

While there, one route had two names depending on the screen: "IV bolus" on the timeline,
"Intravenous bolus" on the doctor screen, from three separate tables (F-220). The registry is
now the only place a route is named, on the server and in the web app, held by a test that
every route a timeline shows is a name the registry gives.

## A course the app accepts but cannot answer (2026-12-31)

Driving the oral route by hand with awkward numbers, 200 doses six-hourly simply hung: no
refusal, no result. Nothing was wrong with the request. The window limit was one year and the
course came to 1,218 hours, so every bound passed and the engine set about nine minutes of
work for a server that is given five.

Measured on this container, 4 workers and 1,000 samples:

| doses | window | time | seconds per simulated hour |
| --- | --- | --- | --- |
| 1 | 24 h | 6.89 s | 0.287 |
| 4 | 42 h | 14.93 s | 0.355 |
| 12 | 90 h | 37.14 s | 0.413 |
| 24 | 162 h | 69.10 s | 0.427 |
| 48 | 306 h | 130.92 s | 0.428 |

So, once the fixed set-up is paid for, time = 0.43 s x window for those 1,000 patients. My
first cap was on the window alone, and the gate caught it: a 600-hour settling check that runs
60 patients and costs under a second was refused. What is solved is one system of equations
per sampled patient over the whole window, so the cost goes with the product:

    time         = SECONDS_PER_HOUR_SAMPLE x window x samples
    budget       = SIMULATION_BUDGET_S = 100 s  (a third of the 300 s request timeout)
    work allowed = budget / SECONDS_PER_HOUR_SAMPLE = 100 / 0.00043 = 232,558 hour-patients

    window allowed = work allowed / samples
                   = 232 hours (9.7 days) at the doctor screen's 1,000 patients
                   = 3,875 hours at the 60 of an engine check

The mistake is worth keeping in view: the first version was defensible arithmetic applied to
the wrong quantity, and nothing but an existing test would have told me.

A tighter bound is not the right answer, though, only the honest one for tonight. For a
regimen at a fixed interval in a linear model the course does not need integrating dose by
dose: the concentration after n doses is the superposition of n shifted single-dose curves,

    C(t) = sum over i of C1(t - t_i)

so a 50-day course costs one 24-hour solve plus arithmetic. Whether the model is linear
enough for that is a question about CL_int: if intrinsic clearance does not depend on
concentration, which is the assumption the engine already makes, superposition is exact and
the two must agree to solver tolerance. That is worth doing, and it has to be done with a
test that compares it against direct integration on a course short enough to integrate, not
on the strength of the argument above.

## Two figures that contradict each other, both right (2026-12-31)

Still driving the interactions screen by hand. Set the victim's dose 5,000 hours after the
other medicine's course and it answers: AUC ratio 1.00, 1.00, 1.00, and immediately below it a
screening cross-check of 7.28. A clinician reading that has no way to pick.

Neither figure is wrong. With kdeg = 0.03 /h the enzyme's recovery time constant is

    1 / kdeg = 33 h

and the last perpetrator dose is at 108 h, so by 5,000 h the activity is 1.000 to machine
precision and a ratio built on it is exactly 1. The cross-check is a different question: the
worst case at the other medicine's highest unbound level, which happened 4,892 hours earlier.
Two true answers about two moments, printed as though they were about one.

The screen now says which moment each describes, and the gap, when every enzyme is within 2%
of baseline at the victim's dose and the screening figure is itself plainly an interaction.
What makes this one worth recording is that the screen already had a timing warning, for an
enzyme still changing in the hour before the victim's dose, and it was silent here: at 5,000
hours nothing is changing. Settled and suppressed look identical to a derivative.

## The Hugging Face Space is gone (2027-01-01)

You asked for the legacy publish job to go, so it has. Removed: the `publish-space-legacy` job
in `ci.yml`, the `deploy-space.yml` workflow it called, the whole `deploy/space/` build context,
and `open-on-phone.html`, the QR-code page whose code pointed at the dead Space URL.

Three things had to survive the deletion, because Cloud Run reuses them:

* `apps/api/src/vp_api/hosted_demo.py` is the one-container entrypoint both hosts used. Its
  docstring named Hugging Face; it now names Cloud Run. The module itself is unchanged.
* `VITE_HOSTED_DEMO=1`, which draws the "Online demo with made-up data" strip, is set by the
  Cloud Run Dockerfile as well, so the banner still appears. Only the comment in
  `Watermark.tsx` pointing at `deploy/space` needed moving.
* REQ-094's evidence column said the control was a private Space. It now says what is actually
  true: an unlisted URL with no login, where the banner is the control, because the demo holds
  no real data.

One thing is deliberately left: the `HF_TOKEN` secret in the repository settings. Nothing reads
it. It is worth deleting, and a token nobody uses is a token nobody notices has leaked, but it
is yours and the subscription could come back, so that is your call and not mine. The docs say
where it is.

While editing `tools/tests/test_deploy.py` to drop the deleted workflow from its parametrized
list, I found one of its own reason strings still asserting that `--cpu-boost` "is free". That
is the claim F-224 corrected a commit earlier: the flag is billed at the boosted rate for the
whole startup. The test still requires the flag, which is right, but the justification beside
it was false and would have taught the next reader the wrong thing. Fixed.

## Blocked / waiting for you
- Make the GitHub repo private (Q9; only you can change visibility).
- Second-person check of the 18 mepolizumab records against Tables 1 to 3 of Pouliquen et al. 2015 (Q3). Until that happens the published effect screen is capped at grade C.
- Someone who can read the supplemental equation image `intjclinpharmacol-53-1015-E1.jpg` of PMC4647865, which would close assumption A-0048.
- Verifiers (Q3): until two qualified people check records, every result stays at grade C or below.
- Expert review: Q7 quality scale (pharmacologist), Q10 thresholds against regulatory practice, risk register (Clinical Safety Officer), REGULATORY.md (regulatory specialist).
- Primary texts I could not read here: Guest et al. 2011 (DDI acceptance limits), EMA PBPK reporting guideline PDF. A PDF from your library login would unblock both.
- **Kp prediction (Phase 1) is blocked on paywalled sources.** Rodgers & Rowland 2005 (J Pharm Sci 94:1259) and 2006 (J Pharm Sci 95:1238) give the method and the tissue composition data; neither is in PubMed Central. Tried open alternatives on 2026-12-10: Pearce et al. 2017 (PMC6186149) and a 2019 DMD microsomal-partitioning paper (PMC6750188); PMC holds front matter only for both. Until a PDF arrives, Kp stays a user-entered value in the expert tab. Midazolam gets round it with Kp published in Björkman 2005, so its validation can start once concentration-time data are digitised; the other probe drugs need either published Kp sets or the prediction method. Fitting Kp to the observed data would not be a validation.
- Lawyer review of the proprietary LICENSE before any sale.
- CPIC abacavir (doi:10.1038/clpt.2014.38) and allopurinol (doi:10.1002/cpt.161) guideline PDFs: needed to load those HLA rules.
- Q11 to Q13 (stack deviations, web shell in Phase 0, coefficients as KB records) were built as proposed; say if you disagree.

## An optimisation I measured and threw away (2026-12-29, later)

CI failed one browser test out of 466: play through time reached 18 of 24 hours inside its
10-second timeout. The cause was real and mine, the 3D body redrawing on every step.

My first fix was to render at one device pixel per CSS pixel while the picture moves, which is
the standard trick and sounded right. It made no difference at all: 5,471 ms before,
5,707 ms after. The cost is vertex-bound, not fill-bound, so dropping resolution buys nothing.
I reverted it rather than ship an optimisation I had measured as useless, which is exactly the
sort of plausible-sounding change this project is supposed to refuse.

What was left was an honest timeout: 10 seconds was calibrated when the body map was an SVG,
and the 3D view costs more on a machine with no graphics card. The assertion is unchanged,
only the patience, and the measurements are in the test beside it.

The alternative, thinning the contours until a software renderer keeps up, would have traded
the still picture people actually read for a number in CI. Not worth it.

## The Validation screen stopped being a placeholder (2026-12-29, later)

It said "No study data have been digitised yet", which had been true that morning and was not
true by the afternoon. A page that says nothing has been checked, when something has, is as
wrong as one claiming a validation it has not done, so it now shows the comparison.

Three things were worth the extra work:

* The endpoint and the CI test go through one `compare` and read one baseline file. The
  baseline moved out of `apps/api/tests/` and into the validation package, because production
  code reading a test fixture is the wrong way round, and because two readers of one number
  must not be able to read two files.
* The page reports the *direction* of the error, not only its size. GMFE takes absolute
  values, so three predictions all a third low score what three scattered either side score.
  A test demonstrates that those two cases give the same GMFE, which is the argument for
  reporting bias separately.
* What was left out is on the page with a reason for each. Every oral arm is absent because
  bioavailability for midazolam is not in the knowledge base, and an arm quietly missing is
  how a validation set flatters itself.

The banner still says no drug is validated, because none is. Three arms of one drug on one
route meet Q10's 90% on a set too small for that number to mean what it means at scale.

Two things the screenshots caught that the tests did not: the y-axis top label was clipped to
",000" because the left margin was narrower than a four-digit number, and the reference-body
sentence ran into the AUC formula above it. Both fixed. Worth saying that the axes component
also had a sentence claiming every point sits below the line of agreement, which is true of
these three and would have quietly become a lie with a fourth; it is now read off the points.

## Mistake M-61: I left CI red for five commits and fixed the wrong thing first

When the 3D body became the body map's default view, its Storybook story started rendering a
WebGL canvas instead of the SVG its reviewed screenshot was taken from. That failed the
visual-regression job, and it kept failing for five commits while I was not looking at the
Storybook job at all.

Worse, when I did look at a CI failure I looked at the browser job, found the play-through-time
timeout, fixed that, and reported it as the CI fix. It was *a* real failure, and it was not
the one that had been red since 90edb01. I checked one job's log and spoke as though I had
checked the run.

Two fixes, not one:

* The `Body` story now opens on the flat diagram, through a real `initialView` prop, so its
  baseline is a deterministic SVG again and means the same thing on every machine.
* A new `BodyScan` story shows the 3D view and is named in `WEBGL_STORIES`, which the
  screenshot loop skips. A stored picture of a software-rasterised scene fails for the
  machine rather than for the change, which is M-59 by another route. That view is covered by
  e2e/body-3d.spec.ts, which asserts what was drawn instead of what it looked like.

**Rule for me:** after a push, read `gh run view <id> --json jobs` and look at *every* job's
conclusion before saying anything about CI. One green job is not a green run, and a failure I
can explain is not automatically the failure in front of me.


## Mistake M-62 (2026-12-31): I crossed two distributions' tails and called it a contradiction

I wrote up a finding that the model contradicted a real measurement. It did not. Worse, the
true picture was considerably better than the one I reported, so the error cost a result as
well as being wrong.

**What I wrote.** Oral bioavailability factorises as `F = f_abs x F_gut x F_hep`, and `F_hep`
is already fixed by the intravenous clearance. I took Heizmann 1983's F = 0.46, divided it by
the hepatic availability at the model's **95th percentile** clearance (0.390), got 1.179, and
wrote that an availability above 1 is "not a large error, it is a contradiction", with five
tests to hold it.

**Why it is wrong, twice over.**

1. The pairing was constructed, not observed. The model's p95 clearance and the literature's
   highest bioavailability are two independent quantities, and I combined one's tail with the
   other's tail. No study reports a person with both. A joint case assembled from two marginal
   extremes is far less likely than either extreme, and proves nothing about the model.
2. I treated 0.46 as "the" observed bioavailability because it was the value already in the
   knowledge base. Eight studies in healthy adults span 0.209 to 0.460, median 0.320, and 0.46
   sits at the very top. One number from one paper is a point, not a distribution, and the
   knowledge base already holding it says nothing about whether it is central.

**What was actually true.** With f_abs = 1 (Gorski 1998, a urinary mass-balance observation)
and F_gut = 0.57 (Paine 1996, measured with the liver physically absent), the model predicts
F = 0.338 at its median clearance and 0.222 to 0.438 across its range, against an observed
median of 0.320 and range 0.209 to 0.460. Nothing fitted to any oral datum. That is the best
agreement this model has shown, and my error had it written down as a contradiction.

**Fix.** VALIDATION.md section 2.6 rewritten, with the error kept in it rather than deleted.
Tests rewritten to assert the real claim, including one that fails if anyone closes the
remaining gap with Kvitne 2023 by moving the gut term.

**Lessons, both general.**

- A constraint built by combining the tail of one distribution with the tail of another is
  worth far less than it looks. Where such a combination is written down, it says so.
- Before building an argument on an observed value, find out how many studies measured it and
  how far apart they are. I had the tools to check the spread and did not use them until after
  I had committed the finding.
