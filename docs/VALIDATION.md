# Validation

Three layers, per SPEC §10. Only layer 1 exists yet.

1. **Numerical verification:** does the code solve the equations it claims to? Checked against exact mathematics (closed forms, matrix exponential). No clinical data involved.
2. **Clinical validation:** do predictions match observed patient data (GMFE, fold errors, Guest limits)? Starts in Phase 1 with the probe drugs.
3. **Credibility assessment:** ASME V&V 40 / FDA credibility framework. Phase 1 onward.

Nothing in layer 1 tunes a clinical number. Where a test changed, the reason is recorded below; a test was never loosened just to make it pass.

## 1. Numerical verification (`packages/pk/tests`)

### What is checked

| Check | Reference | Criterion |
|---|---|---|
| IV bolus, infusion, first-order absorption, two-compartment bolus | Closed forms in `vp_pk/analytical.py` | max abs error / (dose / V) <= 1e-6, property-tested over random parameters |
| Random 1 to 5 compartment models, 0 to 2 depots, 1 to 6 mixed doses, each solver (BDF, LSODA, Radau) | Exact augmented matrix exponential exp([[K, r], [0, 0]] h) | max abs amount error / max dose <= 1e-6 |
| Mass balance on every solve | SPEC §8.1: Dose(t) = A_body(t) + A_eliminated(t) + A_unabsorbed(t) | relative error <= 1e-6, else `MassBalanceError` |
| Solver accuracy self-check | Re-solve at tolerances / 10 | Reported as `numerical_error_estimate`, tracks true error within 2x (tested) |
| AUC (NCA) | Exact integral of C0·e^(-k t) | Linear trapezoid shows second-order convergence; log-down exact for mono-exponential |
| GMFE | SPEC §1 formula | Worked examples, symmetry, scale invariance |

### AUC: the "Riemann sum" question

AUC is a Riemann-type sum. The plain left Riemann sum is first order; we use the trapezoid rule (second order) and, on declining phases, the log-trapezoid, which is exact for exponential decay:

```
left Riemann:   AUC ≈ Σ C_i · Δt_i                                  error ∝ Δt
linear trap:    AUC ≈ Σ (C_i + C_(i+1)) / 2 · Δt_i                    error ∝ Δt²
log-down:       AUC_i = (C_i − C_(i+1)) · Δt_i / ln(C_i / C_(i+1))     exact for C = C0·e^(−k t)
```

Test `test_trapezoid_second_order_vs_left_riemann` measures the error ratio when the step is halved:

```
trapezoid:     e(Δt) / e(Δt/2) ∈ (3.9, 4.1)  ≈ 2²   (second order)
left Riemann:  e(Δt) / e(Δt/2) ∈ (1.9, 2.1)  ≈ 2¹   (first order)
```

Which rule is used for clinical NCA must follow regulatory guidance (A-0007, expert review).

### Findings (what went wrong and what was done)

| ID | Found | Root cause | Fix | Kind |
|---|---|---|---|---|
| N-1 | Infusion test failed | Test measured error against the largest *sampled* concentration; short infusions peak between samples | Error scaled by dose / V | Test design |
| N-2 | Bateman reference gave NaN | My closed form computed 0 · ∞ when k > ka | Symmetric form, factoring out the slower exponential: C = F·D·ka/V · e^(−k_slow t) · (1 − e^(−(k_fast − k_slow) t)) / (k_fast − k_slow) | **Bug in reference formula (M-8)** |
| N-3 | Engine crashed on repeated output times | `solve_ivp` requires strictly increasing `t_eval` | Solve at unique times, map back | Engine bug |
| N-4 | LSODA crashed | LSODA rejects a matrix Jacobian | Pass a callable | Engine bug |
| N-5 | Expected `MassBalanceError` under loose tolerance never came | Stiff solvers conserve linear invariants even when inaccurate, so mass balance alone cannot catch a bad solve | Added refinement-based `numerical_error_estimate` | **Design gap, closed** |
| N-6 | BDF failed: "required step size is less than spacing between numbers" | Test tolerance rtol 1e-10 meant the self-check re-solve ran at 1e-11, below BDF's working floor. The engine raised, as it should | Verification tolerance rtol 1e-8 (inside every method's range); failure pinned by a regression test | Test settings |
| N-7 | Bateman test failed for F ≈ 1e-99 | Error was scaled by the absorbed amount (≈ 1e-99 mg), demanding precision below atol | Scale by the administered dose, as in every other test | Test design |
| N-8 | Test run hung for 25 min; Radau gave NaN | **scipy LSODA loops forever, and Radau returns NaN, on integration segments narrower than about 1e-200 h** (e.g. a dose at t = 5e-324 h) | Segments ≤ 64 float spacings of max(t1, 1 h) are propagated with the exact matrix exponential (no approximation); counted in `exact_segments`. CI job now has a 30-minute hard timeout | **Engine bug (hang)** |
| N-9 | Loose-tolerance test failed | It compared compartment "a" only; the large error was in "b". The test had never actually run green | Compare all compartments; check estimate within 2x of true error | Test design |

Probe of the N-8 boundary (one-compartment decay, rtol 1e-8):

| Segment width (h) | BDF | LSODA | Radau |
|---|---|---|---|
| 5e-324, 1e-310 | ok | hangs | NaN |
| 1e-300, 1e-200 | ok | hangs | ok |
| 1e-100 and wider | ok | ok | ok |

