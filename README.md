# VirtualPatient

Whole-body pharmacology simulator: a clinician describes a patient and a drug regimen, and the app simulates absorption, distribution, metabolism and excretion, drug-drug interactions, effects, immune risk and toxicity over time.

> **RESEARCH USE ONLY. Not validated for clinical use. Decision support only, not a prescription.**

## Honest scope statement

No software today simulates a complete human with ~100% accuracy, and this app does not claim to. The target is: predictions that are quantitatively validated against real clinical data, with stated error bounds, and explicit flags wherever validation does not exist.

Benchmarks we aim for (to be confirmed against current FDA/EMA guidance, see `docs/VALIDATION.md` once written):

* PK exposure (AUC, Cmax) predicted within 2-fold of observed for ≥ 80-90% of validated drugs, and tighter (1.25 to 1.5-fold) where the data allow.
* DDI ratios assessed with the Guest et al. (2011) prediction acceptance limits.
* Geometric mean fold error reported for every validated drug:

```
fold_error_i = predicted_i / observed_i
GMFE = 10^( (1/n) · Σ |log10(fold_error_i)| )
```

Every output carries an uncertainty interval and a confidence grade (A to D). Anything outside a model's validated domain is shown as "Extrapolated: not validated" or blocked.

## Status

Phase 0 (foundations) in progress. See `docs/PHASE0_PLAN.md` and `docs/OPEN_QUESTIONS.md`. No simulation capability exists yet.

## Development

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
uv run pytest
```

## Docs

* `SPEC.md`: product specification
* `docs/ARCHITECTURE.md`: system design
* `docs/PHASE0_PLAN.md`: current phase tasks
* `docs/OPEN_QUESTIONS.md`: decisions pending

## Licence

GNU Affero General Public License v3.0 only (`AGPL-3.0-only`), see `LICENSE`.
If you run a modified version as a network service, you must offer its source code to its users.

Contributors sign the Contributor License Agreement in `CLA.md` (a bot asks on your first
pull request), which also allows the maintainer to offer the project under other licences.
See `CONTRIBUTING.md`.

Data from third-party sources keeps its own licence (see `docs/DATA_SOURCES.md`).

## Data and patient information

Never commit patient data, credentials or licensed terminology content (SNOMED CT, dm+d) to this repository.
