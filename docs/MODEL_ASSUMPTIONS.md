# Model assumptions

Every assumption made anywhere in the system is logged here (SPEC §14). "Expert review"
marks items a clinical pharmacologist or the CSO must confirm.

| ID | Assumption | Where | Rationale | Expert review |
|---|---|---|---|---|
| A-0001 | A year is the Julian year (365.25 days) when converting ages | `vp_units/definitions.txt` | Common definitional convention; affects only age unit conversion. Equations that define age differently must convert explicitly | Yes, low priority |
| A-0002 | Indexed values such as eGFR in mL/min/1.73 m² are a normalisation, not a unit, and will be modelled as a separate type carrying the reference BSA | Phase 1, `vp_patient` | Prevents a hidden BSA assumption when de-indexing | Yes |
| A-0003 | Population matching in the resolver is categorical equality in Phase 0; ranges (age, weight, organ function) come with the patient model | `vp_evidence/resolver.py` | Phase 0 has no patient model yet | No |
| A-0004 | A record's latest version supersedes older versions for simulation use | `vp_evidence/snapshot.py` | Versions are corrections of the same parameter | Yes: confirm curators never use versions for population variants (those must be separate records) |
| A-0005 | Reproducibility is bit-identical on the same container image and CPU architecture, and within a documented tolerance elsewhere | ARCHITECTURE §6.2 | Floating-point results differ across BLAS builds and CPUs (Q6, provisional) | No |
| A-0006 | The closed-form PK equations used as verification references are the standard textbook forms (Gibaldi & Perrier, *Pharmacokinetics*, 2nd ed., 1982). Page references not yet confirmed | `vp_pk/analytical.py` | They are also cross-checked against the exact matrix exponential, so an error in a formula would show as a test failure | Yes: confirm citation and pages |
| A-0007 | NCA uses linear-up / log-down trapezoid by default | `vp_pk/nca.py` | Common practice; exact for mono-exponential decline | Yes: confirm against current FDA/EMA bioequivalence guidance before clinical use |
| A-0008 | The linear engine assumes first-order (linear) processes only. Saturable (Michaelis-Menten) elimination, TMDD and time-varying parameters need the nonlinear engine (Phase 1/2) | `vp_pk/engine.py` | Phase 0 groundwork; the matrix-exponential reference only exists for linear systems | No |
| A-0009 | Parameter variability is sampled as log-normal from a median and CV, using sigma = sqrt(ln(1 + CV^2)), X = median · exp(sigma · Phi^-1(u)). Standard identity; the citation (Limpert, Stahel & Abbt 2001, BioScience 51:341) is to confirm, and whether log-normal fits each real parameter is a per-parameter evidence question | `vp_uncertainty/monte_carlo.py` | Standard in PopPK for positive parameters; the demo page uses it on user-typed numbers only | Yes |
