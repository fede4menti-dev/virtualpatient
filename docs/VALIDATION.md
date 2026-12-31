# Validation

Three layers, per SPEC §10. Layer 1 is in place. Layer 2 has its first datum, below.

1. **Numerical verification:** does the code solve the equations it claims to? Checked against exact mathematics (closed forms, matrix exponential). No clinical data involved.
2. **Clinical validation:** do predictions match observed patient data (GMFE, fold errors, Guest limits)? One comparison exists so far (§2.4); the probe drugs are still to come.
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

Started 2026-12-11 with one consistency check (2.1). The first prediction checked against a published result is in 2.4, added 2026-12-29. No drug is validated yet: one comparison is not a validation set. Acceptance criteria (Q10, decided 2026-12-10):

```
fold_error_i = predicted_i / observed_i
within_2fold = count( 0.5 <= fold_error_i <= 2 ) / n          pass if >= 0.90
GMFE         = 10^( (1/n) · Σ |log10(fold_error_i)| )
regression   = GMFE_new / GMFE_baseline                          CI fails if > 1.10
```

Implemented in `vp_validation.metrics` and `vp_validation.acceptance`. A drug model is only labelled validated for the populations, routes and dose ranges in its study set.

### 2.1 Midazolam IV clearance, first check (2026-12-11, NOT a validation)

Drug values from Björkman 2005 (doi:10.1111/j.1365-2125.2004.02225.x); body from Schlender 2016;
observed value from Kvitne 2023 (doi:10.1007/s40262-023-01257-z), Table 2, week 0: plasma CL
31 ± 9.9 L/h, n = 33 healthy volunteers (26 F / 7 M, 28 ± 8 y, 69 ± 9 kg).

```
CL_plasma = B:P · Q_H · fu_b · CL_int / (Q_H + fu_b · CL_int) + fu · GFR,   fu_b = fu / B:P
CL_int    = 19.3 L/min/kg · M_liver
```

| Reference body | Predicted CL (L/h) | Fold vs 31 L/h |
|---|---|---|
| Female 30 y | 31.5 | 1.02 |
| Male 30 y | 35.9 | 1.16 |
| Female 45 y | 31.0 | 1.00 |

With the Monte Carlo (1,000 samples, CV(CL_int) from A-0027), the female 45 y band is 17.7 to 46.8 L/h
(5th to 95th percentile), and the observed mean 31 lies inside it (test `test_clearance_within_two_fold_of_kvitne_2023`).

Why this does not count as validation yet:
1. **One summary number, not concentration-time data.** Q10 needs fold errors over many observed
   points (AUC, Cmax, concentrations) and n ≥ several studies.
2. **Not independent.** Björkman's CL_u,i values (16.9 to 21.7 L/min/kg) were most likely
   back-calculated from adult in vivo clearance in his references, so agreement with another adult
   IV clearance is expected. To confirm by reading refs [18], [38], [44].
3. **The spread comes from the same study** (A-0027), so the band check is circular.
4. **Population mismatch.** Kvitne's mean age is 28 y; the reference body starts at 30 y (younger is
   blocked), and the body is not scaled to weight or height (A-0023).

Next: digitise IV concentration-time profiles from at least two independent studies, compute fold
errors and GMFE per Q10, and add the ketoconazole / itraconazole DDI studies (Phase 2).

### 2.2 Bayesian TDM, numerical verification (2026-12-11, NOT a clinical validation)

Checks that the MAP estimate and its posterior are computed correctly, against exact numerical
integration of the same posterior (`packages/uncertainty/tests/test_bayes.py`, one-compartment
closed form, arbitrary numbers):

| Check | Result |
|---|---|
| MAP vs brute-force grid, 1-D (80,001 points) and 2-D (1001 × 801) | within 2 grid steps |
| Additive-error objective vs the SPEC §8.2 formula + n · ln a² | equal to 1e-9 relative |
| Rich, precise data recover the true CL and V | within 1% |
| SIR posterior vs numerical integration | mean within 4 SE, SD within 10%, ESS > 50% |
| Laplace SD vs exact posterior SD, with solver-level noise in the model (M-21) | within 15% (1-D), 20% (2-D) |

