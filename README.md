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

Phase 0 (foundations) nearly complete; parts of Phases 1 and 2 built as tested code with demo pages. No validated drug model exists yet, so nothing here is fit for clinical use. See `docs/PHASE0_PLAN.md`, `docs/WORKLOG.md` and `docs/OPEN_QUESTIONS.md`.

## Try the demo

Demo mode uses numbers you type in, stores nothing and grades every result C (draft evidence) or D (typed-in parameters). Never enable it in a clinical deployment.

### In the browser, nothing to install (GitHub Codespaces)

Open https://codespaces.new/fede4menti-dev/virtualpatient?ref=claude/phase0-foundations and click **Create codespace**. The first start takes a few minutes; then the app opens in a new tab (or use the **Ports** tab, port 5173). The link is private to your GitHub login. Stop the codespace at https://github.com/codespaces when you finish, so it does not use up your free monthly hours.

### On your own computer

Needs Git, Node.js 22 or newer, and [uv](https://docs.astral.sh/uv/) (`curl -LsSf https://astral.sh/uv/install.sh | sh`, then reopen the terminal). From the repo folder, in one terminal window:

```bash
./demo.sh
```

It starts the API and the web app together and opens http://localhost:5173. Ctrl+C stops both. If a demo from earlier is still running, it says which window to close.

Pages with content: **Patients** (derived physiology and CYP2D6 phenotype), **Regimens** (interaction pre-check), **Simulate** (Monte Carlo concentration bands and what drives the spread; a "Whole body" tab runs the PBPK model on the sourced reference adult), **Evidence** (the draft records with their sources, read-only).

## Run the full app with login and the database (Docker)

Needs [Docker Desktop](https://www.docker.com/products/docker-desktop/). One command, from the repository folder:

```bash
tools/dev-up.sh
```

The first run builds the images (a few minutes). It then prints the address (http://localhost:8081) and the test logins: **alice** (curator and verifier), **bob** (verifier), **carol** (clinician), **dana** (admin), all with one generated password kept in the git-ignored `.env`. Stop it with `tools/dev-up.sh down`; the data is kept.

In this mode the Evidence Library shows the knowledge base. A verifier can verify, dispute, resolve or deprecate records; the database enforces the rules (a dosing-critical record drafted by AI needs two different people). Development only: the test users and demo endpoints must never reach a clinical deployment.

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

Proprietary, all rights reserved (see `LICENSE`). Versions published before 2026-12-10 were
AGPL-3.0 and stay so for anyone who obtained them then.

Data from third-party sources keeps its own licence (see `docs/DATA_SOURCES.md`).

## Data and patient information

Never commit patient data, credentials or licensed terminology content (SNOMED CT, dm+d) to this repository.
