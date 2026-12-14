# UI audit (before the overhaul), 2026-12-14

Step 1 of the UI overhaul brief. Nothing in the app was changed for this audit.

## 1. What was run

| Item | Detail |
|---|---|
| App | Commit 45f032c, dev server plus the demo API (real simulations, made-up and draft data) |
| Patients | Typed into the doctor screen: healthy adult (F, 45 y, creatinine 70 µmol/L, midazolam 2 mg IV); pregnant at 22 weeks; elderly with CKD (M, 82 y, creatinine 250 µmol/L) taking an interacting medicine; child (8 y). Import with conflicts: the made-up FHIR file (two weights, one stale) |
| States | Every route empty; doctor result, loading, blocked (pregnant, child, interacting medicine); server unreachable on load and on run; import review with conflicts; static interaction check filled; simple model, whole body and interactions results; interactions with an 80-character medicine name |
| Sizes | 1280×800, 1440×900, 1920×1080, 2560×1440, 1024×768, each light and dark: 264 screenshots |
| Tools | Playwright (screens, text size, sideways scroll), axe-core (WCAG 2.2 AA plus best practice, 30 page states), Lighthouse 12 desktop on the production build (9 routes) |
| Kept in the repo | `docs/ui-audit/before/`: 1440×900 light and dark plus 1024×768 light (82 images, tall pages cut at 5,000 px). The full set is reproducible with `apps/web/scripts/ui-audit-capture.cjs` |

Could not be produced, because the app does not support them yet (not a UI choice):

* an elderly patient on 9 drugs and a 15-drug regimen: the doctor screen takes 1 drug, the Interactions screen at most 5 (the victim plus 4);
* 40 alerts: no screen produces more than a handful of warnings;
* a PDF with conflicts: import reads FHIR R4 JSON and CSV only (PDF is Phase 6, not built). The FHIR file with two weights was used instead.

## 2. Automated results

| Check | Result |
|---|---|
| axe, WCAG 2.2 A/AA | 0 violations in 30 page states (light and dark) |
| axe, best practice | 2 kinds: the research-use bar sits outside any landmark (every page); a heading level skips on the Interactions screen |
| Lighthouse accessibility | 100 on all 9 routes |
| Lighthouse performance | 100 on 8 routes; Evidence 90 (layout shift 0.172, above the 0.05 target, caused by the filter row moving when the record count loads) |
| Lighthouse best practices | 96 on Home and Patients (console error when saving patients is switched off), 100 elsewhere |
| First paint / largest paint | 0.4 s / 0.4 to 1.1 s (production build, desktop preset) |
| Sideways scroll, text under 12 px | None found at any size |
| Interactions run (3 medicines, 1,000 patients, 3 scenarios) | 32 to 34 s, with a progress bar and no cancel |

The automated checks pass. Most of the issues below are about layout, units and how safety information is shown, which these tools do not test.

## 3. Issues

IDs are referenced from later commits. Screenshot names are in `docs/ui-audit/before/`.

### Critical (could cause a clinical misread)

| ID | Screen | Issue | Evidence |
|---|---|---|---|
| UA-C1 | Every screen | The patient banner says "No patient loaded" while a patient is typed in and results for that patient are on screen. Sex, age, eGFR, pregnancy and allergies never appear in the banner. After import, the file's penicillin allergy is not shown anywhere outside the review table | `02-doctor-healthy-adult`, `04-import-conflicts` |
| UA-C2 | Simulate | Concentration units change between screens: the doctor screen shows µg/L, Whole body shows mg/L, Interactions takes Ki in mg/L and shows results in µg/L. A number copied between screens can be 1,000-fold off. "µg" is on the ISMP error-prone list (read as "mg") | `02-doctor-healthy-adult`, `07-wholebody-result`, `08-interactions-result` |
| UA-C3 | Evidence | Values are printed with trailing zeros ("6.00 percent", "18.00 percent"), one unit is garbled ("3600 cm·kg/m··4" for cm·kg/m⁴), and dimensionless values read "(no unit)". Trailing zeros are on the ISMP list (6.00 read as 600) | `01-empty-evidence` |