Live case through the API (female 45 y, 3 × 2 mg q2h, levels 9 µg/L at 3 h and 3 µg/L at 7 h,
assay CV 10%, SD 0.2 µg/L), posterior SD of η on the log scale:

```
Laplace (step 0.05·ω) = 0.1359      exact grid = 0.1377      old step 1e-4 = 0.0139
ESS = 844 of 1000 (old: 12)
```

Not yet done: a clinical TDM validation (forecast error of the next level after updating on the
earlier ones, in real patients), which needs digitised individual data.

### 2.3 Dynamic enzyme interactions, numerical verification (2026-12-11, NOT a clinical validation)

`packages/pk/tests/test_modulation.py`, `packages/ddi/tests/test_dynamic.py`,
`apps/api/tests/test_clinician_interaction.py`; arbitrary numbers:

| Check | Result |
|---|---|
| Time-varying clearance, piecewise-linear factor, vs exact integral | rel 1e-6 |
| Smooth factor vs closed form; halving the grid step | rel 1e-5; error falls about 4× (2nd order) |
| Mass balance with time-varying clearance | holds to 1e-6 |
| Enzyme turnover vs closed form (constant inhibitor) | rel 1e-6 |
| Steady state of the dynamic model vs static A · B · C | rel 1.2e-6 |
| Oral and IV (well-stirred) victim AUC ratio vs static at constant I | rel 1e-4 |
| Negligible perpetrator: every paired patient's ratio | 1 ± 1e-6 |
| Inhibitor only: median dynamic ratio vs static ratio at the peak | 5.70 ≤ 6.15 (made-up case) |

Not yet done: comparison with clinical DDI studies (ketoconazole, itraconazole, rifampicin with
midazolam; SPEC §10), which needs sourced perpetrator models.

### 2.4 Mepolizumab on blood eosinophils: the first prediction checked against a published result

One comparison, so there is no GMFE to report yet and no acceptance run to pass. It is
recorded here in full because a single datum is easy to overstate.

| Model | Prediction | Published observation | Fold error | Within 2-fold? |
|---|---|---|---|---|
| Mepolizumab, blood eosinophil count, 75 mg IV every 4 weeks x 3 | 0.204 of baseline remaining at week 12 | 0.14 | 1.46 | yes |

**Where the observation comes from.** Pouliquen et al. 2015 (doi:10.5414/CP202446,
PMC4647865), Results, "Blood eosinophil dose response analysis": "the proportions of
baseline blood eosinophils remaining at week 12 were comparable in the 75 mg IV, 125 mg SC,
and 250 mg SC groups (0.14, 0.14, and 0.12, respectively)".

**What this is not.** It is not a prediction checked against a raw measurement. Those
proportions come from a second analysis in the same paper, a non-linear Imax dose-response
model fitted to the log10 change from baseline at week 12 (their Figure 5), while this app
runs the paper's indirect-response time-course model. So the check says that two models of
the same study's data agree to within half a fold, which is worth having and is not the
same thing as accuracy in a new patient. The 125 mg and 250 mg proportions are for doses
given under the skin, which this app refuses to run (the paper's subcutaneous parameters
carry a bioavailability it did not measure), so they are not checked.

**Direction.** The time-course model leaves more eosinophils at week 12 than the week-12
analysis does. `apps/api/tests/test_published_pd_validation.py` pins the direction as well
as the size, so a change that turns an over-prediction into an under-prediction has to be
read by a person rather than passing quietly.

**Also checked, as orderings rather than numbers:** more drug leaves fewer eosinophils at
week 12, and 12.5 mg stands clearly apart from the higher doses, which is the separation
the study itself reports.

**What would make this real validation:** a measured eosinophil series from patients this
model has never seen, with its own GMFE and fraction within 2-fold against the acceptance
criteria in `vp_validation.acceptance` (Q10: at least 90% within 2-fold).

### 2.5 Midazolam intravenous AUC against four studies: the first real validation (2026-12-29)

Section 2.1 listed what would make the midazolam check a validation rather than a sanity test.
Three of its four objections are now answered, so this is that validation, with the fourth
objection still standing and stated below.

