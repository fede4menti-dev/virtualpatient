# Data sources and licences (P0-15)

Status: **IN PROGRESS.** First pass done 2026-12-09 by web search. "Checked (search)" means the
licence was confirmed from search results, often secondary sources, but **the primary licence
text has not yet been read in full**. Nothing is ingested until a source reaches "Confirmed".
I am not a lawyer; the share-alike and SNOMED items need legal review before any release.

| Source | Use | Licence (as found) | Storage / redistribution | Obligations | Status |
|---|---|---|---|---|---|
| OSP Suite (PK-Sim / MoBi, `ospsuite` R) | Reference engine for validation cross-checks | GPLv2 ([Suite repo](https://github.com/Open-Systems-Pharmacology/Suite), [ospsuite manual](https://open-systems-pharmacology.r-universe.dev/ospsuite/ospsuite.pdf)) | Run as a separate process only | GPLv2 cannot be linked into our proprietary code (nor into AGPL or Apache code). **Decision: compare-only, isolated container, never shipped in the runtime** (ARCHITECTURE §13) | Checked (search) |
| ChEMBL | Compound properties, targets | CC BY-SA 3.0 ([EBI ChEMBL](https://www.ebi.ac.uk/chembl/g)) | Allowed | Attribution; **share-alike**: KB records derived from it must stay CC BY-SA, even in a future proprietary version | Checked (search) |
| ClinPGx / PharmGKB | Pharmacogenomics annotations | CC BY-SA 4.0 ([catalog.data.gov](https://catalog.data.gov/dataset/clinpgx)) | Allowed | Attribution; **share-alike**; notify ClinPGx team for substantial API use; read their data-usage policy page | Checked (search) |
| CPIC | Genotype → phenotype tables, guidelines | CC0 1.0 ([CPIC licensing](https://cpicpgx.org/?p=1245)) | Allowed | Attribution requested (not required). CPIC logo/acronym need NIH permission. CPIC content is moving into ClinPGx: check the licence of the moved content | Checked (search) |
| IUPHAR/BPS Guide to Pharmacology | Targets, ligands, affinities | Database ODbL + contents CC BY-SA 4.0 ([GtoPdb](https://www.guidetopharmacology.org/download.jsp)) | Allowed | Attribution; **share-alike** for both the database and its contents | Checked (search) |
| openFDA (labels) | FDA label data | CC0 1.0, except GMDN device data ([openFDA licence](https://open.fda.gov/license)) | Allowed | API terms of service, rate limits. GMDN (devices) excluded | Checked (search) |
| DailyMed | Same SPL labels | **Unclear**: data.gov lists ODbL; no terms page found ([DailyMed](https://dailymed.nlm.nih.gov/dailymed/about-dailymed.cfm)) | Unknown | Prefer openFDA for the same SPL content until clarified | Open |
| dm+d (UK medicines) | Medicine coding (UK first, Q2) | Open Government Licence via TRUD ([TRUD dm+d licence](https://isd.hscic.gov.uk/trud/users/guest/filters/0/licence/9)) | OGL allows reuse; download needs a free TRUD account | Attribution. Repo policy: each deployment downloads its own weekly release, not committed | Checked (search) |
| SNOMED CT UK Edition | Conditions, allergies coding | SNOMED CT Affiliate licence + UK National Release licence ([TRUD UK licence](https://isd.hscic.gov.uk/trud/users/guest/filters/0/licence/10), [SNOMED licensing guide](https://docs.snomed.org/snomed-ct-practical-guides/vendor-introduction-to-snomed-ct/7-licensing)) | **Not redistributable in an open repo**; products containing SNOMED CT generally need SNOMED International Affiliate status and must sublicense users | Code must work with a user-supplied SNOMED release; never commit SNOMED content | Checked (search), **needs legal review** |
| emc (medicines.org.uk) SmPCs | UK labels | Site terms; no reuse permission found; automated access is a paid Datapharm API ([emc legal](https://medicines.org.uk/emc/landing/privacy-policy), [emc Intelligence](https://datapharm.com/products/emc-intelligence)) | **Assume not allowed** | Do not scrape. Investigate MHRA's own published SmPCs as an alternative | Checked (search): not usable as-is |
| PubMed / Europe PMC | Literature metadata, OA full text | Per article for full text | Metadata OK; full text varies by article licence | Store the licence per source record (already in schema) | Not yet checked |
| ClinicalTrials.gov | Results | Not yet checked | | | Not yet checked |
| EMA EPARs | EU regulatory reviews | Not yet checked | | | Not yet checked |
| UniProt | Protein data | Not yet checked | | | Not yet checked |
| PubChem | Compound data | Not yet checked | | | Not yet checked |
| LactMed | Lactation | Not yet checked | | | Not yet checked |
| Orphanet | Rare disease codes | Not yet checked | | | Not yet checked |
| LOINC | Lab codes | Not yet checked | Five codes used as identifiers in `vp_ingest` (creatinine, weight, height) | | Not yet checked: confirm the LOINC licence and its required notice before any release (W-54) |
| ICD-10 / ICD-11 | Diagnosis codes | Not yet checked | | | Not yet checked |
| FAERS | Adverse event signals only | Not yet checked | | | Not yet checked |
| Schlender et al. 2016, Clin Pharmacokinet 55:1573 (doi:10.1007/s40262-016-0422-3, PMC5107207) | Reference adult organ masses, blood flows, cardiac index, 30 to 100 y (`kb/drafts/physiology_adult_reference.json`) | **CC BY-NC 4.0** (stated in the article) | Draft records committed with attribution | **NonCommercial: incompatible with selling the app unless the numbers count as uncopyrightable facts, or Bayer/the authors grant permission.** Authors disclose Bayer employment (Q7 integrity signal: disclosed COI) | Checked (article XML), **needs legal review before any commercial release** |
| Hurtado et al. 2012, Health Phys 102:292 (doi:10.1097/HP.0b013e318235163f, PMC3859249) | ICRU-46 tissue densities | NIH author manuscript: "available for text mining ... fair use" | Factual values only, with attribution | Densities are ICRU-46 tabulated facts; confirm reuse of the facts is fine | Checked (article XML), legal review |
| Wayson et al. 2018, Phys Med Biol 63:165012 (doi:10.1088/1361-6560/aad313, PMC6343858) | ICRP 89 regional blood distribution | NIH author manuscript: "available for text mining ... fair use" | Factual values only, with attribution | As above | Checked (article XML), legal review |
| Björkman 2005, Br J Clin Pharmacol 59:691-704 (doi:10.1111/j.1365-2125.2004.02225.x, PMID 15948934, PMC1884855) | Midazolam fu, B:P, CL_u,i per kg liver, tissue Kp (`kb/drafts/drug_midazolam.json`) | © 2004 Blackwell Publishing; free to read in PMC, no open licence (PubMed copyright check) | Factual values only, with attribution and table locators; no text or figures copied | Values are cited facts; confirm reuse of the facts is fine. Read through PMC HTML; the reference list was not read verbatim | Checked (PMC HTML), legal review |
| Kvitne et al. 2023, Clin Pharmacokinet 62:981-987 (doi:10.1007/s40262-023-01257-z, PMID 37162619, PMC10338616) | Observed midazolam IV clearance and oral bioavailability in healthy volunteers (check value and CV) | **CC BY-NC 4.0** (stated in the article; © the authors) | Draft records committed with attribution | **NonCommercial, as Schlender 2016: legal review before any commercial release** | Checked (article), **needs legal review** |
| DrugBank | Not used | Commercial licence required (SPEC §6) | | Excluded | Decided |

## Implications of the proprietary licence (Q9, switched 2026-12-10)

0. **Before any commercial release, every "Checked (search)" and "Not yet checked" source must be
   confirmed for commercial use.** CC BY-SA, ODbL, CC0 and OGL all allow commercial use; the
   share-alike ones attach conditions to the data, not to our code.

1. **The code licence and the data licences are separate.** Whatever licence the code gets, KB
   records derived from ChEMBL, ClinPGx/PharmGKB or GtoPdb stay share-alike forever.
2. Keep share-alike-derived records identifiable (the `source → licence` link in the schema
   already does this), so a future commercial build can ship with or without them.
3. OSP Suite stays out of the shipped code under either candidate licence.
4. SNOMED CT content never goes in the repo; the app reads a release the hospital licenses.