### Major (slows work or confuses)

| ID | Screen | Issue |
|---|---|---|
| UA-M1 | All | Content sits in one column about 1,030 px wide. At 1920 px more than half the screen is empty, at 2560 px about two thirds. There is no side panel for alerts, evidence or "Why?" |
| UA-M2 | Doctor | The result starts below the whole form (about 1,200 px down at 1440×900, below the fold) and the page runs to about 3,900 px. The key numbers, chart and body map are stacked, not side by side |
| UA-M3 | Doctor | Refusals appear in a red box at the bottom, far from the field that caused them, in developer wording ("reference_body: reference physiology covers ages 30 to 100 years; got 8.0 (BLOCKED: ...)"). The age field says "30 to 100" but accepts 8 with no inline message. Red is used for a refusal, which is not a danger |
| UA-M4 | Whole body, Interactions | Grade reasons are shown as code names ("DEMO_USER_PARAMETERS", "REFERENCE_BODY_UNVERIFIED") on Whole body and as plain unbulleted lines on Interactions; the doctor screen uses readable bullets. Three styles for the same thing |
| UA-M5 | Regimens | "Regimens" is a static interaction calculator plus the HLA check, not a regimen builder: no drug search, no dose rows, no timeline. The timeline and multi-drug set-up live on Simulate → Interactions |
| UA-M6 | Evidence | 500 rows rendered at once (page about 24,000 px tall); records are named by raw IDs ("ckd_epi_2021_cr.kappa_female"); the detail pane is empty until a click and sits far right; only 2 filters; layout shift 0.172 |
| UA-M7 | Import review | No view of the source document; the conflict box is not linked to its rows; each row's Accept/Edit/Reject radios stack vertically (3 lines per field); no keyboard flow; the review sits above the form and pushes it down |
| UA-M8 | Footer | "KB snapshot: none · Model: none" on every screen. "API: connected" stays green when /health answers but the API calls fail (seen with the drug list unreachable: the Drug field disappears and the footer still says connected) |
| UA-M9 | Shell | No breadcrumbs, command palette, keyboard shortcuts or save status. The theme switch sits in the navigation column |
| UA-M10 | Charts | No dose markers on the time axis; no crosshair shared between charts; no export; the organ chart and the plasma chart are separate and far apart; Whole body's tissue chart opens on a linear scale while plasma opens on log |
| UA-M11 | Body map | Schematic, cartoon-like figure; one figure for both sexes; no pregnancy variant (pregnancy is blocked anyway) |
| UA-M12 | Interactions | A 33 s run shows a progress bar only: no cancel, no stages, no partial result |
| UA-M13 | Whole body | About 30 free-typed inputs in a grid with no grouping by meaning and no mark of where each value came from |
| UA-M14 | Doctor | "Simulate" sits under the measured-levels section; after a run, "Download report" and "Keep as scenario A" appear above the result, so the actions move between states |

### Minor (polish)

| ID | Issue |
|---|---|
| UA-m1 | Research-use bar outside any landmark (axe best practice) |
| UA-m2 | Heading level skips on Interactions (axe best practice) |
| UA-m3 | Console error on Home and Patients when saving is switched off (Lighthouse 96) |
| UA-m4 | Number style varies: "1000 simulated patients" next to "1,000"; "28 +/- 8" next to "31 ± 9.9" |
| UA-m5 | Values in tables use the monospace face; the brief keeps mono for IDs and codes only |
| UA-m6 | Long medicine names wrap to 4 lines in the timeline labels |
| UA-m7 | The "RESEARCH USE ONLY" watermark crosses chart lines and numbers; it must stay, but it can sit lower in contrast behind data |
| UA-m8 | Navigation lists pages marked "later" (Validate, Admin) with the same weight as working ones |
| UA-m9 | "Clear" on Regimens has no confirmation or undo |