**What is compared.** For a linear system the area under the curve extrapolated to infinity is
exactly dose over clearance, whatever the compartment structure:

```
AUC(0-inf) = Dose / CL
```

so an intravenous AUC tests the model's clearance directly, with no numerical integration in
between and nothing fitted to these data. The observed values are in
`kb/drafts/observed_midazolam_pk.json`; the arms, with what each one sampled, are in
`vp_validation/observed.py`; the check runs in `apps/api/tests/test_midazolam_validation.py`.

**One correction before any number.** Gorski 1998 measured midazolam in *whole blood*; Smith,
Heizmann and Chung measured plasma. Hanke's Table S4a prints all four in one AUC column
without saying so. Midazolam's blood-to-plasma ratio is 0.80 in this knowledge base, so
comparing that arm raw would flatter it by a quarter. The prediction is converted to blood for
that arm, and a test fails if anyone removes the conversion.

**Result, reference woman aged 30, predicted plasma clearance 31.7 L/h (median of 1,000 runs):**

| Arm | Dose | Matrix | Observed AUC | Predicted | Pred/Obs | Implied observed CL |
|---|---|---|---|---|---|---|
| Gorski 1998, 0.05 mg/kg over 30 min | 3.58 mg | whole blood | 127.0 ug·h/L | 90.3 | 0.71 | 22.5 L/h |
| Smith 1981, 5 mg bolus | 5.00 mg | plasma | 190.3 ug·h/L | 157.9 | 0.83 | 26.3 L/h |
| Heizmann 1983, 0.15 mg/kg bolus | 10.13 mg | plasma | 550.0 ug·h/L | 320.0 | 0.58 | 18.4 L/h |

* **3 of 3 within 2-fold**, against the 90% Q10 requires. Worst fold 1.72.
* **GMFE 1.428**, stored as the baseline CI compares against. For scale, Hanke et al.'s
  purpose-built midazolam model reports GMFE 1.27 across seven arms, four of which it was
  fitted to; nothing here is fitted to anything.

**The finding that matters is not the GMFE.** Every prediction is low: 0.71, 0.83, 0.58. That
is a bias, not scatter, and GMFE hides it by taking absolute values. Three predictions all 30%
low score exactly the same as three scattered either side, and they are not the same thing.

The bias points straight at the clearance. Each arm implies its own observed clearance, and
those come out at 18.4, 22.5 and 26.3 L/h, against Kvitne 2023's 31 L/h which section 2.1
matched to within 2%. The model's 31.7 L/h sits at the very top of that range. It is not wrong
so much as it is one end of a 1.7-fold disagreement between a 1983 study and a 2023 one, and
the model has quietly adopted the recent end.

**Why that direction is the one to care about.** Under-predicting exposure to a sedative is
the less safe way to be wrong: a dose the model says is fine may not be. Nothing in the app
turns this into a dose, and the grade stays D, but it belongs at the top of this section
rather than in a footnote.

**How much of the error is even the model's.** The three studies disagree with each other by
1.43-fold on clearance before the model is involved at all. Part of what is being measured
here is forty years of assay and design differences. A test asserts that the between-study
spread stays comparable to the worst fold error, so that this stops being true loudly rather
than silently.

**What this still is not.**

1. **Three arms, one drug, one route.** Q10's 90% is met, but 3 of 3 and 10 of 10 are not the
   same evidence. The oral arms are deliberately absent: predicting them needs a
   bioavailability the engine does not yet produce for midazolam, and inventing one to fill
   the table would be worse than leaving it empty.
2. **Objection 2 of section 2.1 still stands.** Björkman's intrinsic clearance values were
   most likely back-calculated from adult in vivo clearance, so some of this agreement may be
   circular. Reading his refs [18], [38] and [44] is still owed.
3. **The reference body is not these people.** It is a 30-year-old woman; Heizmann's subjects
   were six men and women aged 22 to 27, Smith's were five men and a woman aged 21 to 22. The
   body is not scaled to their weights (A-0023), and the per-kilogram doses were turned into
   absolute doses using each study's own reported weights, not the reference body's.

