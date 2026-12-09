# Build Spec: "VirtualPatient" Whole-Body Pharmacology Simulator

> Source of truth for the project. Saved verbatim from the product owner's brief on 2026-12-09.
> HLA allele names restored to standard nomenclature (e.g. HLA-B\*57:01) where markdown had stripped the asterisk.

## 0. Your role and the rules you must follow

You are the lead engineer on a clinical-grade pharmacology simulation platform. A clinician enters a patient (or uploads the patient's file), builds a drug regimen (any drug, any dose, any route, any number of drugs), and the app simulates what happens in that patient's body over time. It predicts absorption, distribution, metabolism and excretion, drug-drug interactions, effects on the target disease, immune and hypersensitivity risk, and toxicity.

People could be harmed if this app is wrong. So these rules override speed, convenience and any wish to "make it work":

1. **No invented numbers.** You must never hard-code a physiological, pharmacological or clinical value from memory. Every number used in a calculation comes from the Evidence Knowledge Base (section 6), and every record there has a source (DOI, PMID, FDA/EMA label ID or guideline ID), units, the population it applies to and its variability. If you need a value you cannot source, put in a clearly named `UNSOURCED_PLACEHOLDER` that fails CI, and tell me.
2. **No hidden uncertainty.** Every output carries a confidence interval and a confidence grade (section 9). A single number on its own is never shown.
3. **Know the limits of the model.** Every model has a validated applicability domain. If a patient or drug falls outside it (for example a drug with no human PK data, a rare disease with no validated physiology changes, or a pediatric dose for a drug validated only in adults), the app says so clearly and shows the result as "Extrapolated: not validated", or refuses to run, according to how severe the gap is.
4. **Mechanistic and validated beats clever.** Use established, peer-reviewed modelling methods (PBPK, PopPK, QSP, Emax PD). Do not invent new physiology.
5. **Decision support, not decisions.** The app never says "give this dose". It shows predicted outcomes with evidence, and the clinician decides. This banner must always be visible.
6. **Ask, don't assume.** When a requirement is ambiguous, stop and ask me. Do not fill gaps with plausible-sounding defaults.
7. **Work in phases (section 13).** Do not try to build everything at once. Each phase ends with passing tests and a validation report before the next one starts.

## 1. Honest scope statement (put this in README.md)

No software today simulates a complete human with ~100% accuracy, and this app does not claim to. The target is: predictions that are quantitatively validated against real clinical data, with stated error bounds, and explicit flags wherever validation does not exist. Accepted industry benchmarks (to be checked against current FDA/EMA guidance during Phase 0):

* PK exposure (AUC, Cmax) predicted within 2-fold of observed for ≥ 80-90% of validated drugs, and tighter (1.25 to 1.5-fold) where the data allow.
* DDI ratios assessed with the Guest et al. (2011) prediction acceptance limits.
* Report geometric mean fold error (GMFE) for every validated drug:

```
fold_error_i = predicted_i / observed_i
GMFE = 10^( (1/n) · Σ |log10(fold_error_i)| )
```

## 2. Tech stack (justify any change before making it)

* Backend: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy, PostgreSQL 16, Redis plus a task queue (Arq or Celery) for long simulation jobs.
* Numerics: NumPy, SciPy `solve_ivp` with stiff solvers (BDF/LSODA/Radau) and explicit `rtol`/`atol`. Consider JAX or Julia (DifferentialEquations.jl via a service) if profiling shows the Monte Carlo runs are too slow. Benchmark before switching.
* Units: `pint` everywhere. Raw floats with no units are banned at module boundaries. A unit error is a patient-safety bug.
* Reference engine: Evaluate the open-source Open Systems Pharmacology Suite (PK-Sim/MoBi, via the `ospsuite` R package) as an independent cross-check for validation runs. Check its licence before deciding whether to integrate it or only compare against it.
* Frontend: React + TypeScript + Vite, TanStack Query, Zustand, Tailwind, a component library with good accessibility (Radix/shadcn), Plotly or visx for charts, and an SVG (or Three.js if needed) anatomical body map.
* Documents: PDF text extraction (pdfplumber/PyMuPDF), OCR for scans (Tesseract or a self-hosted alternative), DOCX parsing, an HL7 FHIR R4 importer, and CSV lab import.
* Testing: pytest, hypothesis (property tests), Playwright (end-to-end), mypy strict, ruff.
* Deployment: Docker Compose for development. Design for on-premises/hospital deployment (PHI must be able to stay inside the hospital network).

## 3. System architecture (modules)

```
apps/
  api/                  FastAPI app, auth, routing
  web/                  React frontend
packages/
  units/                pint registry, unit-safe types
  evidence/             Knowledge base models, ingestion, verification workflow
  patient/              Virtual patient builder + physiology derivation
  ingest/               PDF/OCR/FHIR/DOCX → structured patient (with review)
  drug/                 Drug models (small molecule, biologic, etc.)
  routes/               Absorption models per route of administration
  pk/                   PBPK ODE engine + PopPK
  ddi/                  Interaction engine (PK + PD + pharmaceutical)
  pd/                   Pharmacodynamics + QSP disease models
  immune/               Hypersensitivity, immunogenicity, cytokine risk
  safety/               Toxicity, QT, organ injury, pregnancy, special populations
  uncertainty/          Monte Carlo, sensitivity analysis, confidence grading
  validation/           Clinical datasets, predicted-vs-observed, reports
  reporting/            PDF/HTML report generation with citations
  audit/                Immutable audit log, reproducibility snapshots
docs/
  ARCHITECTURE.md  MODEL_ASSUMPTIONS.md  VALIDATION.md  RISK_REGISTER.md  REGULATORY.md
```

Every simulation stores a reproducibility snapshot: the patient version, drug model versions, knowledge base snapshot hash, solver settings, random seed and code commit. Re-running a snapshot must give identical output.

## 4. Virtual Patient model (`packages/patient`)

### 4.1 Inputs (all optional except the minimum set; missing values are imputed visibly)

* Demographics: age (including gestational/postnatal age for neonates), sex at birth, gender, ancestry (only where it is relevant to pharmacogenomics or to a validated equation).
* Anthropometrics: weight, height, body fat %, lean mass, muscle mass, total body water, bone mass, waist circumference, BMI (derived).
* Organ function: serum creatinine, cystatin C, measured GFR if known, liver panel (ALT, AST, bilirubin, albumin, INR), Child-Pugh / MELD, cardiac output / ejection fraction, heart rate, blood pressure, QTc baseline, SpO2, hematocrit, plasma proteins (albumin, alpha-1-acid glycoprotein).
* Conditions: coded in SNOMED CT and ICD-10/11, with onset, severity and status. This covers congenital, acquired and rare diseases (map rare diseases to Orphanet codes).
* Allergies/intolerances: substance (coded), reaction type, severity, mechanism if known, date and verification status. Cross-reactivity is handled in section 10.
* Current medications: RxNorm/dm+d coded, with dose, route, schedule and adherence.
* Pharmacogenomics: at minimum CYP2D6, CYP2C19, CYP2C9, CYP3A5, CYP2B6, VKORC1, SLCO1B1, TPMT, NUDT15, DPYD, UGT1A1, G6PD, HLA-B\*57:01, HLA-B\*15:02 and HLA-A\*31:01, mapped to phenotype using current CPIC tables.
* Pregnancy/lactation: gestational week, number of fetuses, lactation status.
* Lifestyle: smoking (CYP1A2 induction), alcohol, grapefruit and other dietary inhibitors, caffeine, herbal supplements (for example St John's wort), fasting/fed state, exercise.
* Labs and vitals as time series, not only single values.

### 4.2 Derived physiology (each with its equation, source and validity range shown in the UI)

Examples (verify each against its primary source before implementing):

```
BSA (Mosteller)   = sqrt( height_cm · weight_kg / 3600 )
LBM (Janmahasatian 2005), male   = 9270 · W / (6680 + 216 · BMI)
LBM (Janmahasatian 2005), female = 9270 · W / (8780 + 244 · BMI)
eGFR (CKD-EPI 2021 creatinine, race-free) = 142 · min(Scr/κ, 1)^α · max(Scr/κ, 1)^(-1.200) · 0.9938^age · (1.012 if female)
QTc (Fridericia)  = QT / RR^(1/3)
```

* Organ volumes, blood flows and tissue composition (water, lipid, protein) scaled from reference physiology (ICRP reference values and the published PBPK scaling equations used by established platforms), adjusted for age, sex, weight, body composition and disease.
* Ontogeny: enzyme and transporter abundance as a function of age (neonates through elderly), from published ontogeny functions.
* Pregnancy: physiology that changes with gestational week (plasma volume, cardiac output, GFR, CYP3A4/2D6 up, CYP1A2 down, albumin), plus placental and fetal compartments using published pregnancy-PBPK models.
* Disease effects on physiology: for example CKD reduces both GFR and some non-renal CYP/transporter activity, cirrhosis reduces hepatic flow, enzyme abundance and albumin and adds shunting, heart failure reduces organ perfusion, obesity changes adipose volume, and inflammation (CRP/IL-6) suppresses CYPs. Only implement effects with sourced, validated magnitudes. Everything else is flagged.

### 4.3 Virtual population around the patient

Each patient becomes a distribution, not a single point: the measured values are fixed, and unknown or uncertain parameters are sampled from population variability (section 9). This is what drives the uncertainty bands.

### 4.4 Time-varying patient state

The patient's physiology can change during the simulation (pregnancy progressing, renal function declining, weight loss, drug-induced enzyme induction, disease progression).

## 5. Document ingestion (`packages/ingest`)

Flow: Upload → Extract → Code → Clinician review → Build patient. Nothing gets into a simulation without human confirmation.

1. Accept PDF (text and scanned), images, DOCX, HL7 FHIR R4 bundles, CDA, CSV lab exports.
2. Extract text and tables (OCR for scans). Any LLM-assisted extraction must:
   * run on a model/provider covered by the right data processing agreement, or locally, and be configurable to never send PHI outside the deployment;
   * return each extracted field with its exact source location (page and bounding box) and a confidence score.
3. Map the extracted values to codes (SNOMED CT, LOINC, RxNorm/dm+d, ICD) and normalise units.
4. Detect conflicts (two different weights, an allergy listed as "none" in one place and "penicillin" in another), implausible values (physiologically impossible ranges) and stale data (a lab from three years ago).
5. Review screen (section 11.3): the clinician accepts, edits or rejects every field. Rejected and edited fields are logged.
6. Missing required data is imputed only with labelled population defaults, and the result's confidence grade drops.

## 6. Evidence Knowledge Base (`packages/evidence`), the foundation of everything

Every parameter is a `ParameterRecord`:

```
id, name, entity (drug/enzyme/tissue/population...), value, unit,
distribution (type, mean, SD/CV, CI, n), population (age, sex, disease, ancestry),
source (DOI/PMID/label ID/guideline ID, title, year, table/figure/page),
extraction_method (manual / assisted), extracted_by, verified_by (second person),
verification_status (unverified / verified / disputed / deprecated),
conflicts (links to other records), quality_grade, created_at, version
```

Sources to ingest (check each one's licence and terms before use):

* Literature: PubMed / Europe PMC (metadata plus open-access full text), ClinicalTrials.gov results.
* Regulatory: FDA labels (DailyMed / openFDA), FDA clinical pharmacology reviews, EMA EPARs, UK SmPCs (eMC/MHRA).
* Pharmacogenomics: CPIC guidelines, PharmGKB/ClinPGx.
* Compounds and targets: ChEMBL, PubChem, UniProt, IUPHAR/BPS Guide to Pharmacology. DrugBank only if a commercial licence is in place.
* Pregnancy/lactation: LactMed, published pregnancy-PBPK literature.
* Interactions: published, curated DDI data (sources and licences to be confirmed in Phase 0).
* Adverse events: FAERS (signals only, never used as rates).

Integrity rules, enforced in code and CI:

* Every parameter used by the engine resolves to a `verified` record, or the run is downgraded or blocked.
* Two-person verification for any parameter that affects dosing-critical outputs.
* Automatic checks: unit consistency, physiological plausibility ranges, agreement between sources (flag records that differ by more than X-fold from the consensus).
* LLM-assisted extraction is allowed only as a draft for a human to verify. It is never auto-published.
* Each parameter in the UI has a "Show evidence" link to the source and the exact table or figure.

## 7. Drug and route models

### 7.1 Drug classes (the schema must be extensible to "anything")

* Small molecules (neutral, acidic, basic, zwitterionic, prodrugs, active metabolites, enantiomers handled separately where they are pharmacologically different).
* Biologics: monoclonal antibodies (FcRn recycling, target-mediated drug disposition), peptides, proteins, enzymes.
* Oligonucleotides, mRNA/LNP, cell and gene therapies, vaccines: represent them in the schema, but mark simulation support as "not validated" until a model exists.
* Inhaled anaesthetics, radiopharmaceuticals, chemotherapy, antibiotics (PK/PD indices such as fT>MIC, AUC/MIC), and so on.

### 7.2 Drug parameters

MW, logP/logD, pKa(s), solubility versus pH, permeability, fu (plasma), blood:plasma ratio, Kp values or the inputs to predict them, metabolic pathways with fraction metabolised per enzyme (fm), Km/Vmax or CLint per enzyme, transporters (substrate/inhibitor/inducer, with Ki/IC50/EC50/Emax), renal handling, biliary excretion, metabolites (with their own models), formulation (IR, ER, enteric, depot, liposomal), targets, and PD parameters.

### 7.3 Routes of administration (each a separate, validated absorption model)

IV bolus, IV infusion, oral (multi-compartment GI transit/absorption, ACAT-type, with pH, transit, first-pass gut and liver effects and food effects), sublingual/buccal, rectal, intramuscular (site-dependent: deltoid, gluteal, vastus lateralis), subcutaneous (lymphatic uptake for large molecules), intradermal, transdermal, topical, inhaled (lung deposition by particle size and regional absorption), intranasal, ophthalmic, otic, vaginal, intrathecal, epidural, intra-articular, intravitreal, intraosseous, intraperitoneal, intratumoral, and local injection (with local tissue PK).

Key relationships (implement from cited primary sources):

```
Oral bioavailability:  F = Fa · Fg · Fh
Hepatic availability:  Fh = 1 − E_H
Well-stirred liver:    CL_H = Q_H · fu_b · CL_int / (Q_H + fu_b · CL_int)
Renal clearance:       CL_R = fu · GFR + CL_secretion − reabsorption
```

## 8. Simulation engines

### 8.1 PBPK engine (`packages/pk`)

Whole-body, perfusion-limited by default, permeability-limited where the drug needs it. The compartments are: arterial and venous blood, lung, heart, brain (with a blood-brain barrier option), liver, gut (segmented), kidney, spleen, pancreas, muscle, adipose, skin, bone, gonads, rest of body, plus placenta and fetus when pregnant, and site-specific compartments for the route.

Perfusion-limited non-eliminating tissue T:

```
V_T · dC_T/dt = Q_T · ( C_A − C_T · B:P / Kp_T )
```

Eliminating tissue (for example the liver) adds a term `− CL_int · fu · C_T / Kp_T`. Tissue partition coefficients: Rodgers & Rowland (2005, 2006) and Poulin & Theil, with the method chosen per drug class and recorded.

Required invariant: mass balance. At every output time step:

```
Dose_administered(t) = A_body(t) + A_eliminated(t) + A_unabsorbed(t)     (relative tolerance ≤ 1e-6)
```

A hypothesis property test must check this for random regimens.

### 8.2 PopPK / Bayesian TDM mode

If the patient has measured drug levels, update the individual's parameters with MAP Bayesian estimation (and full posterior sampling as an option). This is the single biggest accuracy gain available for a real patient, and it must be a core feature.

```
θ_MAP = argmin_θ [ Σ_i (y_i − f(t_i, θ))² / σ_i²  +  (θ − θ_pop)ᵀ Ω⁻¹ (θ − θ_pop) ]
```

### 8.3 DDI engine (`packages/ddi`)

* Reversible inhibition (per enzyme/transporter, using unbound inhibitor concentration at the relevant site, changing over time):

```
CL_int,inhibited = CL_int / (1 + [I]_u / Ki)
```

* Mechanism-based (time-dependent) inactivation with enzyme turnover:

```
dE/dt = k_deg · E0 − k_deg · E − (k_inact · [I]_u / (K_I + [I]_u)) · E
```

* Induction:

```
fold_induction = 1 + (Emax · [I]_u) / (EC50 + [I]_u)
```

* Static mechanistic model AUC ratio (as in FDA/ICH M12 guidance) as a cross-check on the dynamic result.
* Transporter DDIs (P-gp, BCRP, OATP1B1/1B3, OAT1/3, OCT2, MATE1/2-K).
* Interactions that involve more than two drugs at once (the engine is concentration-based, so N drugs work naturally).
* PD interactions: additive QT prolongation, serotonergic load, CNS/respiratory depression, bleeding risk, nephrotoxic and hepatotoxic burden, hyperkalaemia, anticholinergic burden.
* Pharmaceutical incompatibilities (Y-site, chelation such as tetracyclines with Ca/Fe, pH-dependent absorption with PPIs).
* Food-drug, herb-drug and alcohol-drug interactions.

### 8.4 PD and disease models (`packages/pd`)

* Direct Emax/sigmoid Emax:

```
E = E0 + Emax · C^n / (EC50^n + C^n)
```

* Effect compartment (hysteresis): `dCe/dt = ke0 · (Cp − Ce)`.
* Indirect response models (I to IV), receptor occupancy, tolerance and sensitisation.
* Antimicrobial PK/PD indices against MIC.
* Disease progression/QSP models, only where published and validated (for example glucose/HbA1c, blood pressure, INR for warfarin, viral load, tumour growth inhibition, neutrophil count for myelosuppression). Each disease model has its own validation entry. If no validated model exists for the condition being targeted, the UI says so and only shows the PK and target exposure.

### 8.5 Immune and hypersensitivity (`packages/immune`)

Be honest here: much of this is risk stratification, not mechanistic prediction.

* Allergy cross-reactivity (for example beta-lactam side-chain similarity, sulfonamide antibiotic versus non-antibiotic) from published data.
* HLA-associated reactions (abacavir/HLA-B\*57:01, carbamazepine/HLA-B\*15:02, allopurinol/HLA-B\*58:01 and others).
* Gell-Coombs type I to IV classification of the risk.
* Biologics: immunogenicity (anti-drug antibodies affecting clearance), cytokine release / infusion reaction risk, and immunosuppression effects on infection risk.
* Effect of the patient's immune status (immunocompromised, autoimmune disease, transplant) on drug response where published.

### 8.6 Safety and toxicity (`packages/safety`)

Organ-specific exposure-toxicity relationships where published (hepatotoxicity, nephrotoxicity, ototoxicity, cardiotoxicity, myelosuppression), QT/TdP risk, serotonin syndrome, the Beers criteria and STOPP/START in the elderly, renal and hepatic dose-adjustment rules from labels, boxed warnings, contraindications, maximum doses, fetal exposure and teratogenicity data in pregnancy, infant exposure in lactation (relative infant dose), and overdose/toxicity thresholds plus antidote scenarios.

## 9. Uncertainty and confidence (`packages/uncertainty`)

* Monte Carlo / Latin hypercube sampling over parameter distributions (inter-individual variability plus parameter uncertainty), at least 1,000 runs by default (configurable), parallelised.
* Output the median and 5th-95th percentile bands for every time course and summary metric.
* Global sensitivity analysis (Sobol indices) shows which parameters drive the uncertainty. Show this in the UI so clinicians can see "the prediction is uncertain mainly because CYP2D6 status is unknown".
* Confidence grade on every output, computed by rules rather than vibes:
  * **A**: drug model validated in a similar population, all key parameters verified, patient inside the applicability domain.
  * **B**: validated drug model, some extrapolation (for example mild organ impairment that was not in the validation set).
  * **C**: significant extrapolation or partly unverified parameters.
  * **D / Unsupported**: no validated model. The result is shown only behind an explicit warning, or blocked.

## 10. Validation framework (`packages/validation`)

* Build a library of clinical studies with observed data (digitised from papers, with the source recorded), including special-population and DDI studies.
* Start with standard probe drugs: midazolam (CYP3A), caffeine (CYP1A2), dextromethorphan (CYP2D6), omeprazole (CYP2C19), S-warfarin (CYP2C9), digoxin (P-gp), rosuvastatin (OATP1B1/BCRP), metformin (OCT2/MATE), plus their known DDI studies (for example ketoconazole/itraconazole with midazolam, rifampicin induction).
* For each drug: predicted versus observed plots, fold errors, GMFE, and pass/fail against the acceptance criteria. A drug model is only labelled "validated" for the populations, routes and dose ranges it was actually tested in.
* Test the solver against analytical solutions (one- and two-compartment closed forms) to within numerical tolerance.
* Cross-check against the OSP Suite reference engine for the same inputs.
* Use a model credibility framework (ASME V&V 40 / FDA credibility assessment for computational models) and record it in `docs/VALIDATION.md`.
* CI runs the full validation suite. Any regression in GMFE beyond a threshold fails the build.

## 11. UI / UX

### 11.1 Design principles

* Clinical, calm and dense where needed, never decorative. High contrast, WCAG 2.2 AA, colour-blind-safe palettes, colour only for meaning (red = danger, amber = caution).
* Units on every number. Confidence badge on every result. Uncertainty bands on every chart. Clicking any number opens its derivation (formula, inputs, sources).
* A persistent patient safety banner at the top of every screen: patient ID, age, sex, weight, pregnancy status, eGFR, hepatic status, and allergies as red chips.
* A persistent footer: "Decision support only. Not a prescription."
* Light and dark mode, keyboard shortcuts, and undo for every edit.

### 11.2 Layout

```
┌──────────────────────────────────────────────────────────────────────┐
│ PATIENT BANNER: ID · 34F · 68 kg · Pregnant 22w · eGFR 95 · ⚠ Penicillin │
├──────────┬───────────────────────────────────────────────────────────┤
│ NAV      │  MAIN WORKSPACE                                           │
│ Patients │                                                           │
│ Regimens │                                                           │
│ Simulate │                                                           │
│ Compare  │                                                           │
│ Evidence │                                                           │
│ Validate │                                                           │
│ Reports  │                                                           │
│ Admin    │                                                           │
├──────────┴───────────────────────────────────────────────────────────┤
│ Decision support only · KB snapshot #a91f · Model v1.4 · Audit ON     │
└──────────────────────────────────────────────────────────────────────┘
```

### 11.3 Screens

1. **Home / Dashboard**: recent patients, running simulations, alerts, knowledge base status.
2. **Patient Builder**: tabs for Demographics & Body · Body Composition · Organ Function & Labs · Conditions · Allergies · Current Meds · Genomics · Pregnancy/Lactation · Lifestyle. A right panel shows the derived physiology live (BSA, LBM, eGFR, organ volumes and flows, enzyme activity versus a reference adult) with "how calculated" popovers. Missing or imputed fields are visibly hatched.
3. **Document Import Review**: split screen. On the left, the original PDF with highlighted extraction boxes. On the right, the extracted fields grouped by category, each with a confidence value and Accept / Edit / Reject controls. A conflicts panel sits at the top, and the "Build patient" button is disabled until every critical field has been reviewed.
4. **Regimen Builder**: drug search (generic, brand, class, code), then dose, unit, formulation, schedule, and route. Route is chosen on a clickable body map (pick an injection site, inhalation, and so on). A timeline (Gantt-style) shows every dose of every drug. A live pre-check panel shows interactions, contraindications, allergy cross-reactivity and dose-limit flags before any simulation runs.
5. **Simulation Results workspace**:
   * Concentration-time plots (plasma, unbound, any tissue, the effect site, the fetus) with uncertainty bands, the therapeutic window shaded, and MEC/toxic thresholds marked.
   * Body heatmap: an anatomical figure with organs coloured by concentration or effect, and a time scrubber with play.
   * Effects panel: PD endpoints and disease markers over time.
   * Safety panel: alerts ranked by severity, each linked to evidence.
   * Interaction matrix: drug × drug grid, with the mechanism and magnitude in each cell.
   * Enzyme/transporter panel: the % inhibition or induction of each CYP/transporter over time.
   * Sensitivity panel: the top drivers of uncertainty.
   * "Why?" drawer: select any value to trace it to its equations, parameters and sources.
   * A confidence grade for the whole run, and for each output.
6. **What-if / Compare**: clone a scenario and change one thing (dose, route, timing, genotype, renal function), then view the results side by side or overlaid. A dose-optimisation tool searches for regimens that keep exposure in the target window and shows the trade-offs. It does not pick for the clinician.
7. **TDM**: enter measured levels to get the Bayesian update and a re-forecast, with before/after plotted.
8. **Evidence Library**: search parameter records, see sources, verification status and conflicts, and run the verification workflow (verify / dispute).
9. **Validation Dashboard**: per drug, the predicted versus observed plots, GMFE, populations covered and applicability domain.
10. **Reports**: export a PDF/HTML report with the patient summary, regimen, results, uncertainty, alerts, confidence grades, the full citation list and the reproducibility snapshot ID.
11. **Admin**: users and roles, audit log viewer, knowledge base snapshots, model versions.

## 12. Security, privacy, regulatory

* Data protection: UK GDPR / EU GDPR, and HIPAA where deployed in the US. Encryption in transit and at rest, RBAC (clinician, pharmacist, curator, admin), SSO (OIDC/SAML), immutable audit logs, a de-identified research mode, data minimisation and configurable retention.
* Medical device regulation: software that informs dosing decisions for individual patients is likely Software as a Medical Device (MHRA/UK MDR, EU MDR, FDA). Build the engineering process so it can support certification later: IEC 62304 (software life cycle), ISO 14971 (risk management, keep `docs/RISK_REGISTER.md` up to date with each feature), IEC 62366-1 (usability), with ISO 13485 as the quality system. Record requirement → design → test traceability.
* Do not market or label the app as validated for clinical use until it has been through that process. Until then, show a "Research use only" watermark.

## 13. Phased delivery plan

Each phase ends with: passing tests, an updated `docs/`, a validation report, and a short demo note. Ask me to review before starting the next phase.

* **Phase 0, Foundations**: repo scaffold, CI, unit system, Evidence KB schema plus verification workflow, audit log, auth, the architecture doc, and a confirmed list of data sources and licences.
* **Phase 1, Patient + core PBPK**: virtual patient with derived physiology for healthy adults; PBPK engine for small molecules given IV and oral; mass-balance and analytical-solution tests; validation on the probe drugs; the basic UI (Patient Builder, Regimen Builder, results plots with uncertainty).
* **Phase 2, Variability + DDI**: Monte Carlo and Sobol analysis, confidence grading, the pharmacogenomics phenotypes, the DDI engine (reversible, time-dependent, induction, transporters), the interaction matrix UI, validation on DDI studies.
* **Phase 3, Special populations**: renal and hepatic impairment, obesity, elderly, pediatrics/ontogeny, pregnancy (maternal plus fetal), lactation; validation on each.
* **Phase 4, Routes**: IM, SC, transdermal, inhaled, intranasal, rectal, sublingual, intrathecal and others, each validated separately.
* **Phase 5, PD + disease + safety**: Emax/indirect models, the first validated disease models, the safety engine (QT, organ toxicity, Beers), the hypersensitivity/immune risk module.
* **Phase 6, Document ingestion**: PDF/OCR/FHIR import with the review screen.
* **Phase 7, TDM + optimisation + reporting**: Bayesian TDM, the dose optimiser, the report generator, the What-if comparison.
* **Phase 8, Biologics**: mAbs (TMDD, FcRn), peptides, immunogenicity.
* **Ongoing**: expand the knowledge base and the validated drug library; external review by clinical pharmacologists.

## 14. Engineering rules for you (Claude Code)

* Start in plan mode. Produce `docs/ARCHITECTURE.md` and a Phase 0 task list, then wait for my approval.
* Write tests first for every equation: the textbook/analytical case, edge cases (zero dose, extreme weight, anuria, neonates) and property tests.
* Every function that implements a published equation has a docstring with the citation, the equation, its validity range and the units. It raises or flags an error when used outside the validity range.
* No silent clamping, silent defaults or silent unit conversions.
* Log every assumption in `docs/MODEL_ASSUMPTIONS.md`.
* If you are unsure whether a scientific claim is correct, say so and mark it for expert review. Do not guess.
* Keep commits small and messages descriptive, and never commit secrets or patient data.