## 4. Heuristic review

| Nielsen heuristic | Verdict | Main issue |
|---|---|---|
| 1 Visibility of system status | Partial | Progress bars exist; footer status can be wrong (UA-M8); no save status |
| 2 Match with the real world | Partial | Clinical wording on the doctor screen; code names and raw IDs elsewhere (UA-M4, M6) |
| 3 User control and freedom | Weak | No undo, no cancel on long runs (UA-M12, m9) |
| 4 Consistency and standards | Weak | Units, grade reasons and number style differ by screen (UA-C2, M4, m4) |
| 5 Error prevention | Partial | Checklist and refusals stop bad runs, but limits are not checked at the field (UA-M3) |
| 6 Recognition rather than recall | Weak | Patient context is not in the banner, so it must be remembered (UA-C1) |
| 7 Flexibility and efficiency | Weak | No shortcuts, palette or density setting (UA-M9) |
| 8 Aesthetic and minimalist design | Partial | Calm palette, but long single-column pages and wasted width (UA-M1, M2) |
| 9 Help users recover from errors | Partial | Errors say what happened, not always what to do, and sit far from the cause (UA-M3) |
| 10 Help and documentation | Good | "How this was worked out", sources and assumptions on every result |

| Clinical safety rule (brief §6) | Verdict |
|---|---|
| 6.1 Alert tiers, grouping, acknowledgement | Not built: warnings are inline text; no tiers, counts or logged acknowledgement |
| 6.2 Never colour alone | Met: grade badge has a letter, warnings have an icon and words, organ shades have numbers |
| 6.3 ISMP display rules | Not met: "µg" everywhere, trailing zeros on Evidence (UA-C2, C3); Tall Man not needed yet (one drug) |
| 6.4 Data entry safety | Partial: units are fixed per field (no unit choice); no soft block for implausible values; imported values not marked once in the form |

## 5. Top 10 changes, by impact

1. A live patient banner built from what is typed or imported: sex, age, weight, eGFR, pregnancy, allergies as chips, alert counts; sticky (UA-C1).
2. One `Quantity` component and one concentration unit policy across every screen, with ISMP formatting (mcg, no trailing zeros, leading zero, thousands separators), Evidence included (UA-C2, C3).
3. A results workspace that uses the width: inputs fold to a summary after a run; key-metric strip on top; charts and body map side by side; a context panel for alerts, evidence and "Why?" (UA-M1, M2, M14).
4. Alerts in three tiers, with limits checked at the field and refusals written in plain words next to their cause (UA-M3, §6.1).
5. One `ConfidenceBadge` with readable reasons on every screen (UA-M4).
6. Evidence as a virtualised table with facets and a detail drawer; no layout shift (UA-M6).
7. A real Regimen Builder: dose rows, the timeline, a live pre-check; the static calculator and HLA check become parts of it (UA-M5).
8. Charts: dose markers, shared crosshair, export, small multiples next to the body map (UA-M10).
9. Import review as a split screen with linked conflicts and an A/E/R and J/K keyboard flow (UA-M7).
10. Shell: top bar with breadcrumbs, command palette, shortcut overlay, truthful status bar, density setting (UA-M8, M9).

## 6. Points that need your decision before step 2

* Fonts. The brief asks for Inter or IBM Plex Sans. The app uses Atkinson Hyperlegible, chosen because it separates 0/O and I/l/1, which matters for doses. IBM Plex Sans with Plex Mono for codes keeps most of that (Plex Mono has a dotted zero; Plex Sans has a plain zero).
* "mcg" instead of "µg" on screen. The API keeps sending µg/L (pint units); the screen would print mcg/L. Reports would follow the screen.
* Backend needs. Several brief items cannot be done in the frontend alone; they are listed in `docs/UI_BACKEND_REQUESTS.md`.