**Where to see it.** The Validation screen reads `/api/v1/demo/validation`, which goes
through the same `vp_validation.runner.compare` as the test that gates CI and reads the same
stored baseline through `vp_validation.acceptance.baseline_gmfe`. The screen therefore cannot
show a figure the build is not held to. It plots the three arms on log axes with the 2-fold
lines drawn, names the matrix each study sampled, states the direction of the error, and
carries the caveats above and the list of what was left out.

### 2.6 What the model already commits to about an oral dose (2026-12-31, corrected)

> **This section replaces a wrong version of itself.** The first version claimed the model
> contradicted the observed oral bioavailability. It did not. The error is recorded as M-62 in
> WORKLOG.md and explained at the end of this section, because the way it was made is worth
> more than the finding it produced.

Before adding any absorption parameter, it is worth asking what the model already commits to
about an oral dose. More than it looks. Oral bioavailability factorises, and the last term is
already in the engine:

```
F = f_abs  x  F_gut  x  F_hep
F_hep = Q_H / (Q_H + fu_b . CL_int)
```

`F_hep` is the well-stirred model the intravenous route already uses
(`vp_pk.clearance.hepatic_availability`), so it is fixed the moment clearance is. Nothing new
is fitted; the oral route inherits it. For the reference woman, Q_H = 97.34 L/h.

**The two terms that are not yet in the knowledge base, and where they come from.**

`f_abs = 1`. Gorski et al. 1998 (PMID 9728893, doi 10.1016/S0009-9236(98)90146-1) gave 16
healthy adults intravenous midazolam and oral 15N3-midazolam *simultaneously*, and found no
significant difference in urinary 1'-hydroxymidazolam between the two routes, "indicating that
the oral dose was completely absorbed into the gut wall". That is a mass-balance observation,
not an assertion, and it is the reason this value is usable. Note precisely what it supports:
complete absorption **into the enterocyte**, which is a different claim from complete delivery
into portal blood. The gut-wall term below is what stands between the two.

`F_gut = 0.57`. Paine et al. 1996 (PMID 8689807, doi 10.1016/S0009-9236(96)90162-9) measured
this with the liver physically absent. Ten liver-transplant recipients, during the anhepatic
phase, five dosed intraduodenally with simultaneous arterial and hepatic portal venous
sampling; mass balance across the splanchnic bed gave a mean extracted fraction of the
absorbed dose of 0.43 +/- 0.18, so F_gut = 0.57. **This is the only gut-wall figure in the
literature that is not a residual.** Every other estimate (Thummel 0.57, Gorski 0.42, Lee
0.466, Hohmann 0.39) is obtained by taking a measured total F, dividing out a hepatic term
computed from that study's own clearance and its own assumed liver blood flow, and calling the
remainder the gut. Importing such a residual would carry another model's hepatic assumptions
into this one, which is the mistake already recorded against Hanke's fitted permeability.
Paine's number carries no hepatic model at all, because there was no liver.

Its weakness is the population, and it is a real one: five people, undergoing transplant
surgery, dosed into the duodenum. That is outside the applicability domain of a healthy adult
and is flagged as such rather than quietly accepted.

**What the model then predicts, with nothing fitted.**

| | F_hep | predicted F = 1 x 0.57 x F_hep |
|---|---|---|
| model p05, CL 18.0 L/h | 0.769 | 0.438 |
| model p50, CL 31.7 L/h | 0.593 | **0.338** |
| model p95, CL 47.5 L/h | 0.390 | 0.222 |

**Against every absolute bioavailability measured in healthy adults that could be verified:**

| Study | n | oral dose | F |
|---|---|---|---|
| Hohmann 2015, 3 mg | 16 | 3 mg | 0.209 [0.171, 0.255] |
| Hohmann 2015, microdose | 16 | 0.003 mg | 0.234 [0.200, 0.273] |
| van Rongen 2015 | 12 | 2 mg solution | 0.28 |
| Gorski 1998 | 16 | 4 mg | 0.31 +/- 0.1 |
| Yang 2018, pooled | 152 | various | 0.33 |
| Lee 2002 | 12 | 5 mg | 0.343 +/- 0.100 |
| Smith 1981 | 6 | 10 mg | 0.36 +/- 0.09 |
| Kvitne 2023 | 33 | 1.5 mg syrup | 0.46 +/- 0.18 |

