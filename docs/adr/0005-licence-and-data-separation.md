# ADR-0005: Proprietary code; third-party data kept separate with its own licence

- Status: accepted (Q9, changed from AGPL to proprietary on 2026-12-10)
- Date: 2026-12-10

## Context
The code is proprietary. Several data sources are share-alike (ChEMBL, ClinPGx, GtoPdb) or restricted (SNOMED CT, dm+d via NHS TRUD).

## Decision
- Code: "all rights reserved" LICENSE. Contributions only under a written IP agreement.
- Data: every KB record carries its source licence (`evidence.licence`). Share-alike data stays in the KB, not in code, and keeps its licence in any export.
- SNOMED CT and dm+d are never committed. Each deployment loads them from TRUD under its own licence.
- OSP Suite (GPLv2) is used only to compare results, in a separate process. It is never linked into the app.

## Consequences
- The versions published under AGPL while the repo was public stay AGPL for whoever copied them.
- Legal review of LICENSE is needed before any sale (WORKLOG, blocked items).
