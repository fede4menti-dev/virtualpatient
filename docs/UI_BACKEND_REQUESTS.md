# Backend changes the UI overhaul would need

The overhaul brief limits the work to the frontend. These items cannot be done there alone. None is started; each needs your yes first.

| ID | Brief item | What the backend lacks today | Smallest change |
|---|---|---|---|
| UB-1 | Job progress with stages, ETA, cancel, partial results (§4 `JobProgress`) | Runs are one blocking HTTP request (Interactions takes about 33 s) | Run simulations as jobs on the planned task queue (SPEC §2: Redis plus Arq or Celery) with status, cancel and partial bands |
| UB-2 | Therapeutic window, MEC and toxic lines on charts (§7.1) | No sourced thresholds for midazolam in the knowledge base | Sourced threshold records; until then the chart says "no sourced range" |
| UB-3 | Sensitivity tornado (§7.3, results tab) | The doctor-screen response has no sensitivity results (the simple model has a one-line note) | Return Sobol or rank indices per output from the Monte Carlo run |
| UB-4 | Weight-based doses "5 mg/kg → 340 mg" (§6.3) and weight in the banner | The model ignores weight and height (reference body for sex and age, A-0030) | Accept weight in the request and echo it; scaling the body is a separate modelling task |
| UB-5 | Import review with the source PDF and highlighted boxes (§8.3) | Import reads FHIR and CSV only; no PDF, no page or box positions | PDF extraction with page and bounding box per field (Phase 6) |
| UB-6 | Drug search by brand, class and code, with formulation, strength and Tall Man names (§4 `DrugSearch`) | One drug (midazolam), no brand, class or code data | A drug catalogue with licensed names and codes (dm+d needs the TRUD licence, Q-list) |
| UB-7 | Allergies kept with a saved patient, so the banner chips survive a reload (§5) | Saved patients store the simulation inputs only; there is no allergy field (the banner can still show allergies reviewed in this session without a backend change) | Add reviewed allergies to the saved-patient record |
| UB-8 | ΔAUC, ΔCmax and Δtime-in-window with their uncertainty, and a difference chart (§7.2) | Each run returns percentiles only. The range of a difference cannot be worked out from two sets of percentiles; it needs the same simulated patients in A and B and the per-patient results | Run A and B on the same sampled patients (same seed and draws) and return per-patient summary metrics, or the percentiles of the paired differences and ratios. Until then Compare shows A and B ranges with an overlap verdict and says the difference is not available |
| UB-9 | Alert acknowledgement that is logged (§6.1) | No alert IDs or acknowledgement endpoint | Alert IDs in responses and an audited acknowledge call (needs login, database deployments only) |
| UB-10 | Autosave and "Saved 2 s ago" (§5) | Saving needs the database and login; the demo never stores anything (H-022) | None for the demo; in database deployments, draft saving for patients |

| UB-11 | ISMP wording in server text (§6.3) | The interaction engine writes "Ki 10 µg/L" into its explanation sentences | Write "mcg" in those strings. The screen already converts them for display, so this is tidy-up, not a safety gap |
| UB-12 | Evidence filters for "has a conflict" and search over all records at once (§8.7) | The records endpoint returns no conflict links, and facets need the whole list in the browser (the page loads up to 2,000 records and disables the filters beyond that) | Return each record's conflict links, and accept kind, status and dosing-critical filters on the server with counts per value |
| UB-13 | Validation dashboard with real results: predicted-against-observed points, GMFE and share within 2-fold per drug, populations covered (§8.8) | No observed study data are digitised and there is no validation results endpoint; the page can only list drugs and routes | An endpoint returning, per drug, each compared study (prediction, observation, unit, population, route, dose, source) and the summary metrics from `vp_validation`. Needs the digitised datasets first (SPEC §10) |

Items the frontend can do on its own (dose markers, taken from the request it sent; banner from typed values, unit display, layout, Evidence table, alerts on existing warnings, charts on existing data) are not listed here.