Observed median 0.320, range 0.209 to 0.460. Predicted median **0.338**, range 0.222 to 0.438.
The model's central estimate is 6% from the literature's central estimate, and its spread
covers the observed spread almost exactly, with no parameter fitted to any oral datum. That is
the strongest result this model has produced so far, and it was nearly thrown away by the
error below.

**The tension that is real, and is not the model's.** Kvitne et al. 2023 (PMID 37162619,
doi 10.1007/s40262-023-01257-z) report, in the same 33 subjects, clearance 31 +/- 10 L/h and
F = 46 +/- 18%. Those are paired: one population, one study. A clearance of 31 L/h gives
F_hep = 0.593, so their own numbers require F_gut = 0.46 / 0.593 = 0.775, above every directly
measured gut availability including Paine's liver-free 0.57. Either their F is high, or their
clearance is low for that F, or gut availability in healthy volunteers is genuinely higher
than in transplant surgery. This model cannot settle that, and does not pretend to: it follows
Paine and lands near the literature median, which means it disagrees with Kvitne's F by 1.36
fold. That disagreement is reported, not tuned away.

**The error, M-62, and why it is worth recording.** The first version of this section paired
the model's **p95** clearance with the literature's **highest** bioavailability, 0.46, and
found that the gut would have to pass 1.179 of the dose. An availability above 1 is
impossible, so this was written up as the model contradicting a measurement.

It is not a contradiction. It is two independent distributions crossed at their extremes. No
study reports a subject with both a 47.5 L/h clearance and a bioavailability of 0.46; the
pairing was constructed, not observed. Worse, 0.46 was treated as "the" observed
bioavailability on the strength of one study already in the knowledge base, when eight studies
span 0.209 to 0.460 and 0.46 sits at the very top. Had the spread been checked first, there
would have been no finding to write.

Two habits come out of it, and they are general:

- A constraint built by combining the tail of one distribution with the tail of another is
  worth far less than it looks, and must say so where it is written down.
- Before building an argument on an observed value, find out how many studies measured it and
  how far apart they are. One number from one paper is a point, not a distribution, and the
  knowledge base already holding it is not evidence that it is central.

**The trap that still stands.** The easy move remains available: pick whatever gut term makes
oral predictions land on the observed values. That would work, and it would be worthless,
because the clearance error found in section 2.5 would be buried inside the gut term, both
routes would look right, and no fold error could find it again. So the gut term stays at
Paine's measured value and the oral prediction comes out where it comes out. As of this
section, where it comes out is close, and that closeness means something precisely because
nothing was moved to achieve it.

### 2.7 The oral route, validated and NOT accepted (2026-12-31)

The oral route is open. Three oral arms now join the three intravenous ones, and the result is
split by route, because SPEC paragraph 7.3 and paragraph 10 both say validation is per drug,
per population and per route. A single blended figure would have let the intravenous result
carry the oral one, which is the opposite of what a prescriber needs.

| Route group | Arms | Within 2-fold | GMFE | Worst | Accepted |
|---|---|---|---|---|---|
| intravenous | 3 | 3 of 3, 100% | 1.428 | 1.72 | **yes** |
| oral | 3 | 2 of 3, 67% | 1.659 | 2.05 | **no** |

Per arm, with nothing fitted to any oral measurement:

| Arm | Dose | Observed | Predicted | Fold |
|---|---|---|---|---|
| Smith 1981, oral solution | 10 mg | 135.6 | 106.8 | 1.27 |
| Heizmann 1983, oral tablet | 10 mg | 188.0 | 106.8 | 1.76 |
| Heizmann 1983, oral tablet | 20 mg | 437.0 | 213.7 | **2.05** |

**The oral route does not meet the acceptance rule**, and the screens say so in those words.
Q10 requires at least 90% of predictions within 2-fold; two of three is 67%.

