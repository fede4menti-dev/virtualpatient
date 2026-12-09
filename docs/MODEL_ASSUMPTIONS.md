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
