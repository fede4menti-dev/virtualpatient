# Regulatory position (P0-17)

Status: **DRAFT v0.1**, written by the engineering agent from public sources on 2026-12-10.
This is not legal or regulatory advice. A UK regulatory affairs specialist and a Clinical Safety
Officer must review it before any decision is based on it. Statements I could not confirm are
marked **(to confirm)**.

## 1. What the product is, for regulatory purposes

VirtualPatient predicts drug exposure, interactions and effects for an individual patient to
inform prescribing. Software with a medical purpose for individual patients is, in my reading of
MHRA guidance, likely to be **software as a medical device (SaMD)** in Great Britain
**(to confirm with a specialist)**. Until it has been through conformity assessment it is shown
as "Research use only. Not validated for clinical use." on every screen, and it must not be
marketed or labelled for clinical use (SPEC §12).

## 2. UK framework (first market, Q2)

| Area | Instrument | Where we stand |
|---|---|---|
| Device regulation | UK Medical Devices Regulations 2002 (as amended), MHRA | Classification not yet determined **(to confirm)**. The UK is mid-reform: the MHRA published draft Medical Devices (Amendment) Regulations 2026 on 8 May 2026 with a call for evidence; commentators read the draft as folding software into the active-device classification rules rather than copying EU Rule 11. I could not confirm whether the amendments are in force as of December 2026 **(to confirm on legislation.gov.uk)** |
| Post-market | GB post-market surveillance requirements (in force since 2025) | Needs a PMS plan and incident reporting route before any clinical use |
| Software and AI | MHRA "Software and AI as a Medical Device" guidance and change programme; a dedicated AI-as-a-medical-device framework is expected in 2026 | The engine is mechanistic (no machine-learned model in the clinical path). AI is used only to draft evidence records, which people must verify; whether the AI framework still applies to that use is **to confirm** |
| NHS clinical safety | DCB0129 (manufacturer) and DCB0160 (deploying organisation), mandatory under section 250 of the Health and Social Care Act 2012. Current versions DCB0129 v4.2 and DCB0160 v3.2; a national review closed on 11 Sep 2026 with no revised version published that I found | Needs a named Clinical Safety Officer, a clinical risk management plan, a hazard log (`RISK_REGISTER.md` is the start of it) and a clinical safety case report |
| Data protection | UK GDPR and Data Protection Act 2018 | Health data is special-category. Design: patient data stays on premises (internal network, REQ-091); no patient data in the repository; AI extraction of patient documents must run locally or under a data processing agreement (SPEC §5) |
| Terminology | SNOMED CT UK edition, dm+d (NHS TRUD licences) | Downloaded per deployment, never stored in the repository (`DATA_SOURCES.md`) |

## 3. Standards we build the process to

| Standard | Purpose | How the repository supports it today |
|---|---|---|
| IEC 62304 | Software life cycle | Requirements with IDs (`REQUIREMENTS.md`), design items (`ARCHITECTURE.md`, DES-xxx), requirement-to-test matrix generated and checked in CI (`TRACEABILITY.md`), small reviewed commits, CI gates. Software safety class not yet assigned **(to decide with the CSO)** |
| ISO 14971 | Risk management | `RISK_REGISTER.md`, one row per hazard with controls and the test that verifies each control; updated with every feature |
| IEC 62366-1 | Usability engineering | Accessibility checks (WCAG 2.2 AA) on every page; formative usability studies with clinicians not yet started |
| ISO 13485 | Quality management system | Not in place. Needed before conformity assessment |
| ASME V&V 40 / FDA credibility of computational models | Model credibility | Plan in `VALIDATION.md`; numerical verification done; clinical validation not started |

## 4. Later markets (not yet in scope)

* **EU:** MDR (EU) 2017/745; software classification by Rule 11 is likely to put prescribing support at class IIa or higher **(to confirm)**. GDPR.
* **US:** FDA. Clinical decision support software guidance (2022) sets criteria for software that is not a device; software that predicts patient-specific exposure to drive dosing is unlikely to meet them **(to confirm)**. HIPAA for deployments in the US.

## 5. What has to happen before any clinical use

1. A regulatory specialist determines the intended purpose statement and classification.
2. A qualified Clinical Safety Officer is appointed and owns the hazard log and safety case (DCB0129).
3. A quality management system (ISO 13485) is set up.
4. Every parameter on the clinical path is verified by two people (REQ-021); drug models are validated against clinical data (REQ-060 to REQ-062).
5. Usability studies with clinicians (IEC 62366-1).
6. Conformity assessment appropriate to the class, then registration with the MHRA.

## Sources (read 2026-12-10)

* MHRA, [Software and AI as a medical device](https://www.gov.uk/government/publications/software-and-artificial-intelligence-ai-as-a-medical-device/software-and-artificial-intelligence-ai-as-a-medical-device)
* Government response to the consultation, [chapter 10: software as a medical device](https://www.gov.uk/government/consultations/consultation-on-the-future-regulation-of-medical-devices-in-the-united-kingdom/outcome/chapter-10-software-as-a-medical-device)
* Hill Dickinson, [Update to the medical devices regulatory regime](https://www.hilldickinson.com/our-view/articles/update-to-the-medical-devices-regulatory-regime-key-proposals-and-implications/) (draft amending regulations, 8 May 2026)
* Mondaq / Arnold & Porter, [Draft UK medical device amending regulations](https://www.mondaq.com/uk/healthcare/1787718/draft-uk-medical-device-amending-regulations-key-proposals-and-mhra-call-for-evidence)
* NHS England, [National review of DCB0129 and DCB0160](https://www.england.nhs.uk/long-read/national-review-of-clinical-risk-management-standardsdcb0129-and-dcb0160-supporting-information/)
* NHS Digital, [DCB0160](https://digital.nhs.uk/data-and-information/information-standards/information-standards-and-data-collections-including-extractions/publications-and-notifications/standards-and-collections/dcb0160-clinical-risk-management-its-application-in-the-deployment-and-use-of-health-it-systems)