**Why it fails, and why that is not fixed by tuning.** The model is linear, so it predicts one
bioavailability at every dose. Heizmann measured bioavailability RISING with dose: their
abstract gives a range of 31% to 72% across 10, 20 and 40 mg tablets, and the two arms here
show the same trend, the prediction falling from 0.57 of observed at 10 mg to 0.49 at 20 mg.
A dose-dependent first pass is a real mechanism, gut-wall CYP3A4 being saturable, and
Hohmann 2015 bounds where it starts: their microdose, 0.003 mg, and their 3 mg dose gave the
same bioavailability within confidence intervals, so the nonlinearity is not at low doses.
This model cannot represent it, and raising the gut term until the 20 mg arm fits would make
every low-dose prediction worse while burying the clearance bias of section 2.5.

So the failure is reported. That is what an acceptance criterion is for.

**What the oral route is good for meanwhile.** Its central estimate is sound: section 2.6 shows
F = 0.338 predicted against a literature median of 0.320 over eight studies. The screens
present oral exposure as indicative, carry the verdict text, and do not claim validation.

**Absorption rate, and what is deliberately not claimed.** `ka` is 3.18/h, from van Rongen
2015 Table 2 (0.053/min, 95% CI 0.048 to 0.061), read from the primary text. It was fitted in
a one-transit-compartment model with Ka equal to Ktr, whereas this engine uses a plain
first-order depot, so the same number does not mean the same thing. The record says so.

That mismatch cannot reach the validation, and this is checked rather than argued:
`AUC(0-inf) = F . dose / CL` holds for any first-order input, so exposure is insensitive to
`ka`. A test runs the engine with the absorption rate divided by eight and finds AUC
unchanged within 2%, while Tmax moves and the peak drops. **Cmax and Tmax after an oral dose
are therefore not validated and are not reported as such**, and they are the reason the four
oral Cmax arms stay out of the set.

One unforced piece of corroboration: with the sourced `ka`, the engine puts Tmax at 0.30 h,
against Smith 1981's measured 0.37 +/- 0.45 h for a 10 mg oral solution. Nothing was tuned to
achieve that and it is a single comparison, so it is encouraging rather than evidence.

Also not independent, and worth stating because averaging them would look reasonable: Brill
2014 reports Ka = Ktr = 0.13/min for healthy volunteers from THE SAME 12 men and the same 2 mg
solution data as van Rongen, under a three-transit-compartment structure. The 2.5-fold gap
between the two is a measure of how much the assumed absorption structure moves this
parameter, not of between-study variability.

**A wrong turn, written down so it is not taken.** The obvious way to unblock the oral arms
is to lift midazolam's absorption parameters out of Hanke's model, which this project already
cites. Its Table S4b gives a specific intestinal permeability of 2.00E-06 dm/min with "n.a."
in the literature column: the value was *fitted*, and fitted inside PK-Sim's intestinal model,
where gut-wall loss emerges from CYP3A4 expression in the mucosa rather than from a
bioavailability term. It means nothing outside that structure, and carrying it into a
different one would be borrowing the appearance of a source for a number that is really a
free parameter. Same objection to the paediatric gut-wall clearances in Brussee et al. 2018,
which are both fitted and about children, and to the porcine figures in Stevens et al. 2024.

What would work is an observed bioavailability. Heizmann 1983 reports F = 0.46 +/- 0.11 at
10 mg and 0.48 +/- 0.12 at 20 mg, read from the original pages. Used to predict *other*
studies' oral arms it is a fair test; used on Heizmann's own oral arms it would be circular,
so those stay out. The open design question is the spread, not the average: bioavailability
is the most variable thing about this drug, because CYP3A4 varies several-fold between
people, and a point estimate run through a Monte Carlo would hand back a confident answer
that the data do not support.

**Next**, in the order that would add most: a bioavailability for midazolam so the four oral
arms can join, which would take the set from 3 to 7; then the concentration-time profiles,
which the Open Systems Pharmacology database holds digitised for all four studies, so fold
errors can be computed per time point instead of per summary; then a second drug.

## 3. Credibility assessment

Not started (Phase 1). Framework: ASME V&V 40-2018 as used by the FDA credibility guidance (see 4.4).

## 4. Benchmarks against current guidance (P0-16, checked 2026-12-10)