Error-estimate quality (2-compartment stiff test model, est / true error):

| rtol = atol | BDF | LSODA | Radau |
|---|---|---|---|
| 1e-1 | 1.17 | 1.38 | 1.11 |
| 1e-2 | 0.88 | 0.93 | 0.91 |
| 1e-3 | 0.96 | 0.94 | 0.95 |
| 1e-4 | 1.06 | 0.89 | 1.00 |

The estimate can under-read the true error by up to about 15% (0.85 seen on another model). Grading must not treat it as an upper bound (open item for Phase 2 grading).

### Numerical campaign, 2026-12-10 (25 min, `studies/numerical_campaign.py`)

Raw summary: `studies/results/campaign_2026-12-10.txt`. Reproduce with
`uv run --with mpmath python studies/numerical_campaign.py --minutes 25 --out results.json`.

**Scale:** 1,216 random patients/regimens (1 to 7 compartments, 0 to 2 depots, 1 to 8 mixed doses, horizons 24 to 168 h), half of them stiff (eigenvalue ratio median 3.4e3, max 6.7e9), each solved with 3 methods × 3 tolerances and re-run: about 21,800 simulations (43,600 ODE solves, because each simulation self-checks).

| Result | Value |
|---|---|
| Hangs | 0 |
| Crashes | 0 |
| Silent wrong answers | 0 (every failure raised an error) |
| Loud failures | 43 of 10,944, all BDF on stiff cases ("step size below float spacing"); LSODA and Radau: 0 |
| Mass balance, worst | 6.6e-11 relative (limit 1e-6) |
| Re-run bit-identical (precision, Q6) | 100% |
| Exact reference vs 50-digit arithmetic | worst 2.3e-8 mg on a 100 mg dose (2.3e-10 relative) |

Accuracy (max |error| / max dose, worst over all 1,216 cases):

| rtol | BDF | LSODA | Radau |
|---|---|---|---|
| 1e-4 | 3.1e-4 | 1.7e-4 | 1.9e-5 |
| 1e-6 | 3.8e-6 | 2.7e-6 | 2.3e-7 |
| 1e-8 | 6.5e-8 | 3.5e-8 | 2.7e-9 |

Speed (seconds per simulation incl. self-check, p95): LSODA 0.11, BDF 0.84, Radau 1.54 at rtol 1e-8.

Error estimate reliability (runs with true error > 1e-8, n = 7,028): under-reads by more than 2x in 0.14%, by more than 5x in 0%, over-reads by more than 2x in 1.1%. It is a good indicator, not a guaranteed bound.

**Steady state** (q12h × 56 doses, exact accumulation formula C_trough,N = (D/V)·e^(−kτ)·(1 − e^(−Nkτ))/(1 − e^(−kτ))): error relative to peak ≤ 5.9e-7 for BDF/LSODA and ≤ 3e-12 for Radau at rtol 1e-8. Error accumulates over many doses: slowly eliminated drugs (kτ = 0.1) reached 60x the requested rtol with BDF.

**Sampling vs solver** (oral, exact Bateman AUC 0 to 48 h): solver error is negligible; sampling design dominates.

| Design | Linear trapezoid | Linear-up / log-down |
|---|---|---|
| 481 samples | −0.01% | −0.01% |
| 12 samples (typical study) | +7.1% | −0.3% |
| 6 samples | +13.5% | −1.7% |
| 4 samples | +30.2% | −7.9% |

The linear trapezoid systematically overestimates AUC on sparse designs. This supports linear-up/log-down as the default (A-0007) and matters for validation against published NCA values, which may use either rule.

| ID | Found | Root cause | Fix | Kind |
|---|---|---|---|---|
| N-10 | Error estimate 35x too small for a 28-day regimen | Normalised by cumulative amount dosed, not the drug in the body | Normalise by peak amount in the body; regression test fails on old code, passes on new | **Engine bug** |
| N-11 | BDF fails on 7% of stiff cases at rtol 1e-8 | BDF's practical tolerance floor on stiff systems | Fails loudly as designed. Recommendation W-28: LSODA as production default, Radau as cross-check | Solver limit |
| N-13 | CI failed: a solver that "should" fail at rtol 1e-11 succeeded | Whether a solver reaches its tolerance floor depends on the CPU; GitHub runners vary. Test was checking hardware behaviour | Test now forces a solver failure and checks the engine raises. Consistent with Q6: bit-identity only on the same image and CPU | Test design |
| N-12 | Campaign metric showed 1.9e7 "relative error" | Relative to a trough of 3e-20 mg/L (physically zero) | Metrics now relative to peak level | Study design (same lesson as N-7) |

### Open numerical items

- Tiny negative amounts (around −1e-14 mg) appear in solver tails. `nca.auc` still rejects negatives. `nca.zero_solver_noise(c, noise_floor)` zeroes values in [−floor, 0), returns how many it changed, and raises on anything more negative. The floor has no default; the caller derives it from `numerical_error_estimate`. How the production pipeline sets the floor (multiplier on the estimate) is a Phase 1 decision; the end-to-end test uses 10x the estimate and matches the exact AUC to 1e-5 relative.
- A solver could in principle hang in other untested corners. The CI timeout catches it in tests; the production worker needs its own per-job timeout (Celery `time_limit`, Phase 1).

## 2. Clinical validation

Not started (Phase 1). Acceptance criteria: Q10, open.

## 3. Credibility assessment

Not started (Phase 1).