What each benchmark says, where it comes from, and whether I read the primary text. "Read" means I extracted the text from the official document myself. "Not read" items are flagged for expert review and nothing in the engine depends on them yet.

### 4.1 ICH M12, drug interaction studies (read)

Source: ICH M12 Guideline on drug interaction studies, Step 5, EMA/CHMP/ICH/652460/2022. Endorsed by the ICH Assembly (Step 4) 21 May 2024; EMA date for coming into effect 30 November 2024. FDA published it as final guidance in August 2024, replacing its January 2020 in vitro and clinical DDI guidances. MHRA follows ICH guidelines; I have not found an MHRA-specific statement (flag).

Mechanistic static model, section 7.5.1.2 (page 45/63). The equation assumes negligible extrahepatic clearance:

```
AUCR = 1 / ( [A_g · B_g · C_g] · (1 − F_g) + F_g )  ×  1 / ( [A_h · B_h · C_h] · f_m + (1 − f_m) )

A = 1 / (1 + [I]/K_i)                                    reversible inhibition
B = k_deg / ( k_deg + [I]·k_inact / ([I] + K_I) )        time-dependent inhibition
C = 1 + d · E_max · [I] / ([I] + EC50)                   induction
[I]_h = fu_p · ( C_max + (F_a · F_g · k_a · Dose) / Q_h / R_B )
[I]_g = F_a · k_a · Dose / Q_en
```

- Decision band (page 45): AUCR between 0.80 and 1.25 means the risk of a clinically relevant interaction is low. Outside it, further evaluation is needed.
- The guideline says the static model "can be overly conservative and thus result in false positive results". So in this app it is a cross-check on the dynamic PBPK result (SPEC §8.3), never the only DDI answer.
- When inhibition and induction act together, the inhibition-only (C = 1) and induction-only (A = B = 1) predictions must be run as well, because each can mask the other.
- The guideline gives defaults when data are missing: F_a = 1, F_g = 1, k_a, Q_en, Q_h, a 1% floor on fu_p, and d = 1. These are numbers. Under rule 1 each one goes into the knowledge base as a record citing M12 section 7.5.1.2 before the engine may use it. Nothing is hard-coded.

Basic (screening) models, section 2.1:

| Mechanism | Risk excluded if | Page |
|---|---|---|
| Reversible, systemic | C_max,u / K_i,u < 0.02 | 9 |
| Reversible, gut CYP3A (oral) | (Dose / 250 mL) / K_i,u < 10 | 9 |
| Time-dependent | (k_obs + k_deg) / k_deg < 1.25, with k_obs = k_inact · 5·C_max,u / (K_I,u + 5·C_max,u) | 10 |
| Induction, basic kinetic | R = 1 / (1 + d · E_max · 10·C_max,u / (EC50,u + 10·C_max,u)) > 0.8 | 12 |

Strength classes, section 5.3.2 (page 31). These drive the DDI pre-check labels:

| Class | Inhibitor: AUC fold increase of a sensitive index substrate | Inducer: AUC decrease |
|---|---|---|
| Strong | ≥ 5 | ≥ 80% |
| Moderate | ≥ 2 to < 5 | ≥ 50% to < 80% |
| Weak | ≥ 1.25 to < 2 | ≥ 20% to < 50% |

### 4.2 Guest et al. 2011, DDI prediction acceptance limits (NOT read)

Guest EJ, Aarons L, Houston JB, Rostami-Hodjegan A, Galetin A. Critique of the two-fold measure of prediction success for ratios: application for the assessment of drug-drug interactions. Drug Metab Dispos 2011;39(2):170-3. PMID 21036951, DOI 10.1124/dmd.110.036103.

- What I could confirm (abstract only): a fixed 2-fold limit is too lenient for small AUC ratios, so the paper proposes a limit that narrows as the observed ratio approaches 1.
- Status: the full text could not be read here. There is no PMC copy, and the journal and ScienceDirect pages refused automated access (HTTP 403).
- **Blocked until someone reads the primary text.** The equations and the limit parameter will not be written from memory. `vp_validation` will get a `guest_limits()` function only after the text has been read and the formula entered as a KB record.
- Until then, DDI validation reports the plain fold error and states that the Guest check is pending.

### 4.3 PBPK qualification and reporting (partly read)

- **EMA:** Guideline on the reporting of PBPK modelling and simulation, EMA/CHMP/458101/2016. Adopted by CHMP 13 December 2018, in effect 1 July 2019. From the EMA guideline page, as I understand it:
  - a PBPK platform has to be qualified for its intended use;
  - the depth of evaluation scales with the regulatory impact of the simulation.

  I could not read the PDF (HTTP 429), so no numeric acceptance criterion from it is used.
- **FDA:** Physiologically Based Pharmacokinetic Analyses: Format and Content (2018). I have not confirmed whether it is still current (flag).
- **The 2-fold criterion** for PK exposure is a convention in the PBPK literature, as SPEC §1 says. I found no FDA or EMA document that sets it as a regulatory pass mark. Our Q10 criterion is a project choice, not a regulatory one, and is labelled as such.

### 4.4 Credibility of computational models (read: status only)

- **ASME V&V 40-2018:** Assessing Credibility of Computational Modeling through Verification and Validation: Application to Medical Devices. Published 19 November 2018. The latest edition I found is 2018, which ASME lists as reaffirmed / stabilized maintenance. It is FDA-recognised as a complete standard.
- **FDA final guidance:** Assessing the Credibility of Computational Modeling and Simulation in Medical Device Submissions, November 2023 (Federal Register 17 November 2023, docket FDA-2021-D-0980). It applies to first-principles (mechanistic) models, which covers PBPK. It builds on V&V 40's risk-informed approach: model influence × decision consequence sets how much evidence is needed.
- **Plan:** `docs/CREDIBILITY.md` in Phase 1 will carry the context-of-use statement, the model-risk assessment and the credibility goals per factor. Contents of the standard itself are paywalled and were not read.

### 4.5 Open benchmark items (expert review)

| Item | Why open |
|---|---|
| Guest 2011 limits | Primary text not accessible here |
| EMA PBPK guideline numeric content | PDF rate-limited (HTTP 429); only the guideline page read |
| FDA 2018 PBPK format guidance status | Not confirmed current |
| MHRA position on ICH M12 | Not found |
| Q10 thresholds vs regulatory practice | Project choice; reviewer to confirm suitability |

Sources: [ICH M12 (EMA)](https://www.ema.europa.eu/en/scientific-guidelines/ich-m12-drug-interaction-studies), [FDA M12 page](https://www.fda.gov/regulatory-information/search-fda-guidance-documents/m12-drug-interaction-studies), [EMA PBPK reporting guideline](https://www.ema.europa.eu/en/qualification-reporting-physiologically-based-pharmacokinetic-pbpk-modelling-simulation), [FDA CM&S credibility guidance](https://www.fda.gov/regulatory-information/search-fda-guidance-documents/assessing-credibility-computational-modeling-and-simulation-medical-device-submissions), [Federal Register notice](https://www.govinfo.gov/content/pkg/FR-2023-11-17/html/2023-25470.htm), [ASME V&V 40](https://www.asme.org/codes-standards/find-codes-standards/assessing-credibility-of-computational-modeling-through-verification-and-validation-application-to-medical-devices).

### 2.4 PD library, numerical verification (2026-12-11, NOT a clinical validation)

`packages/pd/tests/test_models.py`; arbitrary constants:

| Check | Result |
|---|---|
| Sigmoid Emax vs textbook form, n = 0.5, 1, 3 | rel 1e-12; E(EC50) = E0 + Emax/2; monotone and bounded (property test) |
| Effect compartment, step and linear-ramp input, vs closed form | rel 1e-12 (exact method) |
| Effect compartment, very small ke0·Δ (series branch) | rel 1e-9 |
| Effect compartment, exponential plasma curve | error falls about 4× when the step halves (2nd order) |
| Indirect response I to IV at constant C vs closed form | rel 1e-7 |
| No drug: response stays at R0 = kin/kout | rel 1e-9 |
| Drug pulse: response peaks after the concentration and returns to baseline | yes |

Not yet done: any drug-specific PD model and its comparison with clinical effect data.
