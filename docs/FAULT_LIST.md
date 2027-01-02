# Fault list: what eight testers broke, and what was done about it
Eight testers drove the real app in a real browser on 2026-12-23 (desktop, laptop and
phone sizes, light and dark), pressing every control and typing what a tired person types.
Every fault they found is below, worst first, each with a box that is ticked when the fix
is in and a test holds it there. Their ideas for the product are at the end, followed by the
faults found after that session.
Severity: **critical** could make a clinician read a wrong number as a right one; **major**
wastes time or hides meaning; **minor** is polish.

## Critical (37)

### F-001 A finished result stays on screen, presented as current, after the inputs are changed
- **Where**: Doctor screen
- **How to see it**: http://127.0.0.1:5173/simulate (Doctor screen). Female, Age 50, creatinine 80, Midazolam, Intravenous bolus, Dose 5, 1 dose, tick "None of these apply", press Simulate and wait ~22 s. Now type 500 in the Dose box. Then also click Male and click "Intravenous infusion (constant rate)". Do not press Simulate again.
- **What happens**: The whole results block is unchanged and unmarked. The heading still reads "Midazolam, intravenous: what to expect in a patient like this" and the headline cards still read 25.6 mcg/L / 0.173 mcg/L / 162 mcg·h/L — the answer for 5 mg in a female given a bolus — while the form above says 500 mg, male, infusion. Nothing on the page contains the words out of date, stale, changed, or re-run; I grepped the result region for them. Pressing Simulate at that point is additionally silent (see the blocked-submit finding), so the stale block can persist indefinitely.
- **What should happen**: As soon as any field that feeds the request differs from the request that produced the shown result, the result must be visibly marked as no longer matching the inputs (dim it, overlay "Inputs changed — press Simulate", or clear it). A clinician must never be able to read a 5 mg answer off a screen whose dose box says 500 mg.
- **Likely cause**: apps/web/src/pages/Doctor.tsx:583 — `{run.kind === "done" && <DoctorResults …/>}` renders unconditionally; no comparison is made between `run.req` and the current field state.
- **Fixed**: [x]

### F-002 With measured levels, the top headline cards show the pre-update population numbers under "what to expect in a patient like this"
- **Where**: Doctor screen
- **How to see it**: Doctor screen. Female, Age 50, creatinine 80, Midazolam, IV bolus, Dose 5, 1 dose, "None of these apply". Click "Add a measured level", enter time 1 h, concentration 80 mcg/L, Assay CV 10, Assay SD 2. Simulate (~25 s). Read the three big cards at the top of the result, then open the "Measured levels" tab and read its three cards.
- **What happens**: Top cards (directly under the heading "Midazolam, intravenous: what to expect in a patient like this", in the largest type on the page, with no qualifier of any kind): 25.6 mcg/L at 1 h and AUC 162 mcg·h/L. The Bayesian-updated, patient-specific answer in the tab below: 60.2 mcg/L and AUC 639 mcg·h/L — about 4x the exposure. The plasma chart underneath is correctly captioned "before using the measured levels", but the headline cards are not, so the first and largest numbers a reader sees are the ones that ignore the patient's own measured level.
- **What should happen**: Once a TDM update exists it is the answer for this patient: either the headline cards must show the updated values, or they must be labelled "before the measured levels" as emphatically as the chart is, with the updated numbers given equal or greater prominence rather than being one click away behind a tab.
- **Likely cause**: apps/web/src/pages/Doctor.tsx:924-932 renders `data.headline` with no "before" qualifier, while apps/web/src/pages/Doctor.tsx:956-957 does qualify the chart title; the updated set `data.tdm.headline_after` is only rendered inside the tab (Doctor.tsx:746-750).
- **Fixed**: [x]

### F-003 A malformed API reply replaces the whole app with a raw stack trace and no way to recover
- **Where**: Doctor screen
- **How to see it**: Doctor screen, fill a valid run (Female/50/80/Midazolam/IV bolus/5 mg/1 dose/None of these apply). Intercept the response so the server returns HTTP 200 with a short but valid JSON body, e.g. `page.route('**/clinician/simulate', r => r.fulfill({status:200, contentType:'application/json', body:'{"drug":"Midazolam","route":"iv_bolus"}'}))`. Press Simulate. (A truncated or partially-deployed API response does the same.)
- **What happens**: The entire page is replaced by React Router's default error screen: "Unexpected Application Error! Cannot read properties of undefined (reading 'egfr_ml_min_173')" followed by a raw TypeError stack trace naming src/pages/Doctor.tsx and react-dom internals. `document.querySelector('main')` and `('form')` are both null; I counted 0 buttons and 0 links on the page. Every patient field, checklist answer and regimen the clinician typed is lost, and the only escape is typing a URL or reloading.
- **What should happen**: The response should be validated before use, and the screen should show a plain-language failure ("The server sent a reply this version cannot read — the form below is still as you left it") inside an error boundary that keeps the shell, the form contents and a Try again control. A clinical tool must never show a JavaScript stack trace.
- **Likely cause**: apps/web/src/pages/Doctor.tsx:98-113 — `useBannerPatient({ … egfr: { value: shown.data.kidney.egfr_ml_min_173 … } })` dereferences `data.kidney` with no guard; `runClinician` (apps/web/src/sim/clinicianApi.ts:268-269) casts the body with `as ClinicianResponse` without validating it, and there is no route-level error boundary.
- **Fixed**: [x]

### F-004 The downloadable HTML report writes "ug/L" and trailing zeros, breaking the project's own ISMP rules, and the button carries no warning
- **Where**: Doctor screen
- **How to see it**: Run any simulation on the Doctor screen, then press "Download report (HTML)" in the result header and open the saved file. (Same content via `curl -s -X POST http://127.0.0.1:8000/api/v1/demo/clinician/report -H 'content-type: application/json' -d '{"sex":"female","age":{"value":50,"unit":"year"},"creatinine":{"value":80,"unit":"umol/L"},"exclusions":[],"confirmed_none":true,"drug":"midazolam","route":"iv_bolus","dose":{"value":5,"unit":"mg"},"number_of_doses":1}'`.)
- **What happens**: The 16,864-byte file contains 5 occurrences of `ug/L` and zero occurrences of `mcg`: `<td>25.6 ug/L`, `<td>162 ug*h/L`, `<td>16.3 to 39.8 ug/L`. It also carries trailing zeros and abbreviations the screen forbids: `<td>5.0 mg`, `<td>50.0 yr`, `<td>80.0 µmol/L`. The Doctor screen's button is labelled only "Download report (HTML)" with no caveat; the admission that this file breaks the rules is buried on a different page (/reports: "micrograms are not written as mcg, and some numbers keep a trailing zero").
- **What should happen**: The exported file must obey the same formatter as the screen (mcg, mcg·h/L, 5 mg, 50 years). "ug" is on the ISMP error-prone list precisely because it is misread as "mg" — a 1000-fold error — and this is the artefact a clinician prints and passes on. Until the server is fixed, the button itself must carry the warning, not a page the user may never visit.
- **Fixed**: [x]

### F-005 Downloaded server HTML report drops safety text that the printed report carries
- **Where**: Evidence, validation and reports
- **How to see it**: http://127.0.0.1:5173/simulate → Doctor screen → Female, Age 55, creatinine 80, Midazolam, Intravenous bolus, Dose 5, 1 dose, "None of these apply" → Simulate. Go to /reports. Click "Download the server's HTML report", open the saved virtualpatient-report-*.html, and compare it with the on-screen sheet.
- **What happens**: The saved file has no "Alerts" section at all. The sentence "No safety checks for this drug yet: QT, organ toxicity and dose-limit checks are not built, so no safety alert does not mean the regimen is safe." is absent (grep count 0 in the file, 1 on screen), as is the sub-heading "Decision support only. Not a prescription. The clinician decides." Both artefacts carry the same snapshot ID f027659e7e6d… and the same numbers, so they look interchangeable, yet only one warns that an empty alert list does not mean safe.
- **What should happen**: Two renderings of the same run must carry the same safety wording. The server report should reproduce the Alerts block verbatim, including the "no safety checks exist yet" sentence, or the download should be withheld until it does.
- **Likely cause**: apps/web/src/pages/Reports.tsx:214 builds the Alerts list in the browser only; the server template (POST /api/v1/demo/clinician/report) has no equivalent.
- **Fixed**: [x]

### F-006 Downloaded server HTML report breaks the project's own unit and number rules
- **Where**: Evidence, validation and reports
- **How to see it**: Same run as above; open the downloaded virtualpatient-report-*.html.
- **What happens**: The file reads "26 ug/L", "17 to 39.5 ug/L", "172 ug*h/L", "Dose 5.0 mg", "Age 55.0 yr", "Serum creatinine 80.0 µmol/L". The screen sheet for the same run reads "26 mcg/L", "172 mcg·h/L", "Dose 5 mg", "55 years", "80 µmol/L". The only warning is a paragraph on the Reports screen; it is not inside the file, so once the file is saved, mailed or printed the reader sees "ug" and "5.0 mg" with nothing telling them the rules were broken.
- **What should happen**: "mcg" never "ug", no trailing zero (5 mg, 55 years, 80 µmol/L), "mcg·h/L" not "ug*h/L". If the server cannot yet comply, the generated file must carry the warning in its own banner rather than only on the screen that produced it.
- **Likely cause**: apps/web/src/pages/Reports.tsx:412 (report-server-note) acknowledges the defect but the file still ships; the formatting lives only in apps/web/src/ui/format.ts and sim/clinicianApi.ts showUnit().
- **Fixed**: [x]

### F-007 The printed report has no date and pages 2+ carry no patient, drug or safety banner
- **Where**: Evidence, validation and reports
- **How to see it**: /reports after a run → "Print or save as PDF" (or page.emulateMedia({media:'print'}) and print to PDF at A4). The sheet is 3 printed pages.
- **What happens**: Nowhere on the report is there a date or time of the run, nor who produced it. Page 1 carries the "Research use only. Not validated for clinical use." banner, the drug, the patient and the grade; pages 2 and 3 carry none of these and no page numbers — page 2 opens mid-sentence with "brief spike at each dose…" and page 3 opens with "A-0027 / A-0028". A loose page 2 or 3 is unidentifiable and unmarked.
- **What should happen**: A running head on every printed page with drug, patient summary, snapshot ID and "Research use only / not a prescription", a "Page n of m" footer, and a generated-on timestamp in the Patient or header block.
- **Likely cause**: apps/web/src/pages/Reports.tsx:100 (ReportSheet) emits one flat article; apps/web/src/index.css:900 @media print hides chrome but adds no repeated header/footer.
- **Fixed**: [x]

### F-008 Results stay on screen unchanged after the inputs are edited, with nothing marking them out of date
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: http://127.0.0.1:5173/simulate → "Interactions (expert)" → "Fill in made-up example" → "Run interaction" (≈80 s). When the result appears, change "Dose (mg)" in "Patient and victim medicine" from 2 to 999. Same on "Whole body (expert)": example → run (≈27 s) → change "Dose (mg)" 100 → 5000.
- **What happens**: Every result stays exactly as it was: AUC ratio "4.21× median, 90% of simulated patients: 3.44× to 4.38×", the static cross-check 5.73×, the interaction matrix, all band charts and the Kp/tissue table. Nothing greys out, nothing says the numbers no longer match the form. On the Interactions tab the "Planned doses" timeline above the button updates live to "999 mg" while the "Doses simulated" timeline below still says "2 mg" — two contradictory doses on one screen. The whole-body result echoes no dose at all, so there is no way to tell which dose produced 43 mg/L lung peak.
- **What should happen**: Any edit to a field that feeds the run must immediately mark the shown result stale (dim it, badge it "Inputs changed since this run", or clear it), and every result block should echo the inputs it was computed from (drug, dose, schedule, samples, seed).
- **Likely cause**: apps/web/src/pages/Interaction.tsx:613 and apps/web/src/pages/WholeBody.tsx:277 — `run` state is never invalidated by the `edited()`/`set()` handlers
- **Fixed**: [x]

### F-009 Scrolling the page with the cursor over a focused number field silently changes the value
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Interactions tab → "Fill in made-up example" → click into "Dose (mg)" (2) → scroll the mouse wheel down 500 px to read the rest of the form. Same on Whole body: example → click the "Adipose" Kp box (6) → scroll down.
- **What happens**: Dose silently became 1 mg (2 → 1) and the page did not scroll at all — the wheel was swallowed by the input. Adipose Kp silently became 5 (6 → 5). No visual cue, no highlight, no undo. Every numeric field on both expert forms behaves this way, including dose, interval, number of doses, Ki, kinact, fm and all 11 Kp boxes.
- **What should happen**: Number inputs must ignore the wheel (`onWheel={e => e.currentTarget.blur()}` or `onWheel={e => e.preventDefault()}`) so scrolling scrolls the page. On a form that produces doses this is a wrong-number hazard.
- **Likely cause**: apps/web/src/pages/WholeBody.tsx:446-472 (the shared `Num` component used by both expert forms) and apps/web/src/pages/Simulate.tsx:349-377
- **Fixed**: [x]

### F-010 A plausible typo in "Number of doses" replaces the whole app with a raw React stack trace and loses all typed work
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Interactions tab → "Fill in made-up example" → in "Patient and victim medicine" set "Number of doses" to 200000 (an extra-zeros typo) and "Time between doses" to 12.
- **What happens**: The entire page is replaced by the React Router dev error screen: "Unexpected Application Error! Maximum call stack size exceeded — RangeError: Maximum call stack size exceeded at DoseTimeline (http://127.0.0.1:5173/src/components/DoseTimeline.tsx:41:20) …" followed by ten frames of react-dom internals and "Hey developer 👋 You can provide a way better UX than this…". Nav rail, tabs and every typed value are gone; only a reload recovers, and the reload starts an empty Doctor-screen form. At 1000 doses (also a plausible typo) it does not crash but takes ≈3 s per keystroke and paints 1018 overlapping dots in a 780 px lane.
- **What should happen**: Clamp "Number of doses" to a sane maximum (the server already refuses <1) and refuse to build a timeline beyond a few hundred marks, showing "1,000 doses — too many to draw; shown as a table". An error boundary around the Simulate page must keep the shell and the form alive.
- **Likely cause**: apps/web/src/components/DoseTimeline.tsx:72 `Math.max(0, ...lines.flatMap(...))` spreads the whole array; fed by apps/web/src/pages/Interaction.tsx:179 `doseTimes` / :656 via `planned()`, which has no upper bound
- **How it was fixed**: the count is capped at the server's own MAX_DOSES (200), served to the box, so 200,000 is refused in words ("Number of doses cannot be more than 200 here.") before any timeline is built. Re-probed at 200,000, 1,000 and 201: the shell stays, no page error, no stack trace.
- **Fixed**: [x]

### F-011 Switching tabs throws away the entire expert form with no warning
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Interactions tab → "Fill in made-up example" (fills ≈40 fields, 2 enzymes, 2 medicines) → click "Whole body (expert)" → click "Interactions (expert)" again. Also: start "Run interaction", then switch tabs mid-run.
- **What happens**: Age is "", every field is empty, enzymes are back to 1 and medicines back to 1. An in-flight run is orphaned: the button snaps back from "Simulating 1,000 patients 4 ways…" to "Run interaction" and the 80 s of computation is thrown away with no message. The same happens on Whole body (Dose 100 → ""). There is no confirmation and no way to get the values back.
- **What should happen**: Tab panels must keep their state (lift it, or keep the panels mounted). At minimum, warn before discarding a filled expert form, and keep an in-flight run alive or say it was cancelled.
- **Likely cause**: apps/web/src/pages/Simulate.tsx:95-104 — the tab switch unmounts `InteractionSim`/`WholeBodySim`, destroying all `useState`
- **How it was fixed**: every field of both expert forms moved to useKept (apps/web/src/shell/keptState.ts), which holds the value in memory, outside React's tree, so a tab switch no longer touches it. Re-probed: 200,000 typed into the dose count survives Whole body → Interactions and back. In memory only, never in browser storage, because SPEC §12 forbids patient data at rest.
- **Fixed**: [x]

### F-012 Staleness threshold and assessment date change after a read, but the shown checks still come from the old read
- **Where**: Import, review and patients
- **How to see it**: http://127.0.0.1:5173/simulate > open "Import from a patient file" > "Load made-up FHIR file" > set "Flag values older than (days)" to 0 > "Read file". Then, without pressing "Read file" again, type 9999 in that box and set Assessment date to 2000-01-01.
- **What happens**: The Checks column still reads "Warning: 22 days old (older than the 0 days you set)" on the creatinine row while the box on screen says 9999 and the date says 2000-01-01. Nothing says the table is from an earlier read. The reverse order is worse: read with 9999 (no stale warnings at all), then set the box to 0 and the table still shows no staleness warning, so a 1055-day-old weight looks fresh. "Use reviewed values" then silently sends the OLD request (result.req), not what is on screen.
- **What should happen**: When reference_date or stale_after_days changes after a result exists, the table must either be re-checked automatically or be visibly marked out of date ("These checks used 0 days / 23 Dec 2026. Read the file again.") with the decision controls disabled until it is re-read.
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:111 (req snapshot in result) and :304 (table rendered from result with no comparison against refDate/stale)
- **Fixed**: [x]

### F-013 "Read file" has no busy state, fires concurrent requests, and an older response overwrites a newer one
- **Where**: Import, review and patients
- **How to see it**: Same panel. (a) Click "Read file" three times quickly: 3 POSTs to /api/v1/demo/ingest/import, button never disables and never changes label. (b) With page.route delaying the first import by 6 s: set threshold 0, click "Read file", then set 9999 and click again.
- **What happens**: (a) 3 concurrent imports; during a 6 s import the panel shows nothing at all (no spinner, no "Reading..."), so a user clicks again. (b) The fast 9999 result renders first, then the slow 0-day result lands and replaces it, so the table ends up showing checks from the superseded request while the box reads 9999. Same with the 44 s import of a 4 MB bundle: the screen looks idle the whole time.
- **What should happen**: Disable the button and show "Reading file..." while a read is in flight; abort the previous request (AbortController, as the Doctor screen does) so only the newest response can ever render.
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:107-123 (onImport: no state, no abort, no disabled attribute)
- **How it was fixed**: the panel keeps a `reading` flag: the button is disabled, says "Reading file...", carries aria-busy, and the message line names the file. A read sequence number means only the newest answer can render. Tested in apps/web/e2e/import.spec.ts with a three-second first answer: one request, the button refuses a second press, and the slow first answer never replaces the fast second one.
- **Fixed**: [x]

### F-014 Changing a decision after "Use reviewed values" leaves the filled-in patient and the applied panel stale with no warning
- **Where**: Import, review and patients
- **How to see it**: Import the made-up FHIR file, accept c1,c2,c3,c6,c7, accept weight c4 (64 kg), reject c5 (69 kg), press "Use reviewed values". Then in the same still-open table reject c3 (creatinine) and flip the weight conflict to c5.
- **What happens**: The Doctor screen's creatinine box still holds 72 and the panel still says "Weight 64 kg". No message says the applied values no longer match the review above them, and the Simulate button is live.
- **What should happen**: Any change to a decision after an apply must mark the applied panel as out of date (or clear the filled-in fields) and say "Press Use reviewed values again".
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:203-217 / apps/web/src/pages/Doctor.tsx:240 (imported panel has no link back to the current choices)
- **How it was fixed**: the panel stamps the decisions it was built from (`builtWith`) and compares that stamp with the current choices, so changing a decision after "Use reviewed values" says the filled-in patient no longer matches the review.
- **Fixed**: [x]

### F-015 A second import keeps the first file's values in the form while saying those fields are not in the file
- **Where**: Import, review and patients
- **How to see it**: Import made-up-patient.fhir.json, review everything, "Use reviewed values" (form now holds Female, age 45, creatinine 72). Then upload a CSV with only creatinine+weight, read it, REJECT every row, and press "Use reviewed values" again.
- **What happens**: The panel says "Filled in from the reviewed file. Not in the file, enter by hand: sex, birth_date, creatinine." while the form still holds Female / 45 / 72 from the first document. The panel never names which file it came from, so values from document A are simulated under the heading of document B.
- **What should happen**: Applying a new file should clear the fields it does not provide (or name the file and value for every field it kept), and the panel must name the document each value came from.
- **Likely cause**: apps/web/src/pages/Doctor.tsx:122-127 (onBuilt only sets non-null fields and never clears)
- **How it was fixed**: onBuilt in apps/web/src/pages/Doctor.tsx now replaces every field the file covers and clears every field it does not, so no value from an earlier document can survive into a later one.
- **Fixed**: [x]

### F-016 Loading another file silently throws away an in-progress review
- **Where**: Import, review and patients
- **How to see it**: Import the made-up FHIR file, make several decisions (progress shows "4 of 7 reviewed"), then click "Load made-up lab report (PDF)" (or choose any file in the File picker).
- **What happens**: The whole review table and all decisions vanish instantly. The only new text is "Loaded: made-up-lab-report.pdf". No confirmation, no undo, no record of the work done.
- **What should happen**: Ask before discarding a review with decisions in it ("Discard 4 reviewed values and read another file?"), or keep the previous review until the new file is actually read.
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:91-96 (load() resets result and choices unconditionally)
- **How it was fixed**: load() counts the reviewed values and asks before discarding them ("Discard 3 reviewed values and read X instead?"). The review also survives a tab switch, because it is held in useKept.
- **Fixed**: [x]

### F-017 An edited value gets no plausibility check: creatinine 999999 umol/L is accepted into the simulation
- **Where**: Import, review and patients
- **How to see it**: Import the made-up FHIR file, set creatinine (c3) to Edit, type 999999 in New value, leave Reason empty, review the rest, press "Use reviewed values".
- **What happens**: No warning at any point. The Doctor screen's "Serum creatinine" box is filled with 999999 and the run is ready to go. Via the API the same edit is logged as after: "1e+06 umol/L" (exponent notation in a clinical audit entry). The extraction path does have a range check (a CSV creatinine of -5 is blocked with "-5 is not > 0"), so the edit path is the only unchecked way in.
- **What should happen**: An edited value must pass the same checks as an extracted one, plus a plausible-range warning (serum creatinine roughly 20-1500 umol/L), and must be refused or clearly flagged above that.
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:499-538 (edit inputs are untyped text with no validation) and the server's build endpoint, which only re-runs the extraction issues
- **Fixed**: [x]

### F-018 Pressing E to edit puts the caret after the original number, so typing the correction concatenates it
- **Where**: Import, review and patients
- **How to see it**: Import the made-up lab report (PDF). Focus the first table row, press J J to reach the creatinine row (80 umol/L), press E, and type the corrected value 123.
- **What happens**: The New value box reads 80123 (not 123). Typing letters works too: "80123jar". That 80123 umol/L then passes straight through "Use reviewed values" into the creatinine field.
- **What should happen**: Focusing the edit box from the keyboard flow should select the existing text (or start empty), and the box should reject non-numeric input for numeric fields.
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:190-195 (focus() without select())
- **How it was fixed**: the edit box is selected, not just focused, so typing replaces the original number instead of being appended to it.
- **Fixed**: [x]

### F-019 Every uncertainty range on the Doctor screen is printed without its unit
- **Where**: Look, layout and typography
- **How to see it**: http://127.0.0.1:5173/simulate → Female, Age 58, Serum creatinine 75, Drug Midazolam, Intravenous bolus, Dose 5, Number of doses 3, Time between doses 6, tick "None of these apply", press Simulate. Read the three readout tiles and the "Levels in the organs" list.
- **What happens**: Tile 1: "33.8 mcg/L median" then "90% of simulated patients: 21 to 57.4" — no unit. Tile 2: "0.432 mcg/L median" / "90% of simulated patients: 0.0959 to 2.84". Tile 3: "539 mcg·h/L median" / "363 to 929". The organ list repeats it 11 times ("38.6 mcg/L" then "90% range 24.2 to 65"), and the clearance line reads "27.8 L/h (90% of simulated patients 15.8 to 41.5)". Three tiles sit side by side in one row with wildly different scales (33.8, 0.432, 539), so a bare "21 to 57.4" under one of them and "0.0959 to 2.84" under the next is exactly the layout in which a magnitude misread happens.
- **What should happen**: Every range carries the same unit as the median it belongs to, e.g. "90% of simulated patients: 21 to 57.4 mcg/L". The median already uses showUnit(); the range should too.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/Doctor.tsx:677 (also Doctor.tsx:735, Doctor.tsx:1021, components/BodyMap.tsx:273)
- **Fixed**: [x]

### F-020 Three tabs of the Simulate screen use three different unit systems for the same quantities
- **Where**: Look, layout and typography
- **How to see it**: http://127.0.0.1:5173/simulate — read the Doctor screen result units, then click the "Whole body (expert)" tab, then "Simple model".
- **What happens**: Doctor screen reports plasma concentration in mcg/L and kidney function as "eGFR 79.5 mL/min/1.73 m²". The Whole body tab asks for "Target lower (mg/L)" / "Target upper (mg/L)" and "Glomerular filtration rate (mL/min)". The Simple model tab also uses "Target lower (mg/L)". So a target typed as 0.05 on one tab is the same number as 50 on another, and GFR is body-surface-normalised on one tab but not on the other, with nothing on screen saying so.
- **What should happen**: One display unit per quantity across the whole product (mcg/L for plasma concentration), or an explicit unit selector with the conversion stated. GFR must be labelled consistently (mL/min/1.73 m² everywhere, or clearly marked as absolute mL/min).
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/WholeBody.tsx and pages/Simulate.tsx (Simple model) label strings vs pages/Doctor.tsx
- **How it was fixed**: the expert boxes keep mg/L, which is the unit the models they reproduce are published in, and each one now prints its own value in the product's reporting unit under the box ("20 mg/L is 20,000 mcg/L, the unit every result in this app is reported in", apps/web/src/ui/format.ts alsoInMicrogramsPerLitre). The whole-body GFR box says what it is: "Absolute, not normalised to 1.73 m². The doctor screen reports eGFR in mL/min/1.73 m², which is a different number for the same kidney." No value is converted behind the reader's back, which SPEC §14 forbids.
- **Fixed**: [x]

### F-021 HLA result stays on screen after the drug and the genotype are changed, contradicting both
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → HLA hypersensitivity check. Drug = carbamazepine, HLA-B*15:02 = Positive (carrier), press "Check HLA risk". Then change Drug to abacavir and HLA-B*15:02 to Negative and HLA-A*31:01 to Positive. Do not press the button again.
- **What happens**: The result card still reads "Guideline row found: HLA-B*15:02 positive and any HLA-A*31:01 genotype… Greater risk of carbamazepine-induced SJS/TEN" and quotes "If patient is carbamazepine-naïve, do not use carbamazepine." — while the form above it says abacavir, B*15:02 Negative, A*31:01 Positive. Screenshot: /tmp/claude-0/s/757014597005/scratchpad/probe/reg_12_hla_stale.png
- **What should happen**: Changing the drug or any allele radio must clear the result (or mark it "out of date — press Check HLA risk again"). A hypersensitivity recommendation that names a drug the user is no longer asking about is a direct clinical misread.
- **Likely cause**: apps/web/src/pages/HlaPanel.tsx:35 — `run` is never reset when `drug` or `geno` change; setDrug/setGeno (lines 83, 103) only touch the inputs.
- **Fixed**: [x]

### F-022 Interaction AUC ratio stays on screen after the inputs are edited
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → open "Static interaction calculator (expert, numbers you type)" → "Fill in made-up example" → Calculate. Wait for the result, then change "fm: share of clearance through the affected enzyme" from 90 to 10.
- **What happens**: The panel keeps showing "AUC ratio 4.58", the factor table (A liver 0.333, gut 0.0909) and the summary sentence, with no indication that fm is now 10%. Screenshot: /tmp/claude-0/s/757014597005/scratchpad/probe/reg_09_stale.png
- **What should happen**: Any edit to fm, Fg, the inhibitor concentrations, a mechanism checkbox or a mechanism constant should clear the result or mark it stale before the user can read it as current.
- **Likely cause**: apps/web/src/pages/Regimens.tsx:154-155 — `set()` only updates `v`; `run` keeps its `done` payload.
- **Fixed**: [x]

### F-023 Two Calculate presses race: the older answer can land last and be shown for the newer inputs
- **Where**: Regimen builder and regimens
- **How to see it**: Script /tmp/claude-0/s/757014597005/scratchpad/probe/reg_26_race.cjs. On /regimens, open the static calculator, use page.route to make the first POST to /api/v1/demo/ddi/static take 6 s and later ones 0.3 s. Fill the example, press Calculate, change fm to 10, press Calculate again.
- **What happens**: The fast second answer appears (AUC ratio 1.01), then 6 s later the first answer overwrites it: the panel ends up showing "AUC ratio 99.9" next to fm = 10. The button is never disabled while a request is in flight (isDisabled() === false), so repeated clicks queue more requests.
- **What should happen**: Disable Calculate while a request is in flight, or tag each request and ignore any response that is not the newest (AbortController / request id).
- **Likely cause**: apps/web/src/pages/Regimens.tsx:164-189 — a bare `await fetch` with no abort and no sequence number; whichever response resolves last calls setRun.
- **Fixed**: [x]

### F-024 "Infusion runs (h)" in the builder is handed to the doctor screen as minutes — a 60× error
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → search "mid", pick Midazolam → Dose 7.5 mg, Route "Intravenous infusion (constant rate)", Number of doses 3, Every (h) 8, "Infusion runs (h)" = 0.5 → press "Simulate this regimen".
- **What happens**: On /simulate the field "Infusion duration (each dose) (minutes)" is prefilled with 0.5. A 30-minute infusion becomes a 30-second infusion, and the doctor screen then posts {value: 0.5, unit: "min"} and reports peak levels for that. No warning is shown.
- **What should happen**: Convert hours to minutes in the handoff (0.5 h → 30), or make both screens use the same unit. Nothing about the handoff tells the user a conversion happened.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:292 passes `duration: l.infusionHours` (hours); apps/web/src/pages/Doctor.tsx:170 sends it as `{ value: Number(duration), unit: "min" }`.
- **Fixed**: [x]

### F-025 A large "Number of doses" crashes the whole app to a raw stack trace with no way back
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → add Midazolam (Dose 5 mg, Intravenous bolus, Number of doses 3, Every 6) and add "Warfarin" as another medicine → then type 150000 into Midazolam's "Number of doses". (200000 does the same; 5000 renders but is sluggish.)
- **What happens**: The whole page is replaced by "Unexpected Application Error! Maximum call stack size exceeded / RangeError … at DoseTimeline (…DoseTimeline.tsx:41:20)" plus the React Router developer note. Zero buttons or links remain (controls on crash screen: []), and the entire regimen is gone. Only a browser reload recovers, and that also discards the regimen.
- **What should happen**: Cap the number of doses (and say so), and never let a typed value take down the route. The route needs an errorElement that keeps the user's work and offers a way back.
- **Likely cause**: apps/web/src/components/DoseTimeline.tsx:72 — `Math.max(0, ...lines.flatMap(l => l.times.map(...)))` spreads one argument per dose and blows the call-stack limit; `doseTimes` in RegimenBuilder.tsx:67 builds the array with no upper bound.
- **How it was fixed**: the timeline takes its bounds with reduce instead of spreading one argument per dose, and the builder refuses a course longer than the server's own MAX_DOSES (200) in words. Re-probed at 150,000 doses on /regimens: the shell, the rail and the whole regimen stay, with no page error.
- **Fixed**: [x]

### F-026 Switching the dose unit writes a floating-point artefact into the dose box while the confirmation claims a clean number
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → add Midazolam → Dose = 1.005, unit mg, Route Intravenous bolus → change the unit select to mcg.
- **What happens**: The Dose box now reads 1004.9999999999999 while the status line says "Converted 1.005 mg to 1,005 mcg, the same amount." and the timeline says "1,005 mcg". Three different renderings of one dose, and the editable box (the value that is actually sent) is the corrupted one. 360 of the 20,000 x.xxx mg values below 20 mg do this (1.001, 1.003, 1.005, 1.007 …).
- **What should happen**: Round the converted value to a sensible dose precision before putting it back in the field, so the box, the status line and the timeline agree.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:253-254 — `const converted = unit === "mcg" ? x * 1000 : x / 1000; update(l.key, { unit, dose: String(converted) })`.
- **How it was fixed**: convertDose works to a fixed precision, so 1.005 mg becomes exactly 1005 mcg in the box, in the message and on the timeline. Tested in apps/web/e2e/regimen-builder.spec.ts.
- **Fixed**: [x]

### F-027 A dose below 0.0000005 mg is shown on the timeline as "0 mg", and converting it claims 0 mg equals 0.0001 mcg
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → add Midazolam → Dose = 0.0000001 → look at the timeline label; then switch the unit to mcg and read the status line; then switch back to mg.
- **What happens**: Timeline reads "0 mg Intravenous bolus". The status line then reads "Converted 0 mg to 0.0001 mcg, the same amount." — which asserts 0 mg = 0.0001 mcg. Switching back puts the string "1e-7" (scientific notation) into the dose box.
- **What should happen**: Never render a non-zero dose as 0. Show it in a form that cannot be read as zero, and never print a conversion sentence whose two sides are not equal as written.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:54-55 — `exactDose` uses toLocaleString with maximumFractionDigits: 6, so anything under 5e-7 formats as "0"; the same helper formats both sides of the message at line 256.
- **How it was fixed**: exactDose never writes a non-zero dose as "0": a dose under the places shown is written in full, so the conversion line reads "Converted 1 × 10⁻⁷ mg to 0.0001 mcg, the same amount." The box itself gets plain decimal text (doseBoxText), so converting back puts "0.0000001" in it rather than "1e-7". Tested in apps/web/e2e/regimen-builder.spec.ts.
- **Fixed**: [x]

### F-028 Result stays on screen as current after the inputs are changed (100-fold misread)
- **Where**: Resilience and failure handling
- **How to see it**: http://127.0.0.1:5173/simulate, Doctor screen tab. Female, Age 60, creatinine 80, Midazolam, Intravenous bolus, Dose 5, Number of doses 1, tick "None of these apply", press Simulate and wait for the result. Then type 500 into the Dose box (or switch the route radio from Intravenous bolus to Intravenous infusion). Do not press Simulate.
- **What happens**: The whole result block stays visible and unchanged: headline "26.4 mcg/L median", "Total exposure 183 mcg·h/L", the chart, the body map and every organ level — all computed for 5 mg IV bolus — now sit directly under a Dose box reading 500 and/or an infusion radio. Nothing is dimmed, nothing says the result is out of date, and the result heading ("Midazolam, intravenous: what to expect in a patient like this") never states the dose, route, age or creatinine it was run with, so there is no way to check which inputs it belongs to. A "Showing the previous result until the new one is ready" banner exists, but only while a new run is in flight.
- **What should happen**: As soon as any input that feeds the request changes, the shown result must be visibly marked out of date (dimmed with an "Out of date — press Simulate" overlay, or cleared), and the result heading should always echo the regimen and patient it was computed from (e.g. "Midazolam 5 mg IV bolus, single dose — female, 60 y, creatinine 80 micromol/L").
- **Likely cause**: apps/web/src/pages/Doctor.tsx:583 — `run.kind === "done"` renders DoctorResults with no comparison between `run.req` and the current form state.
- **Fixed**: [x]

### F-029 One bad value in localStorage kills every page of the app with a raw stack trace and no way out
- **Where**: Resilience and failure handling
- **How to see it**: In the browser console (or any extension/earlier version that wrote the key): localStorage.setItem('vp-nav-rail','not-json'). Reload http://127.0.0.1:5173/ — or /simulate, /evidence, /reports; all behave the same.
- **What happens**: Every route renders React Router's default error screen: "Unexpected Application Error! Unexpected token 'o', \"not-json\" is not valid JSON" followed by a 10-frame JavaScript stack trace and the developer note "Hey developer 👋 You can provide a way better UX than this ... ErrorBoundary or errorElement". The page contains 0 links and 0 buttons (counted), so there is no in-app recovery at all: no nav, no footer, and crucially none of the "Research use only. Not validated for clinical use." / "Decision support only. Not a prescription." safety notices. The only fix is devtools or clearing site data.
- **What should happen**: A corrupt stored preference must be ignored and reset to the default. Separately, the router needs an errorElement/ErrorBoundary that keeps the shell and safety banners, shows a plain sentence, and offers "Reload" and "Reset saved settings".
- **Likely cause**: apps/web/src/shell/usePrefs.ts:22 — `JSON.parse(raw)` with no try/catch, inside a useState initialiser; and apps/web/src/router.tsx has no `errorElement` on any route.
- **Fixed**: [x]

### F-030 App renders nothing at all (blank white page) when localStorage is unavailable
- **Where**: Resilience and failure handling
- **How to see it**: Open http://127.0.0.1:5173/ in a context where localStorage throws on access (Chrome "Block third-party cookies"/site-data blocked, some private/kiosk modes, enterprise policy). Reproduced by overriding window.localStorage with a throwing stub before load.
- **What happens**: document.body has 0 characters of text. React never mounts. The only signal is an uncaught `localStorage disabled` page error in the console. The user sees a blank white screen with no message and nothing to click.
- **What should happen**: Storage access must be wrapped so that a throwing localStorage degrades to in-memory defaults; at worst the app should still mount and show a note that preferences cannot be saved in this browser.
- **Likely cause**: apps/web/src/theme.ts:32 and :36 (`localStorage.getItem`) called from apps/web/src/main.tsx:12 `initTheme()` before `createRoot(...).render(...)`; an exception there aborts the whole module.
- **Fixed**: [x]

### F-031 An unexpected field in a server response wipes the app and shows a raw stack trace, losing all typed inputs
- **Where**: Resilience and failure handling
- **How to see it**: Fill the Doctor screen normally and press Simulate while /api/v1/demo/clinician/simulate returns a 200 with valid JSON that is missing `kidney` (simulated with page.route; the same happens for any server/version skew that drops or renames a field).
- **What happens**: The entire application is replaced by "Unexpected Application Error! Cannot read properties of undefined (reading 'egfr_ml_min_173')" plus a stack trace naming src/pages/Doctor.tsx:62. Nav, footer, the research-use banner and all typed patient data are gone; the only recovery is a reload that discards everything the user entered.
- **What should happen**: A response that does not match the expected shape must be treated as a failed run: keep the form and its values, show "The server sent a result this version cannot read" in the normal error alert, and never show a stack trace to a clinical user.
- **Likely cause**: apps/web/src/pages/Doctor.tsx:62 (unguarded `data.kidney.egfr_ml_min_173`); no errorElement in apps/web/src/router.tsx.
- **Fixed**: [x]

### F-032 Physically impossible patient values and doses simulate silently, with no plausibility flag
- **Where**: Resilience and failure handling
- **How to see it**: Doctor screen: Female, Age 60, Serum creatinine 1000000000, Midazolam, IV bolus, Dose 5 mg, 1 dose, "None of these apply", Simulate. Repeat with creatinine 80 and Dose 1000000000.
- **What happens**: Creatinine 1e9 micromol/L runs to completion. The patient banner states "eGFR 2.21 × 10⁻⁷ mL/min/1.73 m²" as a fact, and the headline numbers (26.5 mcg/L, 0.337 mcg/L, 184 mcg·h/L) are within 0.5% of the same patient with a normal creatinine of 80 — so a unit mix-up or a typo in the creatinine box produces a result that looks completely normal, with zero alerts. Dose 1e9 mg (one tonne of midazolam) also returns HTTP 200 in 7.5 s and prints "5,290,000,000 mcg/L median" with no warning. Age is bounded by the server (age 200 gives a clear 422 "reference physiology covers ages 30 to 100 years"), so the guard exists for age but not for creatinine or dose.
- **What should happen**: Creatinine, dose and number of doses need plausibility bounds like age already has — refuse or hard-flag values outside a physiological range (e.g. creatinine 20 to 2000 micromol/L, dose above a stated per-dose ceiling), both as a `max` on the input with the normal range in the label and as a server-side 422 with a clear sentence.
- **Likely cause**: apps/web/src/pages/Doctor.tsx:146-160 (`build()` checks only for emptiness) and the clinician request model in apps/api/src/vp_api/clinician.py, which bounds number_of_doses (<= 200) but not dose or creatinine.
- **Fixed**: [x]

### F-033 App renders a permanently blank page when the browser blocks site data
- **Where**: Shell, navigation and safety notices
- **How to see it**: Open http://127.0.0.1:5173/ in a context where localStorage access throws (browser set to block cookies/site data for the origin, Safari private mode, or the app embedded in a cross-site iframe). Reproduced with Playwright by defining window.localStorage to throw a SecurityError before navigation (/tmp/claude-0/s/757014597005/scratchpad/probe/shell-33-nostorage.cjs).
- **What happens**: document.body.innerText is empty — a pure white page. No error text, no 'Research use only' banner, no 'Decision support only' footer, no way to recover. Only a pageerror in the console: 'Access is denied for this document.'
- **What should happen**: Reading saved preferences must never be able to stop the app from mounting. Wrap the storage reads in try/catch and fall back to defaults; if preferences cannot be persisted, still render the app (optionally with a quiet note that layout choices will not be remembered).
- **Likely cause**: apps/web/src/main.tsx:12 calls initTheme() before createRoot(...).render(), and apps/web/src/theme.ts:32-36 reads localStorage unguarded; apps/web/src/shell/usePrefs.ts:20 does the same inside the Shell.
- **Fixed**: [x]

### F-034 Any render error replaces the entire app, safety notices included, with a raw stack trace
- **Where**: Shell, navigation and safety notices
- **How to see it**: On any route run localStorage.setItem('vp-panel-width','not-json') in the console (a partial or corrupted write leaves exactly this state), then reload. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-10-crash.cjs; screenshot /tmp/claude-0/s/757014597005/scratchpad/probe/shell-crash-localstorage.png
- **What happens**: Every route now shows React Router's default error page: 'Unexpected Application Error! / Unexpected token o, "not-json" is not valid JSON' followed by a full JavaScript stack trace with node_modules paths, and a note addressed to developers ('Hey developer 👋 ... provide your own ErrorBoundary'). The research-use banner, the patient banner and the 'Decision support only. Not a prescription.' footer are all gone. There is no link, button or reload that recovers it — the user must clear site data.
- **What should happen**: An errorElement/ErrorBoundary that keeps the shell (and therefore both safety notices) on screen, states in plain words that something went wrong, offers 'Reload' and 'Reset saved layout', and never shows a stack trace to a clinical user. Separately, JSON.parse of stored prefs should be guarded so this particular error cannot happen at all.
- **Likely cause**: apps/web/src/router.tsx:27-41 defines no errorElement; apps/web/src/shell/usePrefs.ts:22 calls JSON.parse(raw) unguarded inside a useState initializer.
- **Fixed**: [x]

### F-035 Printing any screen other than Reports drops both safety notices
- **Where**: Shell, navigation and safety notices
- **How to see it**: Open /evidence, /validate or /compare (or /simulate with a finished result) and print (Ctrl+P / Save as PDF). Checked by emulating print media and reading the resulting text: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-30-print.cjs
- **What happens**: The printed output contains neither 'Research use only. Not validated for clinical use.' nor 'Decision support only. Not a prescription.' — for /evidence 6,019 characters of content with zero safety marking. A printed sheet of predicted drug concentrations therefore carries nothing that identifies it as research output.
- **What should happen**: The research-use marking and the decision-support notice must survive printing from every screen (SPEC §12). Print a compact header/footer line with both notices on every page instead of hiding the chrome wholesale; only the purpose-built report sheet (which carries its own notices at pages/Reports.tsx:143,151,323) should be exempt from the duplicate.
- **Likely cause**: apps/web/src/index.css:900-908 hides header[aria-label="Patient safety banner"], .vp-footer and .vp-watermark with display:none !important in @media print.
- **Fixed**: [x]

### F-036 Persistent patient banner keeps showing the previous run's patient after the form is edited
- **Where**: Shell, navigation and safety notices
- **How to see it**: /simulate → Female, Age 40, creatinine 80, Midazolam, Intravenous bolus, Dose 5, tick 'None of these apply', press Simulate and wait for the result. Then change Age to 82 and do not press Simulate again. Script /tmp/claude-0/s/757014597005/scratchpad/probe/shell-23-run2.cjs; screenshot shell-stale-banner.png
- **What happens**: The sticky banner at the top of every screen still reads 'Unsaved patient — 40 F — eGFR 82.3 mL/min/1.73 m²' while the form on the same screen reads 82. Nothing marks the banner as belonging to an earlier run; it looks like the current patient.
- **What should happen**: The banner must either follow the form as it is edited, or be visibly marked stale the moment any input that fed it changes (e.g. greyed with 'from the last run — inputs have changed since'). A persistent patient identity strip that silently describes a different patient from the one on screen is a misread risk.
- **Likely cause**: apps/web/src/pages/Doctor.tsx:96-112 — the banner is fed from `shown` (the last finished run, or the previous run while a new one is in flight), not from the current form state.
- **Fixed**: [x]

### F-037 Typed work is discarded with no warning while the footer says "Nothing unsaved"
- **Where**: Shell, navigation and safety notices
- **How to see it**: /simulate → fill Age 63 and Serum creatinine 88, select Female. Read the footer. Then click 'Evidence' in the left nav, then press browser Back. Also try pressing F5 after filling the form. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-14-unsaved2.cjs
- **What happens**: The footer reads 'Nothing unsaved' the whole time. Clicking a nav link produces no confirmation and Back returns an empty form (Age '', creatinine ''). Reloading produces no beforeunload prompt and loses everything. The shell has an unsaved-work guard, but it never engages.
- **What should happen**: Either the save indicator reflects reality (switch to 'Unsaved changes' as soon as a form is touched, which also arms the existing beforeunload guard and should prompt before an in-app route change), or the footer must not assert 'Nothing unsaved' when there is in fact unsaved typing.
- **Likely cause**: apps/web/src/shell/ShellContext.tsx:43-48 registers beforeunload only when save.kind === 'dirty', but no page anywhere ever calls set({save: ...}) — grep for `set({ save` returns nothing, so the state is permanently {kind:'none'}. The guard also covers only full-page unload, not client-side navigation.
- **How it was fixed**: the Doctor screen and the Regimen Builder report typed work through useUnsavedWork, so the footer reads "Unsaved changes" as soon as a box is filled, which also arms the guard that asks before a reload. In-app navigation no longer needs a prompt: the form is held in useKept, so Back comes back to it with the values in place (re-probed: Age 63 survives a trip to /evidence and back).
- **Fixed**: [x]

## Major (92)

### F-038 The "Simulating…" label on the disabled button is invisible (1.04:1 contrast) for the whole 20-second run
- **Where**: Doctor screen
- **How to see it**: Doctor screen, fill a valid run, click Simulate and leave the pointer where it was — i.e. resting on the button, which is what actually happens after a click. Look at the button for the next ~20 s.
- **What happens**: Computed styles on the running button: color rgb(71, 86, 97) on background rgb(0, 90, 105) = 1.04:1 contrast in light mode, and rgb(163, 177, 187) on rgb(134, 219, 227) = 1.39:1 in dark mode. The word "Simulating…" is effectively unreadable (confirmed in the screenshot). Move the pointer off the button and it becomes rgb(71,86,97) on rgb(248,250,252) = 7.24:1 and reads fine.
- **What should happen**: The primary control's busy label must stay legible (at least 4.5:1) whether or not the pointer is over it.
- **Likely cause**: apps/web/src/index.css:98-102 `.vp-btn:disabled { color: var(--vp-ink-2); background: var(--vp-surface-2); }` is overridden on background only by the later, equal-specificity `.vp-btn-primary:hover` at apps/web/src/index.css:108-110, so a hovered disabled primary button keeps the accent background and takes the muted disabled text colour. `.vp-btn-primary:disabled` (index.css:111-113) sets only border-color.
- **Fixed**: [x]

### F-039 Pressing Simulate with a result on screen can do nothing at all, or leave a wrong, stale error message
- **Where**: Doctor screen
- **How to see it**: (a) Doctor screen: Age 50, creatinine 80, Dose 5, choose Midazolam, choose Female, tick "None of these apply" and press Simulate — you get "Choose a route." Now tick "Intravenous infusion (constant rate)" (which reveals an empty required "Infusion duration" field) and press Simulate again. (b) Separately: run a successful simulation, then set Number of doses to 4 (revealing an empty "Time between doses") and press Simulate.
- **What happens**: (a) The alert still reads "Choose a route." even though the route radio is now checked — the real problem is the empty infusion duration. I reproduced the same stale-message chain three times in one session: after entering age 1000000000 and getting "reference_body: … got 1000000000.0", setting age to 50.7 and doses to 2.5 and pressing Simulate left that age message on screen unchanged. (b) With a result present there is no alert at all, so pressing Simulate looks like a dead button: the result stays, nothing moves, no message appears. The only feedback is the browser's own tooltip, which vanishes in a few seconds and is off-screen if the empty field has scrolled away.
- **What should happen**: Native validation and the app's own validation must not contradict each other. Either validate in the app (`noValidate` on the form) so one message always names the current first problem, or clear the previous message and scroll the offending field into view with an inline error when the browser blocks the submit.
- **Likely cause**: apps/web/src/pages/Doctor.tsx:192-214 — `onSubmit` never runs when the browser blocks the submit, so the `{ kind: "error" }` state from the previous attempt is left untouched (rendered at Doctor.tsx:572-580).
- **Fixed**: [x]

### F-040 Switching the model tab silently destroys the finished simulation and every field the clinician typed
- **Where**: Doctor screen
- **How to see it**: Doctor screen: fill the whole form (Female, 50, 80, Midazolam, IV bolus, 5 mg, 1 dose, "None of these apply"), press Simulate, wait ~22 s for the result. Click the "Simple model" tab at the top. Click "Doctor screen" again.
- **What happens**: Everything is gone with no warning and no confirmation: `[data-testid=doctor-results]` count 0, the Dose box is empty, `input[name=doc-sex]:checked` count 0, the drug is back to "Choose…" and the checklist is unticked. The tab that does this sits two clicks from the active tab. A 22-second run and a dozen typed fields are lost to a misclick. (Scenario A, kept in a store, survives — so a user can be left comparing against a scenario they can no longer reproduce.)
- **What should happen**: The four model tabs should keep their state while the page is open (render all panels and hide the inactive ones, or lift the form state), or at minimum warn before discarding a finished run.
- **Likely cause**: apps/web/src/pages/Simulate.tsx:110-120 — the panel is a conditional ternary (`mode === "doctor" ? <DoctorSim/> : …`), so leaving the tab unmounts DoctorSim and all its useState.
- **Fixed**: [x]

### F-041 Serum creatinine 0 and tiny doses return a bare "Internal Server Error" and wipe the existing result
- **Where**: Doctor screen
- **How to see it**: Doctor screen, valid run except Serum creatinine = 0 (the field's own `min` is 0, so this is an allowed entry), press Simulate. Also: Dose = 0.000000001 mg. Confirmed server-side: `curl -s -X POST http://127.0.0.1:8000/api/v1/demo/clinician/simulate -H 'content-type: application/json' -d '{"sex":"female","age":{"value":50,"unit":"year"},"creatinine":{"value":0,"unit":"umol/L"},"exclusions":[],"confirmed_none":true,"drug":"midazolam","route":"iv_bolus","dose":{"value":5,"unit":"mg"},"number_of_doses":1}'` returns HTTP 500 with the plain-text body `Internal Server Error`.
- **What happens**: The screen shows a red alert containing exactly the words "Internal Server Error" and nothing else — no field named, no suggested value, no retry. Any result already on screen disappears at the same moment, because the error state replaces the done state, so a 22-second run is lost to a typo in an unrelated field.
- **What should happen**: Creatinine 0 and a sub-picogram dose should be rejected by the form with a plain message naming the field and its plausible range, before any request. If the server does fail, the user should get a human sentence plus a Try again control, and the previous result should not be thrown away.
- **Likely cause**: The 500 body is not JSON, so `errorDetail` (apps/web/src/sim/demoApi.ts:98-100) falls through to `return r.statusText`; `runClinician` passes it straight to the alert (apps/web/src/sim/clinicianApi.ts:268). The error state replaces the done state at apps/web/src/pages/Doctor.tsx:209-213.
- **Fixed**: [x]

### F-042 No number field has an upper bound, so out-of-range entries are only caught after a 20-second round trip, in developer language
- **Where**: Doctor screen
- **How to see it**: Doctor screen. Enter Age 200 → Simulate. Then Age 1000000000 → Simulate. Then Number of doses 0 → Simulate. Then Number of doses 1000000000 with Time between doses 1 → Simulate.
- **What happens**: Every number input is `min="0"` with no `max` (I enumerated all of them: Age, Serum creatinine, Dose, Number of doses, and the dynamically-added interval/duration/level fields). The label says "Age (30 to 100)" but 200 and 1e9 are accepted and sent. The alerts that come back are raw internals: "reference_body: reference physiology covers ages 30 to 100 years; got 200.0 (BLOCKED: no validated physiology outside that range)" and "number_of_doses: Input should be greater than or equal to 1" / "Input should be less than or equal to 200" — wire field names, a Pydantic message and an engine prefix, shown to a clinician. Number of doses even has `min="0"` while the server's floor is 1, so the form actively permits a value it knows will fail.
- **What should happen**: Put the real limits on the inputs (age 30–100, doses 1–200, creatinine and dose plausible ranges) and show them beside the box, so the browser catches these instantly; map any server rejection to the field's own label in plain words rather than echoing `reference_body:` or `number_of_doses:`.
- **Likely cause**: apps/web/src/pages/WholeBody.tsx:446-472 (`Num`) hard-codes `min="0"` and offers no `max`; apps/web/src/pages/Doctor.tsx:301-441 passes no bounds.
- **Fixed**: [x]

### F-043 Clinically impossible doses and infusion times are simulated and reported as fact with no plausibility check
- **Where**: Doctor screen
- **How to see it**: Doctor screen, Female 50, creatinine 80, Midazolam, Intravenous infusion, Infusion duration 30 min, "None of these apply", Dose = 1000000000 (one tonne of midazolam), 1 dose → Simulate. Then set Dose back to 5 and Infusion duration to 1000000000 minutes (about 1,900 years) → Simulate.
- **What happens**: Both run to completion and render as ordinary results. The 1-tonne dose produces headline cards reading "4,240,000,000 mcg/L median", "90% of simulated patients: 2,630,000,000 to 6,840,000,000" and "Total exposure (AUC 0 to 24.5 h) 32,400,000,000 mcg·h/L". The only entries in the alerts region are the standing RANGE_NOT_STATED_IN_SOURCE note and "No safety checks for this drug yet". The 1,900-year infusion yields "5.11 × 10⁻⁶ mcg/L" and an "AUC 0 to 24.5 h" window that has no relation to the regimen.
- **What should happen**: A dose or duration orders of magnitude outside anything a human could receive should be stopped at the form, or at the very least carry a loud "this dose is not clinically plausible" banner above the numbers rather than being rendered in the same typography as a real answer.
- **Likely cause**: apps/web/src/pages/Doctor.tsx:145-190 — `build()` checks only for empty strings; no magnitude check anywhere, and the API accepts the values.
- **How it was fixed**: the dose box refuses anything outside 0.0001 to 50,000 mg ("1,000,000,000 mg is outside what is physically possible, so it looks like a typing mistake"), the infusion-time box reads a new infusion_minutes range (0 to 525,600, the longest window this app simulates) and must be positive, and Simulate is held while either is refused, naming the box. The server keeps its own _plausible check, so the API refuses the same values directly.
- **Fixed**: [x]

### F-044 A slow or hung simulation leaves the user stuck forever: no cancel, button permanently disabled, and a progress line that says "usually a few seconds"
- **Where**: Doctor screen
- **How to see it**: Doctor screen, valid run, intercept `**/clinician/simulate` so it never responds (`page.route('**/clinician/simulate', async r => { await new Promise(res => setTimeout(res, 200000)); })`), press Simulate and wait. Separately, note the wording on any normal run.
- **What happens**: After 45 s the line still reads "Simulating 1,000 virtual patients: 45 s so far, usually a few seconds." I searched for a cancel/stop/abort control: 0 found. The submit button stays disabled indefinitely. The only exit is a reload, which loses the whole form. Even on a healthy server the claim is wrong: my timed runs took 21.9 s, 24.2 s and 16.7 s (report), so "usually a few seconds" misdescribes every run I made.
- **What should happen**: Offer a Cancel button (the AbortController is already there), time out with an honest message after a sensible interval, and state the real expected duration ("usually 20 to 30 seconds").
- **Likely cause**: apps/web/src/pages/Doctor.tsx:553-571 — the submit button is `disabled={run.kind === "running"}` with no cancel control; `RunProgress` (Doctor.tsx:700-717) hard-codes "usually a few seconds".
- **Fixed**: [x]

### F-045 "Download report (HTML)" has no busy guard: double-clicking fires three 17-second server runs and saves three duplicate files
- **Where**: Doctor screen
- **How to see it**: Run a simulation, then double-click "Download report (HTML)" in the result header (and click once more while it works, as an impatient user does when nothing visible happens).
- **What happens**: The button stays enabled throughout. Each press starts a fresh 17-second server-side re-simulation. After my clicks the browser had saved three identical copies of virtualpatient-report-57692b8e925a.html. The only feedback is a small "Preparing the report…" line beside the button, easily missed. (Contrast with Simulate, which is correctly disabled while running — I triple-clicked it and only one POST was fired.)
- **What should happen**: Disable the button and change its label while the report is being built, exactly as Simulate does.
- **Likely cause**: apps/web/src/pages/Doctor.tsx:593-612 — the onClick sets a text message but the button has no `disabled` state.
- **Fixed**: [x]

### F-046 The Grade badge is a button that does nothing when clicked, and its explanation is unreachable on a phone
- **Where**: Doctor screen
- **How to see it**: Run a simulation. In the result header, click the "Grade D" badge (it is a real `<button>` with `aria-label="Confidence grade D: no validated model. Why?"`). Then repeat on a 390x844 touch viewport and tap it, twice.
- **What happens**: Desktop click → `[role=tooltip]` count 0, nothing happens. Desktop hover → the tooltip opens correctly with "Grade D: no validated model" and the reasons. Phone tap → count 0; tap again → count 0. On touch the badge is permanently dead.
- **What should happen**: A control that looks and behaves as a button must respond to click and tap — open the explanation on click/tap as well as hover, or make it a non-interactive badge.
- **Likely cause**: apps/web/src/ui/ConfidenceBadge.tsx:40-64 — the badge is wrapped in a Radix `Tooltip.Trigger`, which opens on hover/focus only and closes on click; there is no Popover fallback for touch.
- **Fixed**: [x]

### F-047 Table column resizing does nothing — drag and keyboard both dead
- **Where**: Evidence, validation and reports
- **How to see it**: /evidence → focus the thin handle at the right edge of the "Parameter" header (aria-label "Resize Parameter", reachable by Tab) and press ArrowLeft 12 times; then drag the same handle 300 px to the right with the mouse.
- **What happens**: The <col> element's inline width changes (260px → 68px → 364px) but every rendered <th> keeps exactly the same width (313, 102, 161, 137, 149, 1319, 149 px) and the table stays 2329 px wide through all of it. Nothing on screen moves. The Source column alone takes 1319 px of a 678 px viewport slot, which is why the table needs 1651 px of horizontal scrolling.
- **What should happen**: Dragging or arrow-keying the handle should visibly change the column width, and the declared widths in the colgroup should be honoured so the seven columns fit the available space.
- **Likely cause**: apps/web/src/ui/DataTable.tsx:175 — the <table> has class "table-fixed" but no width, so inside the shrink-to-fit overflow container at ui/DataTable.tsx:171 the fixed layout never engages and the colgroup widths at :179 are ignored.
- **Fixed**: [x]

### F-048 Keyboard users need 535 Tab presses to cross the evidence table, and the focused row is invisible
- **Where**: Evidence, validation and reports
- **How to see it**: /evidence → click "Download CSV" to put focus there, then press Tab repeatedly and watch where focus goes.
- **What happens**: 535 Tab presses are needed before focus leaves the table, and it then lands on <body>, never on the record detail panel to the right. Every one of the 520 rows contains its own focusable parameter button in addition to the row itself. Worse, the first Tab into the table body scrolls the table 1651 px to the right (the focused <tr> sits at x = −1410, i.e. completely off screen) so there is no visible focus indicator at all — the screenshot shows the Parameter column sitting next to "Kind of source" with Status, Value, Dosing-critical, Type and Source scrolled away, and no ring anywhere.
- **What should happen**: The table should be a single tab stop (roving tabindex) with arrow keys inside it, the duplicated per-row button should be removed, and focusing a row must not scroll the table horizontally away from the focused content.
- **Likely cause**: apps/web/src/ui/DataTable.tsx:247 gives each row tabIndex, and apps/web/src/pages/Evidence.tsx:196 puts a <button> inside the first cell of every row.
- **Fixed**: [x]

### F-049 Sorting the Value column puts negative numbers in the wrong order and mixes units
- **Where**: Evidence, validation and reports
- **How to see it**: /evidence → click the "Value" column header once (ascending).
- **What happens**: The first three rows are −0.241, −0.302, −1.200 — descending, not ascending. The sort then runs on across unrelated units, so "0.4 mL/min" sits between "0.001 (no unit)" and "0.5 (no unit)", and the top of the descending sort is "32338.6 g". The live region confidently announces "520 rows, sorted by Value (low to high)".
- **What should happen**: Numeric values must sort numerically with the sign respected. Sorting a column that mixes grams, mL/min, percent and dimensionless is meaningless — either sort within unit, or drop sorting from that column.
- **Likely cause**: apps/web/src/ui/DataTable.tsx:68 uses String(x).localeCompare(String(y), "en-GB", {numeric:true}), which ignores the leading minus; apps/web/src/pages/Evidence.tsx:248 passes the raw value string as sortValue.
- **Fixed**: [x]

### F-050 Typing a long search term wipes the Evidence page and blames the server
- **Where**: Evidence, validation and reports
- **How to see it**: /evidence → paste 250 characters (e.g. "a" × 250) into the Search box and wait 2 s.
- **What happens**: The record list, the "Drafts only" notice, the result count and the facet counts all disappear and the page shows a red alert "Action needed: Evidence service not available (HTTP 422)." The service is fine — GET /api/v1/evidence/records?q=<201 chars> returns 422 "String should have at most 200 characters". The user is told the server is down when they simply typed too much, and must delete characters to get the page back.
- **What should happen**: maxLength=200 on the input (or client-side truncation) with a quiet hint, and the record list, notice and facets should stay on screen when a search fails rather than the page emptying out.
- **Likely cause**: apps/web/src/pages/Evidence.tsx:135 turns every non-ok status into "HTTP {status}" and Evidence.tsx:380 replaces the whole ready branch on an unavailable state.
- **Fixed**: [x]

### F-051 A unit with a fourth power is garbled on screen and in the CSV export
- **Where**: Evidence, validation and reports
- **How to see it**: /evidence → look at the row bsa_mosteller.divisor; also click "Download CSV" and open evidence-records.csv.
- **What happens**: The value reads "3600 cm·kg/m··4" on screen and "3600 cm·kg/m··4" in the CSV. The API sends unit "cm*kg/m**4"; the formatter rewrites only **2 and **3, then replaces each remaining * with ·, turning ** into ··.
- **What should happen**: "cm·kg/m⁴" (or at minimum cm·kg/m^4). Every exponent must be handled, not just squared and cubed.
- **Likely cause**: apps/web/src/pages/Evidence.tsx:85 unitLabel — .replace(/\*\*2\b/g,"²").replace(/\*\*3\b/g,"³").replace(/\s*\*\s*/g,"·").
- **Fixed**: [x]

### F-052 The Type facet offers a type that has no records and hides one that has 52
- **Where**: Evidence, validation and reports
- **How to see it**: /evidence → open the "Type" dropdown and choose "plausibility range"; then try to find a type that matches the blood_distribution_* rows.
- **What happens**: "plausibility range" always gives "0 records" and the "No records match" empty state — it is a dead option. Meanwhile 52 records have entity_type "population" (every blood_distribution_* and ref_* record) and that option is not in the dropdown at all, so those records cannot be filtered to. Counts in the API are organ 384, population 52, tissue 28, drug 20, equation_coefficient 18, threshold 9, enzyme 9.
- **What should happen**: The Type list should be built from the types actually present (or from the API) so it offers population and omits plausibility_range.
- **Likely cause**: apps/web/src/pages/Evidence.tsx:75 — the TYPES array is hard-coded and out of step with the data.
- **Fixed**: [x]

### F-053 Evidence values are shown and exported with trailing zeros
- **Where**: Evidence, validation and reports
- **How to see it**: /evidence → first rows of the default list; also "Download CSV".
- **What happens**: "6.00 percent", "18.00 percent", "-1.200 (no unit)", "1.10 g/cm³", "29600.0 g", "60.0 kg", "1357.0 g" — 60 of the 520 records display a trailing zero, and all of them are marked Dosing-critical: Yes. The same strings go into evidence-records.csv ("6.00 percent"). The project's own rule, which the Doctor screen and the printed report follow, is no trailing zero.
- **What should happen**: Run every displayed value through the same formatter the report uses (5 mg, not 5.0 mg), or state explicitly that the string is the source's verbatim precision and mark it as such.
- **Likely cause**: apps/web/src/pages/Evidence.tsx:252 and :568 print r.value, the raw API string, with no formatting.
- **Decision**: kept verbatim, and said so on the page. This screen's job is provenance: a
  reader checks each value against its citation, and "6.00 percent" is what the source prints.
  Formatting it to "6 percent" would quietly drop the precision the source stated. The page now
  carries one line saying the values are verbatim and that the results screens and the report
  format the numbers they work out.
- **Fixed**: [x]

### F-054 On a phone the Validation tables hide the pass/fail column and break text to one word per line
- **Where**: Evidence, validation and reports
- **How to see it**: Open /validate at 390 × 844.
- **What happens**: In "Drug models" the table is clipped after GMFE — the "Within 2-fold" column, which is the actual acceptance criterion, is off screen with no scrollbar or hint. In "Coverage by route" the header reads "By moutl" and the blocked-route explanation wraps one word per line and is still cut off at the right: "absorbec / metaboli / midazola / are not ir / knowledg". The container scrolls horizontally but gives no affordance that it does.
- **What should happen**: Stack the tables into labelled cards below ~640 px, or at minimum show a scroll shadow/hint and stop the max-w-[18rem] cell from word-breaking.
- **Likely cause**: apps/web/src/pages/Validation.tsx:120 and :195 wrap the tables in a bare overflow-x-auto; Validation.tsx:216 sets max-w-[18rem] on the reason cell.
- **Fixed**: [x]

### F-055 The printed clinical report carries internal codes, a ticket reference and a repo file path
- **Where**: Evidence, validation and reports
- **How to see it**: /reports after any run → read the Alerts, Why this grade and Assumptions sections (on screen and in the print preview).
- **What happens**: Alerts: "Check this result: RANGE_NOT_STATED_IN_SOURCE: the source gives no validity range; … (W-33, product owner to confirm)". Why this grade: "checked against one study of healthy volunteers so far; not validated (docs/VALIDATION.md)". Assumptions is a bulleted list of four bare codes — A-0025, A-0026, A-0027, A-0028 — with no text and no legend; on paper they mean nothing. Notes also carry "(A-0023)", "(A-0026)", "MODEL_ASSUMPTIONS A-0027".
- **What should happen**: A report meant to be printed and read by a clinician should spell the assumptions out in sentences (the codes can stay in brackets), and should not print SHOUTING_SNAKE_CASE machine codes, a "product owner to confirm" ticket note or a repository path.
- **Likely cause**: apps/web/src/pages/Reports.tsx:316 renders data.assumptions, which the API returns as bare codes; Reports.tsx:214 prints warning strings verbatim.
- **Fixed**: [x]

### F-056 Leaving the Reports page and coming back loses the whole Doctor form and its result
- **Where**: Evidence, validation and reports
- **How to see it**: Run a simulation on /simulate (takes 10–30 s), click "Reports" in the nav, then press the browser Back button.
- **What happens**: The Doctor screen comes back completely blank: the Dose field is "" and so are sex, age, creatinine, drug, route and the checklist; the result is gone too. Everything typed plus the 30 s run has to be redone. Separately, reloading /reports drops the report entirely back to "No result to report yet" — the warning that results live only in the tab is shown only after the loss.
- **What should happen**: The Doctor screen's inputs and last result should survive in-app navigation (they are only lost because the component unmounts), and the report should survive a reload (sessionStorage keyed on the snapshot ID would be enough).
- **Likely cause**: apps/web/src/pages/Doctor.tsx:78-98 keeps every field in component state; apps/web/src/state/scenarios.tsx:36 keeps scenarios in memory only.
- **How it was fixed**: the whole Doctor form and its result are held in useKept, so a trip to /reports and Back comes back to Age 50, Dose 5 and the result still on screen. Re-probed end to end with a real 14-second run.
- **Fixed**: [x]

### F-057 A 0 mg dose produces a complete, printable clinical report with no warning
- **Where**: Evidence, validation and reports
- **How to see it**: Doctor screen → Female, 55, creatinine 80, Midazolam, Intravenous bolus, Dose 0, 1 dose, "None of these apply" → Simulate → /reports.
- **What happens**: The server returns 200 and the app prints a full "Midazolam simulation report": Dose 0 mg, "Plasma level 1 h after the last dose: 0 mcg/L, 0 to 0 mcg/L", "Total exposure (AUC 0 to 24 h): 0 mcg·h/L", an empty chart, and the usual grade badge, citations and reproducibility snapshot. Nothing anywhere says the regimen is not a regimen. (Nearby, creatinine 0 and creatinine −5 make POST /api/v1/demo/clinician/simulate return a bare "Internal Server Error" 500 with no JSON detail, as does dose 1e-9 mg.)
- **What should happen**: A zero or absent dose should be refused at the form with a plain message, not simulated and printed. Out-of-range creatinine should give a 422 with a sentence, not a 500.
- **Likely cause**: apps/web/src/pages/Doctor.tsx:145 build() only checks dose !== "", never that it is > 0.
- **Fixed**: [x]

### F-058 Raw Pydantic validation dumps, including a pydantic.dev URL, are shown to the user as the error message
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Interactions tab → example → set "Ki (unbound) (mg/L)" to 0 → "Run interaction". Also Whole body → example → "Fraction unbound in plasma (%)" = 150 → run.
- **What happens**: The red alert reads verbatim: "1 validation error for Perpetration / Value error, Ki must be greater than zero [type=value_error, input_value={'enzyme': 'CYP3A (made-u...ax': None, 'ec50': None}, input_type=dict] / For further information visit https://errors.pydantic.dev/2.14/v/value_error". The whole-body one reads "The server refused the run (HTTP 422): simulation failed: 1 validation error for DrugDisposition Value error, fu must be within (0, 1], got 1.5 [type=value_error, input_value={'fu': Quantity(1.5, "dim…". Neither names the field as it is labelled on screen, so with four medicines × four enzymes there is no way to tell which Ki box is wrong.
- **What should happen**: Map server validation errors to the on-screen field ("Other medicine 1, effect on CYP3A: Ki must be greater than 0 mg/L"), focus it, and never render Python repr, type tags or library URLs.
- **Likely cause**: apps/web/src/sim/demoApi.ts:88-101 `errorDetail` returns `detail` verbatim and falls back to `JSON.stringify(body)`
- **Fixed**: [x]

### F-059 Validation messages quote fractions for fields the screen labels in percent
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Whole body → example → "Fraction unbound in plasma (%)" = 150 → run. Interactions → example → enzyme 1 fm = 70, enzyme 2 fm = 60 → run.
- **What happens**: "fu must be within (0, 1], got 1.5" after the user typed 150 into a box labelled (%). "the fractions through the enzymes add up to 1.3: they cannot be more than 1 (all of the victim's liver clearance)" after the user typed 70% and 60%. The numbers in the message (1.5, 1.3, 1) appear nowhere on the user's screen.
- **What should happen**: Speak the user's units: "Fraction unbound must be between 0% and 100%; you entered 150%" and "The fm values add up to 130%; they cannot exceed 100%". The fm sum should also be checked and shown live under the enzyme panel rather than after a server round trip.
- **Likely cause**: apps/web/src/pages/Interaction.tsx:240-247 (`build()` never checks the fm sum) and apps/web/src/sim/demoApi.ts:88
- **Fixed**: [x]

### F-060 Pressing Enter in any field starts an 80-second run that cannot be cancelled
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Interactions tab → example → click into the "Name" box of Enzyme 1, press End, press Enter.
- **What happens**: A POST to /api/v1/demo/clinician/interaction fires immediately and the button locks to "Simulating 1,000 patients 4 ways…" for 80–110 s. There is no Cancel or Stop button anywhere, no progress indicator and no estimate; the only escape is switching tabs, which destroys the form (see above). With a 1e9 mg perpetrator dose the same run took 107 s.
- **What should happen**: A long, expensive run should not be triggered by a stray Enter on a 40-field form, and while it runs there must be a Cancel button plus honest progress ("about 1 minute"). `abort.current` already exists — expose it.
- **Likely cause**: apps/web/src/pages/Interaction.tsx:355 `onSubmit` on a native form with no `onKeyDown` guard; no cancel control rendered
- **Fixed**: [x]

### F-061 "Apply to all tissues" with an empty source box silently wipes all 11 Kp values, with no undo
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Whole body → "Fill in made-up example" (Kp = 1.5, 3, 2.5, 3, 0.8, 2, 1.2, 6, 1.5, 1, 1) → leave "Set every tissue to" empty → click "Apply to all tissues".
- **What happens**: All eleven Kp boxes become empty. No confirmation, no undo button, no way back except re-typing or clicking the example button (which also overwrites everything else). The button is fully enabled while its source field is blank.
- **What should happen**: Disable "Apply to all tissues" while the box is empty, or ignore an empty value. If a destructive bulk write is kept, offer an Undo.
- **Likely cause**: apps/web/src/pages/WholeBody.tsx:221-229 — the handler writes `allKp` ("") into every tissue unconditionally
- **Fixed**: [x]

### F-062 Kp grid rows are ragged: the "Gut" input sits lower than the rest of its row
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Whole body tab at 1440×900, 1280×800, 700×900 and in dark mode. Look at the "Tissue:plasma partition coefficients (Kp)" grid.
- **What happens**: The label "Gut (GI, pancreas, spleen)" wraps to two lines, so the Gut input box is pushed ≈20 px below the Lung/Liver/Kidney/Brain/Heart boxes in the same row; the row of eleven boxes reads as broken. At 700 px it happens again in the 3-column layout. It is the only two-line label, so the misalignment looks like a rendering fault.
- **What should happen**: Give the grid cells a consistent label block height (`items-end` on the row, a fixed `min-h` on the label, or shorten the label to "Gut" with the organs as helper text) so every input in a row lines up.
- **Likely cause**: apps/web/src/pages/WholeBody.tsx:231-235 (`grid gap-2 sm:grid-cols-3 lg:grid-cols-6` with variable-height labels)
- **Fixed**: [x]

### F-063 No field carries a plausible or accepted range, even where the server enforces one
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Whole body → example → set "Simulated patients" to 10 → run. Also look at "Serum creatinine (µmol/L)", "Enzyme turnover kdeg (1/h)", "Share of the victim's liver clearance through it (fm) (%)", "Ki (unbound) (mg/L)", "Blood:plasma ratio", "Random seed" on both tabs.
- **What happens**: "The server refused the run (HTTP 422): samples: Input should be greater than or equal to 50" — the label is just "Simulated patients" with no hint that the accepted range is 50 to 2000. Only "Age (30 to 100)" carries a range anywhere on either tab. The inputs carry `min="0"` and nothing else, so creatinine 0, fm 400%, kdeg 0, Ki 1e-9 and seed 1e9 are all typed without a murmur and only bounce off the server (or run).
- **What should happen**: Show the accepted/plausible range beside or beneath every box ("Serum creatinine — typical 45 to 90 µmol/L", "Simulated patients — 50 to 2,000", "fm — 0 to 100%, all enzymes together ≤ 100%"), set matching `min`/`max`, and flag physiologically absurd but accepted values before the run.
- **Likely cause**: apps/web/src/pages/WholeBody.tsx:446-472 (`Num` has no min/max/hint prop); ranges exist only in the server schema
- **Fixed**: [x]

### F-064 "Number of doses" accepts 0 and decimals; 0 is only caught by the server, which answers with a wire field path
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Interactions tab → example → set victim "Number of doses" to 0 → "Run interaction". Then try 2.5.
- **What happens**: 0: a POST is sent, 422 comes back, and the alert reads "victim.number_of_doses: Input should be greater than or equal to 1" — the dotted wire path of the request body, not a field name the user can see. 2.5: the client sends 2.5 and the "Planned doses" timeline silently draws 2 doses, so the screen shows a schedule the user did not ask for.
- **What should happen**: Catch 0 and non-integers in the browser with a message naming the on-screen field ("Number of doses must be a whole number of at least 1"), and never surface `victim.number_of_doses` style paths.
- **Likely cause**: apps/web/src/pages/Interaction.tsx:219-237 `build()` checks only for blanks; `doseTimes` at :179 truncates via `Array.from({length: n})`
- **Fixed**: [x]

### F-065 The Interactions tab has no Clear or Reset, unlike every other tab
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Interactions tab → fill the example or type your own values. Look for a way to start over. Compare with "Whole body (expert)" and "Simple model", which both have a "Clear" button next to Run.
- **What happens**: The only buttons are "Fill in made-up example", "Add an enzyme", "Add another medicine", per-row "Remove …" and "Run interaction". To empty a form of up to 4 medicines × 4 enzymes (over 60 inputs) the user must clear each box by hand or reload the page — and reloading drops back to the Doctor-screen tab, losing everything.
- **What should happen**: Add "Clear" beside "Run interaction", matching the other two tabs, and ideally a confirm since it discards a lot of typing.
- **Likely cause**: apps/web/src/pages/Interaction.tsx:595-612 — no clear control is rendered
- **Fixed**: [x]

### F-066 An unexpected API response destroys the whole app instead of showing an error
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: With Playwright: `page.route('**/api/v1/demo/clinician/interaction', r => r.fulfill({status:200, contentType:'application/json', body:'{"drug":"X"}'}))`, then Interactions → example → Run. (A server version skew produces the same thing.)
- **What happens**: "TypeError: Cannot read properties of undefined (reading 'p95') at InteractionResults" and the entire page is replaced by the React Router dev error screen; the shell, the tabs and all typed values are gone. `#tab-interaction` no longer exists in the document.
- **What should happen**: An error boundary around the Simulate page (or the result block) so a bad payload shows "The server sent a result this screen could not read" while the form and everything typed into it survive.
- **Likely cause**: apps/web/src/pages/Interaction.tsx:869+ `InteractionResults` trusts the payload shape; no `errorElement`/boundary on the route in apps/web/src/router.tsx
- **Fixed**: [x]

### F-067 An absurd horizon is accepted and produces an empty chart with overlapping axis labels, presented as a valid result
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Whole body → example → "Simulate up to (h)" = 1000000000 → "Run whole-body simulation" (27 s).
- **What happens**: The run succeeds and grade D is shown. The plasma chart is completely blank with an x-axis running "0 … 1,000,000,000 Time (h)" (114,000 years), while the tissue table underneath still reports "Lung … peak 42.6 mg/L at 36 h" as if all were well. The "Median" series label is printed on top of the "0.01" y-axis tick, so both are unreadable. Nothing warns the horizon is implausible or that the curve is off-scale.
- **What should happen**: Warn above a sane horizon (say 30 days) before running, and when a chart would be empty at the chosen scale say so ("No points in this window") instead of drawing an empty grid. Series labels must never overlap tick labels.
- **Likely cause**: apps/web/src/pages/WholeBody.tsx:210/494 (no bound on `horizon`); the label collision is in apps/web/src/components/BandChart.tsx
- **Fixed**: [x]

### F-068 On a phone the Accept/Edit/Reject column is clipped off-screen and cannot be reached at all
- **Where**: Import, review and patients
- **How to see it**: 390x844 viewport, http://127.0.0.1:5173/simulate, open the import panel, read any file, try to tap Accept on a row.
- **What happens**: The table is 515-574 px wide inside a 324 px container; the radios sit at x=484-544 while the document scrollWidth stays 390 because <main> is overflow-x-clip. Playwright reports "element is outside of the viewport" after scrolling; a real user can read the values but can never accept, edit or reject one. The page cannot be scrolled sideways (window.scrollX stays 0 after a horizontal wheel).
- **What should happen**: Wrap the review table in an overflow-x-auto scroller (as the Recent patients table does) or stack each row into a card below ~640 px.
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:367 (bare <table class="w-full">, no scroll wrapper)
- **Fixed**: [x]

### F-069 "Use reviewed values" is enabled on rows with a blocking check and on files with no values at all
- **Where**: Import, review and patients
- **How to see it**: (a) Upload a CSV whose creatinine is -5 ("Blocking: -5 is not > 0"), tick Accept, press "Use reviewed values". (b) Upload {"resourceType":"Bundle","entry":[]} and press the button.
- **What happens**: (a) The button is live and the only feedback is the raw alert "HTTP 422: not ready: c1 (creatinine) cannot be accepted as it is: -5 is not > 0"; the "Still open:" list never mentions the blocking check. (b) With 0 candidates the button is live and produces "Filled in from the reviewed file. Not in the file, enter by hand: sex, birth_date, creatinine." - it claims a fill-in from a file that gave nothing.
- **What should happen**: Add "Still open: c1 has a blocking check - edit or reject it" and keep the button disabled; disable it entirely when there are no candidates.
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:139-151 (open[] checks only 'reviewed' and conflicts, never issue severity or cands.length)
- **Fixed**: [x]

### F-070 A file with many observations builds an unusable page: 20 000 rows, 20 000 conflict buttons, 13 s per click
- **Where**: Import, review and patients
- **How to see it**: Upload a 4.4 MB FHIR bundle with 20 000 creatinine Observations (valid FHIR, nothing exotic) and press "Read file".
- **What happens**: 44 s with no progress indicator, then: "0 of 20000 reviewed", a conflicts panel containing 20 000 inline id buttons, a "Still open" list of 20 001 items, document height 2 064 351 px, and ticking one radio takes 13 013 ms. The review can never be completed, and nothing warns the user beforehand.
- **What should happen**: Cap or paginate the candidate list (virtualise as DataTable does), group same-field duplicates, and refuse/limit the file with a plain message such as "This file has 20000 values; import at most 200 at a time."
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:391 (unvirtualised map over every candidate) and :306-336 (conflict ids rendered one button each)
- **Fixed**: [x]

### F-071 Every server refusal reaches the clinician as a raw HTTP status and internal field names
- **Where**: Import, review and patients
- **How to see it**: In the import panel: type -5 in "Flag values older than"; then 0.5; then clear the Assessment date; then upload a 20 MB PDF; also type 41+ characters in the CYP2D6 box on /patients.
- **What happens**: "HTTP 422: stale_after_days: Input should be greater than or equal to 0"; "HTTP 422: stale_after_days: Input should be a valid integer, got a number with a fractional part"; "HTTP 422: reference_date: Input should be a valid date or datetime, input is too short"; "HTTP 422: content: String should have at most 13333337 characters" (after 3.3 s of base64 and a 27 MB upload); "CYP2D6 translation unavailable: HTTP 422" with no reason at all.
- **What should happen**: Validate these client-side before sending (non-negative whole number of days, a date, a file size limit) and never show a bare status code or a wire field name; say what to do instead.
- **Likely cause**: apps/web/src/sim/ingestApi.ts:104 (`HTTP ${r.status}: ...`), apps/web/src/components/Cyp2d6Panel.tsx:64, apps/web/src/pages/ImportReview.tsx:107-117 (no client validation)
- **Fixed**: [x]

### F-072 Switching the Simulate tab, reloading or pressing Back silently discards the whole review
- **Where**: Import, review and patients
- **How to see it**: Import a file and make decisions ("2 of 7 reviewed"), then (a) click the "Simple model" tab and back to "Doctor screen"; (b) press F5; (c) click Patients in the nav rail and press Back.
- **What happens**: In all three cases the import panel is collapsed and empty, every decision is gone, and nothing is said about it. Case (c) lost 4 of 7 decisions after a single stray click.
- **What should happen**: Keep the review in state across the tab switch (it is the same screen), and persist in-progress decisions (sessionStorage) or at least warn with beforeunload while decisions exist.
- **Likely cause**: apps/web/src/pages/Simulate.tsx:110-120 (the tab panel unmounts DoctorSim, which owns ImportReview's state)
- **Fixed**: [x]

### F-073 An edit is accepted with no reason, so the audit log records a changed clinical value with an empty justification
- **Where**: Import, review and patients
- **How to see it**: Import any file, set a row to Edit, change the value, leave "Reason for the change" empty, press "Use reviewed values".
- **What happens**: Accepted. The returned log entry is {action: "edit", before: "0.9 mg/dL", after: "1e+06 umol/L", reason: ""}. Pressing E in the keyboard flow also marks a row "edited" (and counts it as reviewed) even if nothing is typed afterwards.
- **What should happen**: A reason must be required before an edited row counts as reviewed, and "Still open" should list "c3 edited without a reason".
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:205-212 (reason passed through unchecked) and :184-195
- **Fixed**: [x]

### F-074 Patient Builder accepts 1e9 and prints BSA 16666666.67 m2 and BMI 100000000000.0 kg/m2 as graded values
- **Where**: Import, review and patients
- **How to see it**: http://127.0.0.1:5173/patients, tick Female, type 1e9 (or 1000000000) into Age, Height, Weight, QT and RR. Also try age 200, weight 680 kg, creatinine 0.
- **What happens**: "Body-surface area (Mosteller) Grade C 16666666.67 m2", "Body-mass index 0.0 kg/m2" (and 100000000000.0 kg/m2 with tiny inputs), "QTc 10000000 ms" - all with a confidence badge and a "How calculated" panel. Only Lean body weight is blocked. With age 200 / weight 680 kg it prints BSA 5.67 m2 and BMI 235.3 kg/m2 with no comment. The trailing zeros (0.0 kg/m2, 0.00 m2) also break the project's no-trailing-zero rule, and seven-digit numbers carry no separators.
- **What should happen**: Reject or flag physiologically impossible inputs at the box (age 0-120 y, weight 0.5-400 kg, height 30-250 cm) and never badge an impossible derived number as a grade C result.
- **Likely cause**: apps/web/src/pages/Patients.tsx:575-598 (Field has only min=0; no max, no plausible range)
- **Fixed**: [x]

### F-075 Saved-patients CSV export has no formula-injection guard
- **Where**: Import, review and patients
- **How to see it**: With a saved-patients list available, create/see a patient whose reference starts with = (tested with =cmd|' /C calc'!A0), then press "Download CSV" on /patients.
- **What happens**: saved-patients.csv contains the line `=cmd|' /C calc'!A0,3,0,dr.smith@example.test,...` verbatim. Opening it in Excel triggers the DDE prompt. The file also has no UTF-8 BOM, so "ünïcode café" is mangled in Excel.
- **What should happen**: Prefix any cell starting with = + - @ tab or CR with an apostrophe (or wrap it), and write a BOM.
- **Likely cause**: apps/web/src/ui/DataTable.tsx:136 (esc only handles quote, comma, newline)
- **Fixed**: [x]

### F-076 One long patient reference pushes Version, Runs, Saved by and Saved out of the saved-patients table
- **Where**: Import, review and patients
- **How to see it**: /patients with a saved list where one reference is 90 characters (the UI allows up to 40, but the server list is rendered as given).
- **What happens**: The Reference column grows from 175 px to 886 px and the table to 1382 px inside a 678 px scroller, so the other four columns are entirely off-view for every row with no visible scrollbar; the truncate class on the label button does not clamp because the column width is not enforced.
- **What should happen**: Keep the configured column width (table-layout fixed with an explicit table width) and ellipsise the label, so the other columns stay visible whatever the reference is.
- **Likely cause**: apps/web/src/ui/DataTable.tsx:173-186 (colgroup widths are not enforced against long unbroken content)
- **Fixed**: [x]

### F-077 The saved-patient record renders only when the list is NOT ready, so "saving is off" is shown above a full stored record
- **Where**: Import, review and patients
- **How to see it**: Open /patients?open=p1 while GET /api/v1/patients returns 404 (demo mode) but GET /api/v1/patients/p1 returns a record.
- **What happens**: The page shows "Saving patients is off here. It needs the hospital database and a login, so the demo never stores what you type." and immediately below it a full record: "Bed 4 test / Version 1: Female, 64 y, creatinine 82 µmol/L". The condition is inverted - the record is deliberately rendered only when the list is unavailable.
- **What should happen**: Never show stored patient data on a screen that states nothing is stored; if the list is unavailable, say the record cannot be opened.
- **Likely cause**: apps/web/src/components/SavedPatients.tsx:138 (`open && a?.state !== "ready"`)
- **Fixed**: [x]

### F-078 Internal engineering strings are printed inside clinician-facing warning boxes
- **Where**: Look, layout and typography
- **How to see it**: Run the Doctor screen simulation above and read the amber "Warning: Check this result" box and the right-hand "Why this result" panel. Also http://127.0.0.1:5173/patients → type Height 170, Weight 72 and read the Body-surface area card. Also /evidence → click the first row and read the bottom of the detail panel.
- **What happens**: The warning box body is "RANGE_NOT_STATED_IN_SOURCE: the source gives no validity range; in routine clinical use for adults, so shown as extrapolated rather than blocked (W-33, product owner to confirm)". The right panel ends "Modelling assumptions used: A-0025, A-0026, A-0027, A-0028." with no way to read them. The Patients BSA card repeats the same SHOUTY_SNAKE constant and the same "(W-33, product owner to confirm)" ticket note. The Evidence detail panel prints "(MODEL_ASSUMPTIONS A-0022)" and "JATS XML parsed by kb/scripts/build_reference_physiology.py".
- **What should happen**: The warning box shows only the sentence a clinician can act on. Machine codes, ticket references ("W-33, product owner to confirm") and repository script paths belong in a collapsed technical detail or a tooltip, never as the first words of a safety warning.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/Doctor.tsx (warning rendering), ui/SeverityAlert.tsx
- **Fixed**: [x]

### F-079 Evidence table is a 2329 px table squeezed into a 678 px scroller with 554 px of the page empty beside it
- **Where**: Look, layout and typography
- **How to see it**: http://127.0.0.1:5173/evidence at 1440x900. Look at the right edge of the table.
- **What happens**: Measured in the DOM: table intrinsic width 2329 px, scroll container clientWidth 678 px, inside a <main> of 1232 px. The "Dosing-critical" header is cut mid-word as "Dosing-critica" at x=919, and the Type / Source / Kind-of-source columns are entirely off-screen behind a horizontal scrollbar. The "Source" column alone is 1319 px — wider than the whole visible area. To the right of the cut-off table sits 554 px of empty page, and a stray helper sentence ("Open a record (click it, or move with the arrow keys and press Enter)…") floating in that whitespace with nothing aligned to it.
- **What should happen**: The table uses the full 1232 px of main; the Source column is truncated with an ellipsis (full text in the detail panel) so all columns fit without horizontal scroll at 1280 px and up.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/ui/DataTable.tsx (no column max-width) and pages/Evidence.tsx
- **Fixed**: [x]

### F-080 H2 is rendered at three different sizes, and parallel column headings differ by 9 px
- **Where**: Look, layout and typography
- **How to see it**: Compare computed font sizes of h2 on /, /patients, /regimens and /validate at 1440x900.
- **What happens**: H2 is 23 px on Home ("Recent patients"), Patients ("Derived physiology") and Regimens ("Medicines and doses"), but 19 px on Validation ("How a drug model passes", "Drug models", "Coverage by route", "Predicted against observed"), and the Regimens side panel uses an H2 at 14 px for "Pre-check" — a 14 px H2 on the same page as 23 px H2s. On /patients the two side-by-side column headings are "Demographics and body" at 14 px and "Derived physiology" at 23 px, so two peers look like a label and a section title.
- **What should happen**: One type scale: a single H2 size used on every screen, and the two parallel columns on Patients given the same heading size.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/Validation.tsx, pages/Patients.tsx, pages/Regimens.tsx
- **Fixed**: [x]

### F-081 The content column jumps 324 px sideways as you move between screens
- **Where**: Look, layout and typography
- **How to see it**: Navigate / → /patients → /simulate → /regimens at 1440x900 and watch the left edge of the content.
- **What happens**: Measured content block widths: 1152 px on Home, Patients, Evidence, Validate, Compare and Reports; 1024 px on Simulate; 828 px on Regimens (because a 340 px aside is reserved). The body text column therefore changes width by up to 324 px between adjacent screens in the same nav group, and the content's right edge never lands in the same place twice.
- **What should happen**: One content measure for every screen, with optional side panels overlaying or docking without re-flowing the main measure.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/Simulate.tsx (max-w-5xl) vs other pages (max-w-6xl); components/Layout.tsx aside reservation
- **Fixed**: [x]

### F-082 Regimens reserves a 340 px column for a 114 px box, for the whole page height
- **Where**: Look, layout and typography
- **How to see it**: http://127.0.0.1:5173/regimens at 1440x900 and at 1280x800.
- **What happens**: The <aside> measures 340 px wide × 113.6 px tall at x=1100. Below it, roughly 790 px of the column is empty for the entire scroll of a 1046 px page, while the main content is compressed from 1152 px to 828 px — the "Medicines and doses" row, the dose timeline and the HLA section all lose a quarter of their width to serve a box the height of two lines of text.
- **What should happen**: The pre-check panel collapses to its content height and the main column reclaims the width, or the panel becomes an inline banner above the medicine list until it has something to say.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/components/Layout.tsx / pages/Regimens.tsx context-panel slot
- **Fixed**: [x]

### F-083 Whole-body Kp grid: one wrapped label knocks its input out of the row
- **Where**: Look, layout and typography
- **How to see it**: http://127.0.0.1:5173/simulate → "Whole body (expert)" tab → scroll to "Tissue:plasma partition coefficients (Kp)" at 1440x900.
- **What happens**: "Gut (GI, pancreas, spleen)" wraps to two lines, so its input box sits ~20 px lower than the Lung, Liver, Kidney, Brain and Heart boxes in the same row. The second row then has 5 cells in a 6-column grid, leaving a hole. The result is a ragged, broken-looking grid of eleven numeric inputs.
- **What should happen**: Fixed-height label area (or a two-line reserve) so every input in a row shares one baseline, and a grid that fills or balances the final row.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/WholeBody.tsx (Kp grid)
- **Fixed**: [x]

### F-084 Empty required fields fall back to the browser's own grey validation bubble; there is no inline error style anywhere
- **Where**: Look, layout and typography
- **How to see it**: http://127.0.0.1:5173/simulate → pick Midazolam, leave "Time between doses (hours)" empty, press Simulate.
- **What happens**: A native OS tooltip "⚠ Please fill out this field." pops out of the field in Chrome's own dark-grey chrome, overhanging the content area and vanishing on the next click. The field itself gets no error border, no error text, no error colour. I found no inline error treatment on any form in the app.
- **What should happen**: The design system's own error state: red/critical border on the field, a persistent message beneath it naming what is missing, and focus moved to the first offending field.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/Doctor.tsx (relies on HTML required + browser validation)
- **Fixed**: [x]

### F-085 The "research use only" watermark paints over modal dialogs
- **Where**: Look, layout and typography
- **How to see it**: Any screen → press Ctrl+K (command palette), then Escape, then ? (keyboard shortcuts). Look at the dialog surface, especially the top-right and bottom-left.
- **What happens**: Faint diagonal "RESEARCH USE ONLY" text runs across the inside of both dialogs. The watermark element is `fixed inset-0 z-50`, above the dialog layer. It is also the fourth simultaneous copy of the same warning on every screen (amber top banner + per-page caution callout + footer "Research use" + watermark), and it is the only one of the four that degrades the legibility of data tables and charts.
- **What should happen**: The watermark sits below dialogs and popovers, and is dropped from screens that already carry the banner plus a caution callout — the banner alone is unmissable.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/components/Watermark.tsx:34
- **Fixed**: [x]

### F-086 Unstyled native selects sit next to design-system inputs on every form
- **Where**: Look, layout and typography
- **How to see it**: Compare controls on /simulate (Drug), /regimens (HLA "Drug", the unlabelled dose-unit select in each medicine row) and /evidence (Status / Type / Kind of source).
- **What happens**: Text inputs use the app's .vp-input style (teal focus ring, token border, 40 px height); every <select> is the raw platform control with a different border colour, a different height and the OS arrow. On /evidence the three filter selects are also three different widths (115 / 165 / 205 px) for no reason, and the "Dosing-critical only (468)" checkbox beside them is off the selects' centre line. On /regimens the dose unit select has no label at all, sitting bare beside "Dose".
- **What should happen**: One styled select component matching .vp-input; filter selects on a shared width grid; every control labelled, including the dose unit.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/Evidence.tsx, pages/RegimenBuilder.tsx, pages/Doctor.tsx
- **Fixed**: [x]

### F-087 Body map reads as a cartoon, and its colour scale points the eye at the lowest values
- **Where**: Look, layout and typography
- **How to see it**: Run the Doctor screen simulation and scroll to "Levels in the organs", in both light and dark mode.
- **What happens**: The figure is a thick magenta-outlined human silhouette with blue/green/yellow blobs for organs — in dark mode the skin outline and limb bars glow bright magenta and dominate the panel. The legend is a 5-step viridis ramp ("below 29.6" purple → "77.4 and above" yellow); the most saturated, most eye-catching swatch is the *lowest* band, so colour is pointing away from meaning. A third colour system fights it: the selected organ row (Liver) gets a teal highlight while its own swatch is purple.
- **What should happen**: One sequential ramp built from the app's single accent, light = low → dark/saturated = high, a thin neutral outline for the body, and selection expressed with the accent only.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/components/BodyMap.tsx
- **Fixed**: [x]

### F-088 Organ levels are unsorted, so the highest tissue concentration is ninth in the list
- **Where**: Look, layout and typography
- **How to see it**: Doctor screen result → "Levels in the organs" list.
- **What happens**: Order is anatomical: Brain, Lungs, Heart, Liver, Kidneys, Gut, Gonads, Muscle, Fat, Bone, Skin. Fat (adipose) at 107 mcg/L is the highest value by a wide margin and is ninth of eleven; Lungs 57.7 and Heart 55.7 are second and third but appear before Liver 32.9. There is no sort control and no visual ranking cue. Values are right-aligned with the "90% range …" sub-line also right-aligned, so the numeric column has a ragged left edge and cannot be scanned down.
- **What should happen**: Default sort by level, descending, with a toggle back to anatomical order; tabular-nums values on a shared decimal alignment so the column scans.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/components/BodyMap.tsx:255-278
- **Fixed**: [x]

### F-089 An unlabelled bar under each headline number reads as a progress bar
- **Where**: Look, layout and typography
- **How to see it**: Doctor screen result → the three readout tiles.
- **What happens**: Under "33.8 mcg/L median" there is a horizontal track, part teal part grey, with a small vertical tick. It has no end labels, no scale, no legend and no caption. At 1280 px it spans the full tile and looks exactly like a loading/progress bar or a disabled slider. The source comments it as "Decorative" — but it is the only graphic in the most important tile on the screen, and it is on a log scale, which nothing on screen says.
- **What should happen**: Either label it (low and high endpoints printed at the bar's ends, "log scale" noted) so it earns its place, or remove it and let the number and its range be the hero.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/Doctor.tsx:683 (RangeBar)
- **Fixed**: [x]

### F-090 Charts are weakly labelled: no band legend, series label floats outside the plot, export links are bare 12 px words
- **Where**: Look, layout and typography
- **How to see it**: Doctor screen result → "Midazolam plasma concentration" chart and the "Midazolam level in liver" chart below it.
- **What happens**: The shaded 5th-95th percentile band has no legend entry at all — its meaning is only in a prose sentence below the chart. The single series label "Median" is printed outside the plot area at the right edge, floating against the panel border rather than in a legend. The x axis is labelled 0, 10, 20, 30 while the data runs to 36 h, so the curve and band end past the last tick with no terminal label. The export affordances are a download glyph and the bare words "PNG SVG CSV" at 12 px with no button, border or separators, next to a "Log scale" checkbox — hard to see and a small hit target.
- **What should happen**: A proper legend containing both the median line and the band swatch; an axis that ends on a labelled tick at the simulated horizon; export offered as one labelled button or menu.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/components/BandChart.tsx, ui/chartExport.ts
- **Fixed**: [x]

### F-091 The dose timeline degrades to a meaningless 0-1 h axis and a garbled row label
- **Where**: Look, layout and typography
- **How to see it**: http://127.0.0.1:5173/regimens → type "mida" in "Find a drug with a model", press ArrowDown then Enter; then type "Warfarin 5 mg" in "Other medicine (no model)" and press "Add to timeline". Look at the "Every dose, 2 medicines" panel without entering any schedule.
- **What happens**: The x axis renders 0, 0.2, 0.4, 0.6, 0.8, 1 "Hours on the regimen clock" with both medicines drawn as a single dot at t=0 — a one-hour axis with 12-minute ticks representing nothing. Zoom in / Zoom out buttons are live on this empty axis. Each row's caption wraps into "dose not entered route not chosen", which reads as one garbled phrase rather than two separate missing facts.
- **What should happen**: Until at least one schedule is entered, show an honest empty state instead of an axis; when partially entered, write the missing facts as a list ("Dose not entered · Route not chosen") so wrapping cannot fuse them.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/components/DoseTimeline.tsx
- **Fixed**: [x]

### F-092 Evidence values carry trailing zeros and the micro prefix is spelled two ways in one product
- **Where**: Look, layout and typography
- **How to see it**: http://127.0.0.1:5173/evidence, read the Value column; then open the first row's detail panel; then compare with the "Serum creatinine (µmol/L)" label on /patients and /simulate.
- **What happens**: Values print as "6.00 percent", "18.00 percent", "-1.200", and the detail panel repeats "6.00 percent" as its hero value — trailing zeros, against the project's stated rule. The creatinine conversion row shows "88.4 umol/L/(mg/dL)" with a plain "u", while Patients and Simulate label the same quantity "µmol/L" with the micro sign. One row also shows a garbled unit, "3600 cm·kg/m··4" (doubled middot, orphan exponent).
- **What should happen**: No trailing zeros (6 percent, 18 percent, -1.2); one spelling of the micro prefix throughout; unit strings rendered from a formatter that cannot emit a doubled separator.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/Evidence.tsx value rendering / ui/format.ts
- **Fixed**: [x]

### F-093 No reference range is shown beside any input anywhere in the app
- **Where**: Look, layout and typography
- **How to see it**: Walk /patients, /simulate (all four tabs) and /regimens and read every field label.
- **What happens**: "Age (30 to 100) (years)" on Simulate is the only field in the entire product that states a range — and it states it twice-bracketed. Serum creatinine, Height, Weight, QT interval, RR interval, Dose (mg), Number of doses, Time between doses, Glomerular filtration rate, Fraction unbound in plasma, Blood:plasma ratio, Hepatic intrinsic clearance, CL/F, V/F, ka, fu, fm, kdeg and all eleven Kp boxes have no typical or plausible range at all. Nor do the derived outputs: the Patients page prints "1.84 m²" and "24.9 kg/m²" and the banner prints "eGFR 79.5 mL/min/1.73 m²" with no normal band, so nothing on screen says whether a number is ordinary or alarming.
- **What should happen**: A quiet reference range under or beside every input ("Typical 60–110 µmol/L"), and a normal band on every derived readout (BMI 18.5–24.9 kg/m², eGFR ≥ 90 mL/min/1.73 m², QTc < 450 ms), with out-of-range values marked by colour.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/Patients.tsx, pages/Doctor.tsx, pages/WholeBody.tsx, pages/Interaction.tsx
- **Fixed**: [x]

### F-094 Validation page stacks four different content widths, leaving a ragged right edge and half the screen empty
- **Where**: Look, layout and typography
- **How to see it**: http://127.0.0.1:5173/validate at 1440x900.
- **What happens**: On a 1152 px content area the bullet list ends at ~780 px, the "Drug models" table at ~780 px, the "Coverage by route" table at ~1000 px and the "Predicted against observed" box at ~1150 px — four right edges in one scroll. The "Coverage by route" table has one row whose "By mouth" cell holds a five-line paragraph, making the row ~130 px tall with "Midazolam" stranded at the top. The GMFE definition is rendered as ASCII monospace, "GMFE = 10^( (1/n) · Σ |log10(fold error)| )". The page's own subject — predicted vs observed — has no chart, only a dashed empty box.
- **What should happen**: One measure for prose, one for tables; long explanatory cells moved to a footnote row; the formula set as typography rather than code; and the pred-vs-obs panel given a placeholder axis so the page shows what it is for.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/Validation.tsx
- **Fixed**: [x]

### F-095 The whole unsaved regimen is destroyed by any navigation or reload, while the status bar says "Nothing unsaved"
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → add Midazolam, set Dose 5 mg and Route Intravenous bolus, add "Ceftriaxone" as a second medicine → click "Simulate" in the left nav → press browser Back. Separately: build the same regimen and press F5.
- **What happens**: Back returns to /regimens showing "No medicines yet"; the reload does the same. No confirmation, no beforeunload prompt, no draft. Throughout, the status bar in the footer reads "Nothing unsaved" even with a two-drug regimen with doses on screen.
- **What should happen**: Either keep the regimen (sessionStorage / router state) or warn before discarding it; at minimum the status bar must not claim "Nothing unsaved" when there is unsaved work.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:190 — `lines` is plain component state with no persistence and nothing feeding the shell's unsaved indicator.
- **Fixed**: [x]

### F-096 Undo after two removals silently restores only one medicine
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → add "Amiodarone", "Bisoprolol", "Clopidogrel" as other medicines, type doses 100, 200, 300 → press Remove on Amiodarone, then Remove on Bisoprolol, then press Undo.
- **What happens**: Only Bisoprolol (200) and Clopidogrel (300) are on screen; Amiodarone 100 mg is gone for good. The status says "Bisoprolol restored." and the Undo link disappears, so nothing tells the user a second medicine was lost. Adding any new medicine also silently drops the pending Undo.
- **What should happen**: Either keep an undo stack, or state plainly that only the last removal can be undone. A prescribing screen must not drop a medicine with no trace.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:239-248 — each `remove` overwrites `undo` with a closure over the list as it was at that moment, so the second removal's snapshot already excludes the first removed row.
- **Fixed**: [x]

### F-097 Moving one dose on the timeline silently re-times the entire course
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → Midazolam, Dose 5 mg, Intravenous bolus, Number of doses 4, Every 6 (doses at 0, 6, 12, 18 h) → focus the LAST dose on the timeline and press ArrowRight four times (or drag the 2nd dose to the right).
- **What happens**: All four doses move together: 2, 8, 14, 20 h — "First dose at (h)" changed from 0 to 2. Each dose's own label says "Left and right arrows move it", implying only that dose moves. Dragging the 2nd dose 200 px right jumped the whole course to 9.25, 15.25, 21.25, 27.25 h.
- **What should happen**: Either move only the dose being dragged, or label the control honestly ("moves the whole course") and say in the status line what changed.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:389-398 — onMoveDose always rewrites `start`, so every dose index shifts.
- **Fixed**: [x]

### F-098 "B against A" says "Ranges overlap" when the dose was doubled and every result doubled
- **Where**: Regimen builder and regimens
- **How to see it**: Run Midazolam 5 mg IV bolus on /simulate (male, 55 years, creatinine 80), press "Keep as scenario A for comparison", change only the dose to 10 mg, Simulate again, then open /compare.
- **What happens**: The table shows A 30.1 mcg/L vs B 60.2 mcg/L, A 152 mcg·h/L vs B 303 mcg·h/L — an exact doubling — and the "B against A" column says "Ranges overlap" for all three rows, each with an "=" (equals) icon. Screenshot: /tmp/claude-0/s/757014597005/scratchpad/probe/cmp_04_pair.png
- **What should happen**: The verdict column should report the change in the medians (e.g. "median about 2× higher") and reserve "ranges overlap" for a separate, clearly secondary statement. As written, the column plus the equals icon reads as "no meaningful difference" for a doubled dose. The honest footnote is there but is below the table and in small grey text.
- **Likely cause**: apps/web/src/pages/Compare.tsx:67-77 — overlap() only returns higher/lower when the 5th–95th bands are fully disjoint, which population variability makes nearly unreachable; OVERLAP_TEXT pairs the result with an Equal icon.
- **Fixed**: [x]

### F-099 Unticking "Log scale (both charts)" on /compare makes both charts blank with no explanation
- **Where**: Regimen builder and regimens
- **How to see it**: On a /compare page with A and B present, untick "Log scale (both charts)".
- **What happens**: Both plots become empty: the y-axis runs 0 to 10,000 mcg/L (driven by the first post-bolus point) while every clinically relevant value is under 100 mcg/L, so the median line lies flat on the x-axis and the band is invisible. The caption's log-scale explanation disappears and nothing replaces it. Screenshot: /tmp/claude-0/s/757014597005/scratchpad/probe/cmp_06_linear.png
- **What should happen**: On linear scale either clip the axis to a readable range or say "the first minutes after the bolus put the rest of the curve below one pixel; use the log scale or the table". A checkbox that silently blanks both charts is a dead control.
- **Likely cause**: apps/web/src/pages/Compare.tsx:122 `const top = Math.max(...a.data.plasma.p95, ...b.data.plasma.p95)` fed to `yTopAtLeast` at line 292; the code comment at line 126 shows the author knew.
- **Fixed**: [x]

### F-100 Pressing Calculate with a negative value does nothing visible, and the app's own friendlier message is unreachable
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → open the static calculator → "Fill in made-up example" → set Ki to -1 → press Calculate.
- **What happens**: Nothing happens in the page: the aria-live region is empty, no [role=alert] exists, no result appears. Only a native Chromium bubble ("Value must be greater than or equal to 0.") flashes, which is not in the live region and is invisible to a screen-reader user. The field is not styled as invalid.
- **What should happen**: Show the author's own message ("Ki cannot be negative.") in the page's alert region, and mark the field. Today toDdiRequest's negative check at Regimens.tsx:112 can never run because native validation blocks submit first.
- **Likely cause**: apps/web/src/pages/Regimens.tsx:467 — `min="0"` on the Num input stops form submission, so the onSubmit handler (line 157) never fires.
- **Fixed**: [x]

### F-101 A failing server shows the user the literal word "undefined" and a raw HTTP status code
- **Where**: Regimen builder and regimens
- **How to see it**: Intercept POST /api/v1/demo/ddi/static and return 500 with a non-JSON body (script /tmp/claude-0/s/757014597005/scratchpad/probe/reg_25_fail2.cjs), then press Calculate.
- **What happens**: The red alert reads: "The server refused the calculation (HTTP 500): undefined". With real 422s the user instead sees internal wording that does not match the form, e.g. typing 150 in a field labelled "(%)" gives "fm must be a fraction between 0 and 1, got 1.5" — the number quoted is the converted fraction, not what was typed.
- **What should happen**: Never print "undefined". Validate the percentage range on the client in the form's own vocabulary ("fm must be between 0% and 100%"), and show a plain sentence rather than an HTTP code when the server fails.
- **Likely cause**: apps/web/src/pages/Regimens.tsx:176-181 — when the body is not JSON, `detail` is undefined and `JSON.stringify(undefined)` returns undefined, which interpolates as "undefined"; toDdiRequest (lines 108-114) has no upper-bound check on fm/Fg.
- **Fixed**: [x]

### F-102 Hiding the context panel removes every pre-check warning with no count, and the state survives a reload
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → add "Warfarin" twice via "Other medicine (no model)" → the Pre-check panel shows warnings including "Warfarin is listed 2 times" → click the "Hide the context panel" button in the panel header → reload the page.
- **What happens**: Every warning vanishes from the screen; the main column never mentions "listed 2 times". The collapsed rail button is just the word "Pre-check" with no aria-label, no aria-expanded and no count or dot for the hidden warnings. After a reload the panel is still hidden, so a clinician who collapsed it once never sees the safety panel again until they happen to notice the rail.
- **What should happen**: The rail button should carry the number of open warnings (and their highest severity) and a proper aria-label/aria-expanded, or warnings should also surface in the main column.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:418-464 — all checks live inside ContextPanelContent with nothing mirrored outside it.
- **Fixed**: [x]

### F-103 The HLA panel offers allele radios that do nothing for half its drugs, and the alleles those drugs need cannot be entered
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → HLA check → Drug = abacavir (or allopurinol) → set HLA-B*15:02 and HLA-A*31:01 to any of the nine combinations → "Check HLA risk". Also: Drug = oxcarbazepine with only HLA-A*31:01 set.
- **What happens**: All nine combinations give the identical "Rule not loaded yet" answer for abacavir/allopurinol — the radios are inert, and HLA-B*57:01 (abacavir) and HLA-B*58:01 (allopurinol) have no input at all. For oxcarbazepine, setting only HLA-A*31:01 gives "No HLA result entered"; the form gives no hint beforehand that A*31:01 is not used for that drug.
- **What should happen**: Show only the alleles the selected drug's rule uses, name the allele the drug actually needs, and say before submission which entered results will be ignored.
- **Likely cause**: apps/web/src/pages/HlaPanel.tsx:93-110 renders every allele from /hla/drugs for every drug, regardless of which the chosen drug's rule reads.
- **Fixed**: [x]

### F-104 The headline HLA row asserts a genotype the user marked "Not tested"
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → HLA check → Drug = carbamazepine, HLA-B*15:02 = Not tested, HLA-A*31:01 = Negative → "Check HLA risk".
- **What happens**: The bold headline reads "Guideline row found: HLA-B*15:02 negative and HLA-A*31:01 negative" and the body says "Normal risk of carbamazepine-induced SJS/TEN, DRESS, and MPE" — flatly contradicting the "Not tested" radio still selected on screen. The CPIC footnote that justifies assuming negative is several paragraphs lower in small text.
- **What should happen**: The headline should state the assumption at the point of the claim, e.g. "HLA-B*15:02 not tested — assumed negative per CPIC footnote a; HLA-A*31:01 negative", so the row can never be read as a test result the patient does not have.
- **Likely cause**: apps/web/src/pages/HlaPanel.tsx:132-139 prints `data.genotype_row` verbatim with no cross-check against the entered `geno`.
- **Fixed**: [x]

### F-105 Duplicate medicines generate React duplicate-key errors in the pre-check list
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → add Midazolam twice from the drug search (or type the same name twice into "Other medicine").
- **What happens**: The console fills with "Encountered two children with the same key … Non-unique keys may cause children to be duplicated and/or omitted" — 30+ occurrences in one session — because both rows produce a check titled "Midazolam: dose, route not entered yet". React may drop one of the two warnings.
- **What should happen**: Key the alerts by the regimen line key, not by the human-readable title, so a per-medicine warning can never be omitted.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:434 and :453 use `key={c.title}`; preCheck (lines 88-124) builds identical titles for identical drug names.
- **Fixed**: [x]

### F-106 The timeline can be zoomed into an empty window with no doses and no way to reset
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → Midazolam 5 mg IV bolus, 4 doses every 6 h (doses at 0, 6, 12, 18 h) → press "Zoom in" five times (it disables after that).
- **What happens**: The visible window becomes 9.155 to 9.745 h, which contains no dose at all: the lane is blank with no "no doses in this window" note. There is no "Fit" or "Reset zoom" control — the only way back is six clicks of Zoom out.
- **What should happen**: A reset/fit control, and a note in the lane when the current window holds no dose.
- **Likely cause**: apps/web/src/components/DoseTimeline.tsx:85-92 — zoom() centres on the current midpoint with no awareness of where the doses are, and setView(null) is only reachable by zooming all the way out.
- **Fixed**: [x]

### F-107 Negative and non-numeric doses are accepted and reported as "not entered"
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → add Midazolam → type "abc" into Dose, then "-5".
- **What happens**: Both are kept in the field. The timeline label reads "dose not entered" and the pre-check says "Midazolam: dose … not entered yet / Nothing is filled in for you." — but a dose WAS entered, it is just invalid. No field-level error, no invalid styling, and the Simulate button's reason also says "Enter the dose."
- **What should happen**: Reject or flag the value where it was typed ("a dose must be a positive number"), rather than telling the user nothing was entered when their typing is sitting in the box.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:512-519 is a plain text input with no validation; preCheck (line 112) collapses "invalid" into "not entered".
- **Fixed**: [x]

### F-108 The drug search promises brand, class and code matching but only the generic name is searchable, and a load failure is reported as a spelling mistake
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → type "Hypnovel", "benzodiazepine" or an RxNorm code into "Find a drug with a model". Separately, make GET /api/v1/demo/clinician/drugs return 500 and then search for "mid".
- **What happens**: The placeholder reads "Generic or brand name, class, or code" but every entry is built with brands: [], drugClass: "" and codes: [], so only the generic matches. When the drug list fails to load, the dropdown says "No drug matches \"mid\". Check the spelling, or search by brand or class." — blaming the user's typing for a server failure. The catalogue also contains exactly one drug (midazolam), with no "1 of 1" or "more drugs coming" indication.
- **What should happen**: Either populate brands/class/codes or drop them from the placeholder; and when the catalogue failed to load, say so in the dropdown instead of suggesting a spelling check.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:207-215 builds DrugEntry with empty brands/class/codes; apps/web/src/ui/DrugSearch.tsx:106-109 has one no-match message with no knowledge of load state.
- **Fixed**: [x]

### F-109 "Recent patients" spins forever on a malformed response, with an uncaught page error
- **Where**: Resilience and failure handling
- **How to see it**: Load http://127.0.0.1:5173/ while /api/v1/patients returns 200 with a non-JSON body (e.g. `{bad`). Wait 15 s or longer.
- **What happens**: The Home page "Recent patients" section shows "Loading saved patients…" indefinitely — still there after 15 s — and two uncaught page errors (`Expected property name or '}' in JSON at position 1`) are thrown. The section never reaches an error state because the promise rejects rather than resolving.
- **What should happen**: The JSON parse must be inside the same try/catch as the fetch so the failure becomes "Saved patients could not be loaded", and the loading state must have a terminal failure branch so the spinner can never be permanent.
- **Likely cause**: apps/web/src/sim/patientsApi.ts:102 — `return { ok: true, data: (await r.json()) as T }` sits outside the try block; apps/web/src/components/SavedPatients.tsx:53 — `void savedPatients().then(...)` with no `.catch`.
- **Fixed**: [x]

### F-110 Footer claims "API: connected" while every API call is failing
- **Where**: Resilience and failure handling
- **How to see it**: Load any page, then take the API away (browser offline, or page.route failing every /api/** with 500). Look at the footer. Also reproduced during the offline-mid-run test and the mobile/dark offline sweep.
- **What happens**: The footer indicator stays green and reads "API: connected" while every request on the page is returning 500 or ERR_FAILED and the screens above it are showing "could not be reached" messages. It is only correct if the API is already down at page load (then it correctly reads "not reachable"). If /health merely hangs, it stays on "checking" forever (still "checking" after 25 s).
- **What should happen**: The health check should re-run on an interval and after any failed API call, and should time out; the indicator must reflect the current state, not the state at mount. A system-state badge that lies is worse than none in a clinical tool.
- **Likely cause**: apps/web/src/components/SafetyFooter.tsx:14-23 — one `fetch("/health")` in a `useEffect` with `[]` deps, no interval, no timeout.
- **Fixed**: [x]

### F-111 A slow or hung run sticks on "Simulating…" forever, with no cancel and a reassurance that is false
- **Where**: Resilience and failure handling
- **How to see it**: Start a Doctor screen run and then make the response never arrive (browser offline mid-run, or page.route holding /clinician/simulate open). Wait.
- **What happens**: After 190 s the page still reads "Simulating 1,000 virtual patients: 190 s so far, usually a few seconds." The submit button is a disabled "Simulating…" and there is no Cancel/Stop button anywhere on the screen (searched for cancel/stop/abort — 0 matches). There is no request timeout, so the state never resolves. The only escape is a reload, which (see next finding) destroys every typed input.
- **What should happen**: Every run needs a timeout (and the fetch already has an AbortController wired in), a visible Cancel button, and progress text that stops claiming "usually a few seconds" once it is clearly not — e.g. "Still running after 60 s. Cancel and try again?".
- **Likely cause**: apps/web/src/pages/Doctor.tsx:540-570 — the action bar has only the submit button and RunProgress; `runClinician` in apps/web/src/sim/clinicianApi.ts has no timeout, and `abort.current?.abort()` can only be reached from a new submit, which the disabled button prevents.
- **Fixed**: [x]

### F-112 Switching sub-tab, navigating away, or reloading silently destroys all typed inputs and the finished result
- **Where**: Resilience and failure handling
- **How to see it**: (a) Doctor screen: fill the form, Simulate, wait for the result; click the "Simple model" tab, then click "Doctor screen" again. (b) With a result on screen, click "Compare" in the nav, then press browser Back. (c) Start a run and press F5 1.5 s in.
- **What happens**: In all three cases the result is gone (0 result blocks) and every field is blank again — sex, age, creatinine, drug, route, dose, number of doses, measured levels. A 20-40 s simulation plus all the patient data entered by hand is lost with no confirmation, no warning and no way to get it back. Throughout, the footer keeps saying "Nothing unsaved". The shared scenario store does keep the run (the Compare page says "Your latest run is …"), so the doctor screen is throwing away state the app still holds.
- **What should happen**: Form state and the last result must survive tab switching and in-app navigation (lift into the existing scenario context or sessionStorage), and the footer's "Nothing unsaved" must not be shown while there is an unsaved run or unsaved typed input; a reload or navigation that would discard a run should warn first.
- **Likely cause**: apps/web/src/pages/Simulate.tsx:110-118 — the tab panel unmounts DoctorSim entirely, and all of its state lives in component-local useState (apps/web/src/pages/Doctor.tsx:79 onwards).
- **How it was fixed**: the result and the stamp it was run with now go through `useKept`, like the inputs already did, so a tab switch or in-app navigation keeps both. A run that was in flight when the screen went away comes back as "interrupted", because its request cannot be waited for any more. A reload still clears everything, and deliberately so: SPEC §12 forbids patient data at rest in the demo, so nothing typed here is written to disk or to browser storage.
- **Fixed**: [x]

### F-113 Server 500s are shown to the clinician as the bare words "Internal Server Error"
- **Where**: Resilience and failure handling
- **How to see it**: Doctor screen: Female, Age 60, Serum creatinine 0, Midazolam, IV bolus, Dose 5, 1 dose, "None of these apply", Simulate. Also: with a result on screen, click "Download report (HTML)" while the report endpoint returns 500.
- **What happens**: A red alert appears containing only "Internal Server Error" (for the report button: "HTTP 500: Internal Server Error"). It does not say what went wrong, which input caused it, whether the user can fix it, or whether to retry. The user's actual mistake — entering 0 for creatinine — is never mentioned.
- **How it was fixed**: `serverMessage` already translates every 5xx into a sentence (F-071); what was left was the server's side, done under F-114: a request carrying NaN or Infinity is refused with 422 and the field named, instead of reaching the engine and coming back as a bare 500.
- **What should happen**: The client should translate any 5xx into a plain sentence with a next step ("The server could not finish this run. Check the serum creatinine, or try again."), and the server should return a 422 naming the field instead of a 500 (see the next finding).
- **Likely cause**: apps/web/src/sim/demoApi.ts errorDetail() falls back to `r.statusText` when the body is not JSON; apps/web/src/sim/clinicianApi.ts runClinician passes that straight to the alert.
- **Fixed**: [x]

### F-114 API returns 500 with a plain-text body for several reachable bad inputs that deserve a 422
- **Where**: Resilience and failure handling
- **How to see it**: curl -s -X POST http://127.0.0.1:8000/api/v1/demo/clinician/simulate -H 'content-type: application/json' -d '{"sex":"female","age":{"value":60,"unit":"yr"},"creatinine":{"value":0,"unit":"umol/L"},"exclusions":[],"confirmed_none":true,"drug":"midazolam","route":"iv_bolus","dose":{"value":5,"unit":"mg"},"number_of_doses":1}' — and the same body with dose value NaN, Infinity, -Infinity or 1e400 (all legal to Python's JSON parser).
- **What happens**: All five return `HTTP 500` with `content-type: text/plain` and the 21-byte body `Internal Server Error`. Contrast: age 200 correctly returns 422 with "reference physiology covers ages 30 to 100 years; got 200.0 (BLOCKED: ...)". Because the body is not JSON, the web client's errorDetail() cannot extract anything and falls back to the status text, which is what produces the useless alert above.
- **What should happen**: Reject creatinine <= 0 and non-finite quantity values in the request model with a 422 and a message naming the field, so the error is both correct HTTP semantics and something the UI can show.
- **Likely cause**: apps/api/src/vp_api/clinician.py — the Quantity validator accepts float('nan')/float('inf') and creatinine is not bounded below; the eGFR computation then raises.
- **Fixed**: [x]

### F-115 Values of 0 or less typed into the Patient Builder are silently discarded and reported as "not entered"
- **Where**: Resilience and failure handling
- **How to see it**: http://127.0.0.1:5173/patients. Female, Age 60, Height 170, Weight 70. Type 0 into "Serum creatinine". Then type 400 into "QT interval" and 0 into "RR interval".
- **What happens**: With 0 sitting visibly in the creatinine box, the eGFR row reads "Needs: creatinine, acute care. Nothing is filled in for you." With 400 and 0 in the ECG boxes, the QTc row reads "Needs: RR. Nothing is filled in for you." The app tells the user a field is empty while their own typed value is on screen in that field. Negative values behave the same way.
- **What should happen**: A value the user typed must never be dropped without a word. Either refuse it inline ("Serum creatinine must be greater than 0") or send it and let the server say why it cannot be used.
- **Likely cause**: apps/web/src/pages/Patients.tsx:79-82 — `if (v !== null && Number.isFinite(v) && v > 0) out[k] = ...`, so 0, negatives and non-finite values are omitted from the request entirely.
- **Fixed**: [x]

### F-116 Empty drug list leaves the Doctor screen with no explanation and a button that does nothing visible
- **Where**: Resilience and failure handling
- **How to see it**: Load http://127.0.0.1:5173/simulate with /api/v1/demo/clinician/drugs returning `[]`. Press Simulate.
- **What happens**: The Drug select contains only "Choose…" and the page says nothing about why there are no medicines — it looks identical to a page that is about to work. Pressing Simulate produces no request, no alert, no message and no change anywhere on the page (the submit is stopped by native HTML validation whose bubble is attached to a control the user may not even be looking at). The same dead-feeling press happens for any invalid field, e.g. Dose -5: no alert region text, nothing appended to [role="alert"].
- **What should happen**: An empty drug list should render a message where the select is ("No medicines with a model are available on this server") and disable Simulate with a reason. Invalid-field submits should produce the app's own inline error summary next to the button, not rely only on the native bubble.
- **Likely cause**: apps/web/src/pages/Doctor.tsx — the drugs listing has a loading branch ("Loading medicines…") and an error branch but no empty-array branch; validation in build() is only reached after native validation passes.
- **Fixed**: [x]

### F-117 "6800000.0 kg/m²" shown as "Exact (definition)" — trailing zero, no thousands separator, no plausibility flag
- **Where**: Resilience and failure handling
- **How to see it**: http://127.0.0.1:5173/patients. Female, Age 60, Height 1 (cm), Weight 680 (kg). Read the "Derived physiology" panel.
- **What happens**: Body-mass index reads "6800000.0 kg/m²" and is badged "Exact (definition)" with an empty grade-reasons list — no out-of-range flag at all, even though the sibling rows do flag it (BSA is marked "Extrapolated, not validated" and lean body weight is "Blocked: outside the equation's validated range ... BMI_ABOVE_VALIDATED_RANGE"). The number itself breaks three of the project's own ISMP rules at once: a trailing zero (REQ-099, "6.00 read as 600"), no thousands separator, and it is presented as exact.
- **What should happen**: BMI needs the same domain check as its neighbours (blocked or flagged above a plausible ceiling), and must go through the shared formatter: "6,800,000 kg/m²" at most, and ideally no value at all for an impossible body.
- **Likely cause**: apps/api/src/vp_api/derive.py — the bmi item carries no domain rule and its value string is built with raw pint formatting rather than the display rules in apps/web/src/ui/format.ts.
- **Fixed**: [x]

### F-118 A 50 MB request body is accepted and the whole 50 MB of user input is echoed back in the error message
- **Where**: Resilience and failure handling
- **How to see it**: curl -X POST http://127.0.0.1:8000/api/v1/demo/clinician/simulate -H 'content-type: application/json' --data-binary @big.json where big.json is a valid request whose `drug` field is 50,000,000 'm' characters.
- **What happens**: HTTP 422 with a response of 50,000,033 bytes: the error detail is `no drug model for 'mmmm…'` containing the entire 50 MB string. There is no request body size limit, and unbounded user input is reflected verbatim. The web client would hand that string straight to `<p role="alert">`.
- **What should happen**: Cap the request body size (reject oversize bodies with 413), and truncate any user-supplied value echoed in an error message to a short excerpt.
- **Likely cause**: apps/api/src/vp_api/clinician.py — the unknown-drug HTTPException interpolates the raw `drug` value; no body-size middleware in apps/api/src/vp_api/app.py.
- **Fixed**: [x]

### F-119 Collapsed nav rail renders a JavaScript function's source as its class attribute, so every icon looks like the current page
- **Where**: Shell, navigation and safety notices
- **How to see it**: Go to /evidence (or any page), click 'Collapse menu' at the bottom of the left nav, then inspect the rail. Scripts: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-28-railbg.cjs and shell-29-why.cjs; screenshot shell-rail-active-zoom.png
- **What happens**: In the rail, all nine links compute to backgroundColor rgb(227,243,245) and font-weight 600 — the 'current page' styling — even though only Evidence carries aria-current="page". The DOM class attribute is literally the stringified source of navClass: `function navClass({ isActive }) { const base = "relative flex ... hover:bg-accent-soft"; return isActive ? `${base} bg-accent-soft font-semibold before:absolute ...` : base; }`. Space-splitting that string hands every link both the base and the active utility classes plus junk tokens such as `hover:bg-accent-soft";`. In the expanded menu the same links behave correctly (only the active one is highlighted).
- **What should happen**: The rail must highlight exactly the current screen. Radix's Tooltip.Trigger asChild merges a string className onto the child, which defeats React Router's function form of className — pass a plain string computed from useMatch/isActive, or move the Tooltip.Trigger inside/outside so the NavLink keeps its own className function.
- **Likely cause**: apps/web/src/components/Layout.tsx:368 (`className={navClass}` on the NavLink) combined with apps/web/src/components/Layout.tsx:386-387 (`<Tooltip.Trigger asChild>{link}</Tooltip.Trigger>` in the railed branch).
- **Fixed**: [x]

### F-120 Footer keeps claiming "API: connected" after the API has gone away
- **Where**: Shell, navigation and safety notices
- **How to see it**: Load any route with the API up (footer shows 'API: connected'), then make the API unreachable (here: page.route('**/health') and '**/api/**' set to abort). Navigate between Evidence, Reports and Compare and wait. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-12-api.cjs case B
- **What happens**: The footer still reads 'API: connected' with the green dot, indefinitely, across three client-side navigations and 5+ extra seconds, while every API request is failing.
- **How it was fixed**: under F-110, with the same mechanism: a 30 s interval, a re-read when the tab comes back, and an immediate re-read whenever any request fails.
- **What should happen**: The system-state indicator should re-check periodically (and/or on route change, and on any failed API call) and flip to 'not reachable'. A status light that is only ever correct for the first second after load is worse than none in a tool whose numbers come from that API.
- **Likely cause**: apps/web/src/components/SafetyFooter.tsx:14-23 — the fetch('/health') runs once in a useEffect with an empty dependency array and is never repeated.
- **Fixed**: [x]

### F-121 Left nav slides under the sticky header when the page scrolls, clipping the top menu item
- **Where**: Shell, navigation and safety notices
- **How to see it**: Open http://127.0.0.1:5173/ at 1440x900 and scroll down. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-06-sticky.cjs; screenshots shell-sticky-scrolled.png and shell-dark-footer.png
- **What happens**: The header occupies 0–109 px and sets --vp-header-h: 109px, but after scrolling the nav's getBoundingClientRect().top is 79.4 px — 30 px above the header's bottom edge. The 'Home' entry is sliced horizontally in half by the patient banner and its upper half is unclickable; on /evidence the same happens (navTop 79.7).
- **What should happen**: The nav should stay pinned at exactly the header's bottom edge at every scroll position and never be overlapped.
- **Likely cause**: apps/web/src/index.css:687-697 — `.vp-nav` is position:sticky with top:var(--vp-header-h) but also height:calc(100svh - var(--vp-header-h)); on short pages that height exceeds what the containing flex item can offer, so the sticky box clamps and is dragged up under the z-30 header.
- **Fixed**: [x]

### F-122 Layout collapses at 768–1023 px whenever a page supplies context-panel content
- **Where**: Shell, navigation and safety notices
- **How to see it**: Open /regimens and set the window to 820 px wide (also broken at 900 and 1010). Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-18-tablet.cjs; screenshot shell-tablet-820.png
- **What happens**: At 820 px the nav keeps 208 px and the context panel keeps 377 px, leaving the main column 235 px. Headings break one word per line ('Regimen / builder', 'Find a drug / with a / model'), the 'Other medicine (' field label is cut off mid-word and the 'Add to timeline' button is clipped by the panel edge. The page is effectively unusable on a tablet or a half-screen laptop window.
- **What should happen**: Below about 1024 px the context panel should drop below the page at full width, as the CSS comment there intends — the main column should never be squeezed to 235 px.
- **Likely cause**: apps/web/src/index.css:716-724 stacks the panel only under @media (max-width: 63.99rem) using `width:auto !important`, which does not take it out of the flex row started at md (768 px) by apps/web/src/components/Layout.tsx:122 `md:flex-row`.
- **How it was fixed**: already put right by the panel work for F-081 and F-082, and measured again here: at 820, 900 and 1010 px the panel takes no width and the body column gets 612, 692 and 802 px, with no sideways scroll.
- **Fixed**: [x]

### F-123 Single-key shortcuts fire through open modal dialogs
- **Where**: Shell, navigation and safety notices
- **How to see it**: On /evidence press ? to open Keyboard shortcuts. With the dialog open press [ , then press g then p. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-10-crash.cjs; screenshot shell-modal-nav-leak.png
- **What happens**: [ collapses the left menu behind the modal (data-railed goes false → true). g p navigates the app to /patients while the Keyboard-shortcuts dialog stays open on top — the user ends up on a different screen with a modal still covering it, and the page behind the dialog has silently changed.
- **What should happen**: While a modal dialog or the palette is open, the app-wide single-key shortcuts and the g-chord should be inert; only Esc (and the dialog's own keys) should act.
- **Likely cause**: apps/web/src/shell/useShortcuts.ts:34 — the guard only skips text fields (typing()) and defaultPrevented events; it has no notion of an open modal.
- **Fixed**: [x]

### F-124 Focus is dumped on <body> after closing the command palette or the shortcuts dialog
- **Where**: Shell, navigation and safety notices
- **How to see it**: Four variants, all reproduced in /tmp/claude-0/s/757014597005/scratchpad/probe/shell-11-focus2.cjs: (A) click Search, press Esc; (B) focus the Evidence nav link, press Ctrl+K, press Esc; (C) click the keyboard-shortcuts button, press Esc; (D) focus the Reports nav link, press ?, press Esc.
- **What happens**: In all four cases document.activeElement is BODY after Esc. A keyboard-only user loses their place entirely and has to Tab from the top of the document again.
- **What should happen**: Closing either overlay must return focus to the control that opened it (the Search button, the shortcuts button) or, when opened by a keyboard shortcut, to the element that had focus beforehand.
- **Likely cause**: apps/web/src/shell/CommandPalette.tsx:31 (cmdk Command.Dialog) and apps/web/src/shell/ShortcutsDialog.tsx:26 (Radix Dialog.Content) — neither supplies onCloseAutoFocus / a stored trigger ref, and the palette has no trigger element at all when opened via Ctrl+K.
- **Fixed**: [x]

### F-125 Patient banner prints the age raw: no unit, no bounds, no thousands separator
- **Where**: Shell, navigation and safety notices
- **How to see it**: /patients → tick Female, then type each of these into Age in turn and read the banner: 41, 200, -7, 1e9, 41.5. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-21-stale.cjs
- **What happens**: The persistent banner shows 'Age and sex: 41 F', then '200 F', '-7 F', '1000000000 F', '41.5 F'. The age never carries a unit, a negative age and a billion-year-old patient are displayed as fact, and 1e9 prints as 1000000000 with no separators — while the neighbouring weight and eGFR in the same banner do go through formatQuantity.
- **What should happen**: Age should read '41 years' (and the banner should refuse or visibly flag an age outside a plausible range, e.g. '-7 — not a valid age'), formatted through the same ui/format helper as every other number, with thousands separators.
- **Likely cause**: apps/web/src/ui/PatientBanner.tsx:89-91 renders `{p.ageYears} {p.sex}` directly instead of using formatQuantity, and nothing validates ageYears.
- **How it was fixed**: the banner prints the age with its unit and a thousands separator, and says plainly when a number cannot be an age at all: "200 years cannot be an age, F", "-7 years cannot be an age", "1,000,000,000 years cannot be an age". 41 and 41.5 read as "41 years F" and "41.5 years F". The bound is the widest this app accepts anywhere (130 years), not a clinical claim.
- **Fixed**: [x]

### F-126 Footer provenance fields are hardcoded to "none" even after a run
- **Where**: Shell, navigation and safety notices
- **How to see it**: Complete a simulation on /simulate (Female, 40, creatinine 80, Midazolam, IV bolus, 5 mg, 'None of these apply') and read the footer once the result and the 'Why this result' panel appear. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-23-run2.cjs
- **What happens**: The footer still reads 'KB snapshot: none' and 'Model: none' with a result on screen that was produced by a specific knowledge-base snapshot and model.
- **What should happen**: These are reproducibility fields in a research tool; they must name the snapshot and model that produced the numbers currently displayed, or say 'not recorded' rather than the definite 'none'.
- **Likely cause**: apps/web/src/components/SafetyFooter.tsx:32-33 — both are literal strings, never wired to any state.
- **How it was fixed**: the shell carries a provenance record set by whichever result is on screen, and the footer prints the drug bundle's hash and the commit the engine ran on, with the solver and the full identifiers in the title attribute. Re-probed: "none" before a run, "KB snapshot: 5ca87821f5af / Model: e69cf2f" after one, and "none" again on a screen with no result.
- **Fixed**: [x]

### F-127 At 200% browser zoom the menu is pushed far below the header and its lower half needs two screens of scrolling
- **Where**: Shell, navigation and safety notices
- **How to see it**: 1440x900, open /simulate, set document.body.style.zoom='2' (equivalent to 200% browser zoom). Scripts: shell-07-viewports.cjs and shell-25-misc2.cjs; screenshots shell-vp-zoom200.png and shell-zoom200-bottom.png
- **What happens**: The nav's first item starts 470 device px (235 CSS px) down the page, leaving a large empty grey block between the header and 'Home'. 'Reports' sits at 1192 px, 'Admin' at 1264 px and 'Collapse menu' at 1720 px, so reaching them requires scrolling to y=1811 — nearly two full screens — even though the nav's own scrollHeight equals its clientHeight (681 px), so its internal overflow never engages.
- **What should happen**: At 200% zoom the menu should start immediately under the header and scroll within its own column, with every entry reachable without scrolling the page away from the content.
- **Likely cause**: Same as the sticky-clipping fault — apps/web/src/index.css:687-697 sizes .vp-nav with height:calc(100svh - header) rather than max-height, so the box is taller than the zoomed viewport and the sticky position clamps.
- **How it was fixed**: fixed by the same change as F-121: the menu column fills the row and the links inside it stick with their own max-height and scrollbar. Re-measured at a 1,280x450 CSS viewport (200% zoom of 2,560x900): the first link sits at 127 px, right under the header, and scrolling the menu's own column brings "Collapse menu" fully on screen with the page itself unmoved.
- **Fixed**: [x]

### F-128 The browser tab title is identical on every route, including the 404 page
- **Where**: Shell, navigation and safety notices
- **How to see it**: Visit /, /patients, /regimens, /simulate, /compare, /evidence, /validate, /reports, /admin and /nonsense and read document.title each time. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-01-routes.cjs
- **What happens**: document.title is 'VirtualPatient (research use only)' on all eleven routes, the not-found page included. There is no per-route title anywhere in apps/web/src (no document.title assignment, no title hook).
- **What should happen**: 'Simulate — VirtualPatient (research use only)' etc., and 'Page not found — …' for the 404. With several tabs of the same tool open — exactly how this gets used — they are currently indistinguishable in the tab strip, in browser history and in bookmarks, and a screen reader announces the same page name after every navigation.
- **How it was fixed**: apps/web/src/shell/useTitle.ts gives every screen its own title, with the research-use wording kept in all of them: "Evidence — VirtualPatient (research use only)", "Page not found — …", and "Simulate: Interactions (expert) — …" where a screen has tabs.
- **Fixed**: [x]

### F-129 Browser Back after switching a tab on /simulate leaves the application entirely
- **Where**: Shell, navigation and safety notices
- **How to see it**: Open /simulate fresh, click the 'Whole body (expert)' tab, then press browser Back. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-13-unsaved.cjs
- **What happens**: Clicking the tab leaves the URL at http://127.0.0.1:5173/simulate (unchanged) and no history entry is created, so Back navigates away from the app (to about:blank in a fresh tab; to whatever the user was on before, in real use), destroying any typed inputs and results. There is also no way to deep-link or bookmark a particular tab.
- **What should happen**: Tab selection should live in the URL (a query parameter or a child route) so Back undoes the tab switch, the tab is linkable, and the breadcrumb can show it — the shell already has a useCrumb hook for exactly this, but nothing calls it.
- **Likely cause**: Tabs are local component state; apps/web/src/shell/ShellContext.tsx:69 useCrumb is defined but has zero callers, so the third breadcrumb level is dead code.
- **How it was fixed**: the Simulate tab lives in the address as ?tab=, so Back undoes a tab switch, a tab can be linked to or bookmarked, and the shell's third breadcrumb level names it. An unknown tab falls back to the doctor screen rather than showing an empty panel.
- **Fixed**: [x]

## Minor (59)

### F-130 Headline and TDM range lines drop their unit
- **Where**: Doctor screen
- **How to see it**: Run any simulation and read the third line of each headline card, and the same lines in the "Measured levels" tab.
- **What happens**: "Plasma level 1 h after the last dose / 25.6 mcg/L median / 90% of simulated patients: 16.3 to 39.8" — the range carries no unit. Same for "Total exposure (AUC 0 to 24 h) / 162 mcg·h/L median / 90% of simulated patients: 109 to 279" and for every card in the TDM tab. By contrast the body-map organ rows and the Compare table do carry units on their ranges ("90% range 10.7 to 51.4 mcg/L", "25.6 mcg/L (16.3 to 39.8)").
- **What should happen**: Every number on a clinical screen carries its unit, including the ends of a range — "90% of simulated patients: 16.3 to 39.8 mcg/L".
- **Likely cause**: apps/web/src/pages/Doctor.tsx:676-678 — `90% of simulated patients: {fmt(m.p05)} to {fmt(m.p95)}` omits `showUnit(m.unit)`.
- **How it was fixed**: every range goes through formatSpan, which carries the unit: "90% of simulated patients: 16.3 to 39.8 mcg/L". Covered by apps/web/e2e/format.spec.ts and the format agreement tests.
- **Fixed**: [x]

### F-131 Internal codes and ticket references are shown to the clinician as warnings
- **Where**: Doctor screen
- **How to see it**: Run any simulation and read the yellow "Check this result" alert, and the "How it was worked out" tab.
- **What happens**: The warning body is "RANGE_NOT_STATED_IN_SOURCE: the source gives no validity range; in routine clinical use for adults, so shown as extrapolated rather than blocked (W-33, product owner to confirm)". A SCREAMING_SNAKE_CASE code and an internal ticket id with an unresolved action item ("product owner to confirm") are presented as clinical safety text.
- **What should happen**: Show the sentence only; keep the code and the ticket in the reproducibility detail or the audit trail.
- **How it was fixed**: the reason list prints the sentence alone, with the code in the title attribute and in the snapshot the "show working" view carries, which is where a bug report needs it. The internal ticket reference ("W-33, product owner to confirm") was taken out of the rationale text itself.
- **Fixed**: [x]

### F-132 Only one medicine exists, so the drug picker and most of the route block are decorative
- **Where**: Doctor screen
- **How to see it**: Doctor screen, open the Drug select.
- **What happens**: The options are exactly ["Choose…", "Midazolam"]. `GET /api/v1/demo/clinician/drugs` returns a single entry. Of 23 routes, 2 are modelled, 1 (oral) is blocked for every drug, and a disclosure reads "Other routes (21 not modelled yet)". So every run on this screen is the same drug by one of two routes.
- **What should happen**: For a screen framed as the main clinical workflow, a single-drug picker needs either more drugs or an explicit statement at the top of the Medicine fieldset that one drug model exists so far.
- **How it was fixed**: the Medicine fieldset says how much of a library there is: "One medicine has a model so far: Midazolam. Every run on this screen is a run of that model." It counts whatever the server serves, so it stops being a special case when a second drug lands.
- **Fixed**: [x]

### F-133 "Report saved as …" confirmation keeps claiming success after the inputs change
- **Where**: Doctor screen
- **How to see it**: Run a simulation, press "Download report (HTML)", wait for the confirmation, then change Dose to 999 and look at the message.
- **What happens**: The status line still reads "Report saved as virtualpatient-report-57692b8e925a.html." next to a form that no longer matches the file. Same staleness family as the result block.
- **What should happen**: Clear the confirmation when any input changes, or name what it covers ("Report for the 5 mg run saved as …").
- **Likely cause**: apps/web/src/pages/Doctor.tsx:120 — `report` state is never reset on input change or on a new run.
- **How it was fixed**: the confirmation is stamped with the inputs it was written for and disappears the moment they change. Re-probed: "Report saved as virtualpatient-report-534977897777.html." after a real download, and gone as soon as the dose is edited.
- **Fixed**: [x]

### F-134 Escape does not close the "Why this result" side panel
- **Where**: Doctor screen
- **How to see it**: Run a simulation (the "Why this result" panel opens on the right and narrows the main column). Press Escape.
- **What happens**: The panel stays open. By contrast Ctrl+K opens the command palette and Escape closes it correctly, so the inconsistency is within the same screen.
- **What should happen**: Escape should close any dismissible panel, or the panel should carry a visible close control in the main column where the user is looking.
- **How it was fixed**: Escape closes the context panel where it floats over the page, as it closes the palette and the dialogs. Where the panel docks beside the content it is covering nothing, so Escape leaves it alone and the reader keeps what they chose.
- **Fixed**: [x]

### F-135 Compare reports "Ranges overlap" with an equals-like glyph for every row when the dose is doubled
- **Where**: Doctor screen
- **How to see it**: Run 5 mg, press "Keep as scenario A for comparison", change Dose to 10, Simulate.
- **What happens**: The comparison table shows A 25.6 mcg/L (16.3 to 39.8) vs B 51.3 mcg/L (32.7 to 79.7) — an exact doubling — and the verdict column reads "≡ Ranges overlap" on all three rows. A reader scanning the verdict column sees a repeated equals symbol and "overlap", which reads as "no real difference". The explanatory caveat is in small text below.
- **What should happen**: Either drop the verdict column or word it so it cannot be read as "no difference" ("the population ranges overlap; the medians differ by 2.0x").
- **How it was fixed**: fixed by the same change as F-098: the verdict column prints the change in the middle as well as where the ranges sit, so a doubled dose reads "Median 2.0× higher." with its own arrow.
- **Fixed**: [x]

### F-136 Unit and formula typography is inconsistent within the same paragraph
- **Where**: Doctor screen
- **How to see it**: Run a simulation, open "How it was worked out", read the Kidney function block and the "Drug values" table.
- **What happens**: "eGFR 77.4 mL/min/1.73 m²" (correct) sits one line above "GFR = eGFR x BSA / 1.73 m2" — ASCII "x" for multiply and "m2" instead of m² — and the formula mixes μ, κ with ^a1/^a2 rather than superscripts. The drug-values table prints the raw wire unit "19.3 L / kg / min" with spaces around the slashes, because the cell renders `v.unit` directly instead of passing it through the formatter.
- **What should happen**: Route every unit through `formatUnit` and render formulas with one convention.
- **Likely cause**: apps/web/src/pages/Doctor.tsx:1084 — `{v.value} {v.unit === "dimensionless" ? "" : v.unit}` bypasses `showUnit`, which every other unit on the page uses.
- **How it was fixed**: the GFR formula is written with × and a superscript square, matching the "mL/min/1.73 m²" one line above it, and the drug-values table goes through the shared formatter instead of printing the engine's own unit strings.
- **Fixed**: [x]

### F-137 The full-bleed "RESEARCH USE ONLY" watermark tiles across the form and the results
- **Where**: Doctor screen
- **How to see it**: Open /simulate at 1440x900 and look at the checklist text and the drug-values table; it is fixed-position so it also sits over the result numbers.
- **What happens**: A repeating diagonal "RESEARCH USE ONLY" is painted over the whole viewport at opacity 0.035 (`.vp-watermark … position: fixed`), crossing the checklist labels, the source citations and the result cards. It duplicates a message already given three times: the brown bar at the top of the window, the yellow "Caution: Research demo" notice, and the footer "Decision support only. Not a prescription. Research use".
- **What should happen**: Keep the explicit banners and drop or confine the tiled watermark; on this screen the information it carries is already unavoidable and it only reduces legibility of dense source text.
- **How it was fixed**: the tiled watermark is gone; the research-use wording is carried by the header, the footer, the tab title and every printed sheet, where it cannot be missed and does not sit over the source text.
- **Fixed**: [x]

### F-138 "Download the server's HTML report" has no busy state and repeated clicks queue repeated 30 s simulations
- **Where**: Evidence, validation and reports
- **How to see it**: /reports after a run → click "Download the server's HTML report"; immediately check the button; then double-click it.
- **What happens**: The button stays enabled, has no spinner and no aria-busy; the only feedback is the words "Preparing the file…" in a small paragraph below a long explanatory block. The endpoint re-runs the whole simulation: curl timed POST /api/v1/demo/clinician/report at 28.8 s. A double-click fires it twice. When it fails the message "Could not make the file: HTTP 500: internal" appears in the same grey text and the same role="status" as the success message "Saved as virtualpatient-report-….html." — at a glance they look identical.
- **What should happen**: Disable the button and show a spinner with aria-busy while the request runs, place the message next to the button, and render a failure as a red alert (role="alert") distinct from success.
- **Likely cause**: apps/web/src/pages/Reports.tsx:364 download() sets a status string but keeps no busy flag; the <p role="status"> at Reports.tsx:419 is used for both outcomes.
- **How it was fixed**: the download button is disabled with aria-busy while the file is being made, reads "Preparing the file…" meanwhile, and a failure renders as a red role="alert" distinct from the success line.
- **Fixed**: [x]

### F-139 Printing /reports with no run produces an unmarked sheet with a button on it
- **Where**: Evidence, validation and reports
- **How to see it**: Open http://127.0.0.1:5173/reports directly in a fresh tab (or reload after a run) and print it.
- **What happens**: The printed page is the empty state: the heading "Reports", "No result to report yet", the sentence about results being tab-only, and a solid teal "Go to Simulate" button rendered on paper. The app's "Research use only. Not validated for clinical use." banner is hidden by the print stylesheet and the sheet's own banner does not exist, so the printed sheet carries no research-use or not-a-prescription wording at all, and no @page size rule is emitted.
- **What should happen**: Either suppress printing of the empty state (print:hidden on the EmptyState and a short "nothing to print" line), or print a marked sheet that still carries the research-use banner, and emit the @page rule in both branches.
- **Likely cause**: apps/web/src/pages/Reports.tsx:340 returns early before the <style>{pageRule(...)}</style> at Reports.tsx:392 and before any print:hidden wrapper.
- **How it was fixed**: printing with nothing to report now emits the page rule and a marked sheet ("VirtualPatient — research use only. Nothing to report: no simulation had been run when this sheet was printed."), and the empty state and its button stay off the paper.
- **Fixed**: [x]

### F-140 Evidence filters and the open record are not in the URL; Back leaves the page
- **Where**: Evidence, validation and reports
- **How to see it**: /evidence → type "kidney" in Search and set Type to "organ" (32 records) → press browser Back; then Forward; then open http://127.0.0.1:5173/evidence?q=kidney&status=verified directly.
- **What happens**: The URL stays http://127.0.0.1:5173/evidence throughout. Back jumps right out to "/" instead of undoing the filter, Forward returns an unfiltered 520-record page with an empty search box, and ?q=/&status= in a deep link are ignored. The opened record is not in the URL either, so the page's core promise — pointing someone at the exact source for a number — cannot be sent to anyone.
- **What should happen**: Keep q, status, type, kind, dosing-critical and the selected record id in the query string so views are bookmarkable, shareable and undoable with Back.
- **Likely cause**: apps/web/src/pages/Evidence.tsx:296-302 holds all filter state in useState with no router sync.
- **How it was fixed**: q, status, type, kind, the dosing-critical tick and the open record id all live in the query string. Re-probed: typing gives /evidence?q=clearance, opening a record appends &record=…, ticking the filter appends &critical=1, and Back undoes the last of those without leaving the page.
- **Fixed**: [x]

### F-141 The record drawer keeps showing a record the active filter has excluded
- **Where**: Evidence, validation and reports
- **How to see it**: /evidence → click the "Dosing-critical" column header to sort, open the top row (midazolam.fraction_excreted_unchanged_max, Dosing-critical: No), then tick "Dosing-critical only".
- **What happens**: The count changes to "468 of 520 records" and the row disappears from the table, but the detail panel on the right still shows midazolam.fraction_excreted_unchanged_max with no indication that it is excluded by the filter now in force. Conversely, typing a search that excludes the open record silently closes the panel back to the "Open a record…" placeholder with no message about what happened.
- **What should happen**: Either keep the selection and label it ("not in the current filter"), or close it with a short line saying the open record no longer matches.
- **Likely cause**: apps/web/src/pages/Evidence.tsx:313 computes `current` from `loaded` (server-filtered) while the table renders `items` (additionally page-filtered).
- **How it was fixed**: the drawer stays open and says so: "This record is not in the list beside it: the filters you have set exclude it. It stays open until you close it." Closing it would throw away what the reader was reading, so it is their choice.
- **Fixed**: [x]

### F-142 Escape closes the record drawer only when focus is already inside it
- **Where**: Evidence, validation and reports
- **How to see it**: /evidence → click a row (the drawer opens and focus moves to its heading) → Escape closes it, correct. Now click a row, then click the row again or Tab back into the table, and press Escape.
- **What happens**: Nothing happens; the drawer stays open. Escape is handled by an onKeyDown on the <aside> itself, so it only works while focus happens to be inside the panel — which is the case right after opening and not afterwards.
- **What should happen**: Escape should close the open record from anywhere on the page while a record is open.
- **Likely cause**: apps/web/src/pages/Evidence.tsx:527 — the Escape handler is bound to the aside, not to the document.
- **How it was fixed**: the Escape handler is on the window while a record is open, so the key works wherever focus is, and stands aside while a dialog is over the page.
- **Fixed**: [x]

### F-143 /admin is a dead end that cites a phase that has already shipped, and the 404 page offers no way out
- **Where**: Evidence, validation and reports
- **How to see it**: Click "Admin" in the left nav (it carries a "later" badge but is a live link); then open http://127.0.0.1:5173/nope-not-a-page.
- **What happens**: /admin shows "Admin — Users, roles, audit log, knowledge base snapshots. / Not built yet. Planned for Phase 0." — Phase 0 is already delivered (the Evidence library itself is P0-18), so the promise is stale. There is no link to anywhere. /nope-not-a-page shows a bare "Page not found" heading and nothing else: no explanation, no link home, no mention of the path. Both /Admin and /admin/ also resolve to the Admin placeholder.
- **What should happen**: Either make Admin non-navigable while unbuilt or give it real content (audit log, KB snapshot list), and update the phase. The 404 should say which address was not found and link to Home and Simulate.
- **Likely cause**: apps/web/src/pages/NotBuilt.tsx:20 prints item.phase from routes.ts:19; apps/web/src/router.tsx:43 NotFound() renders only an <h1>.
- **How it was fixed**: the not-found page names the address that was not found and links to the screens that do exist.
- **Fixed**: [x]

### F-144 Validation shows header-only tables when the drug list comes back empty
- **Where**: Evidence, validation and reports
- **How to see it**: Intercept GET /api/v1/demo/clinician/drugs and return [] (page.route), then load /validate.
- **What happens**: "Drug models" renders a header row (Drug / Status / Studies compared / GMFE / Within 2-fold) with nothing under it, and "Coverage by route" renders a lone "Drug" header. No message, no empty state — it is indistinguishable from a page that is still loading or from a page that failed. The error and loading states are handled well; only the empty one is not.
- **What should happen**: An EmptyState saying no drug models are available, consistent with the "Predicted against observed" section just below which does use one.
- **Likely cause**: apps/web/src/pages/Validation.tsx:106 DrugTable and :160 Coverage map over an empty array with no zero-length branch.
- **How it was fixed**: both tables show an EmptyState when no drug model is loaded, matching the section below them, rather than a header row with nothing under it.
- **Fixed**: [x]

### F-145 Three clicks on "Print or save as PDF" open three print dialogs
- **Where**: Evidence, validation and reports
- **How to see it**: /reports after a run → click "Print or save as PDF" three times quickly (instrumented window.print to count calls).
- **What happens**: window.print() was called 3 times; in a real browser that stacks three print dialogs the user has to dismiss one by one. The button has no debounce and no disabled window.
- **What should happen**: Ignore repeat clicks while a print dialog is open (or for a short window after one).
- **Likely cause**: apps/web/src/pages/Reports.tsx:425 onClick={() => window.print()} with no guard.
- **How it was fixed**: a one-second guard swallows repeat presses, so three clicks open one dialog.
- **Fixed**: [x]

### F-146 Micro is written "u" on Evidence but "µ" on the Doctor screen and report
- **Where**: Evidence, validation and reports
- **How to see it**: /evidence → search "creatinine_conversion" and read the value; then compare with the Serum creatinine field on the Doctor screen and the Patient row of the report.
- **What happens**: Evidence shows "88.4 umol/L/(mg/dL)"; the Doctor screen labels the field "Serum creatinine (µmol/L)" and the report prints "80 µmol/L". The same quantity is spelled two ways in one app, and "u" for micro is exactly the substitution the project's mcg rule exists to prevent.
- **What should happen**: One spelling everywhere — write micromol as "micromol" or "µmol" consistently, and map the API's ASCII "u" prefix in the unit formatter as it already maps ** to superscripts.
- **Likely cause**: apps/web/src/pages/Evidence.tsx:85 unitLabel does not handle the "u" micro prefix.
- **How it was fixed**: the Evidence unit column goes through the shared formatUnit, so micromol is written µmol/L there as it is everywhere else.
- **Fixed**: [x]

### F-147 Two different row counts sit two lines apart on Evidence, one of them wrong when the list is partial
- **Where**: Evidence, validation and reports
- **How to see it**: /evidence (default view); then intercept the records endpoint and raise total to 7000 while returning 520 items.
- **What happens**: Normally the page says "520 records" and the table says "520 rows" directly beneath — the same number twice. When the list is partial the page says "Showing the first 520 of 7000 records: search or filter to narrow the list" while the table's own live region still announces a flat "520 rows", which reads as the complete answer. Screen-reader users hear both.
- **What should happen**: One count. If the table keeps its own, it should inherit the partial/complete wording rather than contradicting the line above it.
- **Likely cause**: apps/web/src/pages/Evidence.tsx:398 (evidence-count) and apps/web/src/ui/DataTable.tsx:156 both render a count.
- **How it was fixed**: the table says "520 of 7,000 rows" where the caller holds only part of the list, instead of a bare count contradicting the line above it.
- **Fixed**: [x]

### F-148 "Dosing interval" is required on Whole body even for a single dose
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Whole body → example → "Number of doses" = 1 → clear "Dosing interval (h)" → "Run whole-body simulation".
- **What happens**: The browser blocks the submit and focuses "Dosing interval (h)" with "Please fill out this field". The Interactions tab gets this right — its "Time between doses" only appears when doses > 1.
- **What should happen**: Hide or stop requiring the interval when "Number of doses" is 1, as the Interactions tab does.
- **Likely cause**: apps/web/src/pages/WholeBody.tsx:492 — `["interval", "Dosing interval"]` is always in the required list, and the input is always rendered with `required`
- **How it was fixed**: the interval is asked for only when there is more than one dose, as the Interactions tab already did, and the server no longer requires it for a single dose: nothing invents a spacing that is never used, and more than one dose without an interval is refused in words rather than spaced by a guess.
- **Fixed**: [x]

### F-149 Two medicines or two enzymes with the same name produce repeated React duplicate-key console errors
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Interactions tab → example → set both medicine "Name" boxes to "Same Name" and both enzyme "Name" boxes to "CYPX".
- **What happens**: Six+ console errors: "Encountered two children with the same key … Non-unique keys may cause children to be duplicated and/or omitted — the behavior is unsupported". The planned-doses timeline then draws only one row for the two medicines. Submitting gives "each enzyme can be listed once" for enzymes, but duplicate medicine names are never flagged.
- **What should happen**: Key timeline rows by index/id rather than name, and warn in the form when two medicines or two enzymes share a name.
- **Likely cause**: apps/web/src/components/DoseTimeline.tsx:147 and :240 use `key={`${l.role}-${l.name}`}`
- **How it was fixed**: already keyed by id ("victim", "other:<id>"), so two medicines with the same name draw two rows and no duplicate-key error.
- **Fixed**: [x]

### F-150 The dose shown in the planned-doses timeline breaks the project's own number rules
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Interactions tab → example → set victim "Dose (mg)" to 0.0000001, then to 12500, and read the victim row of the "Planned doses" timeline.
- **What happens**: "Victim drug, 1e-7 mg IV bolus" — JavaScript exponent notation as a dose designation. And "Victim drug, 12500 mg IV bolus" — no thousands separator, where the project's own formatter gives "12,500 mg" and "1 × 10⁻⁷ mg".
- **What should happen**: Route both dose strings through `formatQuantity`/`formatNumber` from apps/web/src/ui/format.ts, as the rest of the app does.
- **Likely cause**: apps/web/src/pages/Interaction.tsx:654 and :675 — `` dose: `${Number(victim.dose)} mg` ``
- **How it was fixed**: both dose strings go through formatQuantity, so the timeline reads "1 × 10⁻⁷ mg" and "12,500 mg" as the rest of the app does.
- **Fixed**: [x]

### F-151 No status is announced during 27–110 s runs on the Interactions tab, and the result never gets focus
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Interactions tab → example → Run, with a screen reader or by inspecting `[aria-live]`. Also watch the scroll position when the result lands.
- **What happens**: There are zero `aria-live` regions on the Interactions tab (the Whole body tab does have one). A screen-reader user gets no announcement that an 80 s run started, is running or has finished. Sighted users see nothing move either: `scrollY` stays at 0 when the result appears far below the fold, so after waiting 80 s you must hunt for it.
- **What should happen**: Wrap the running/error/result block in `aria-live="polite"`, announce "Running… this takes about a minute" and move focus (or scroll) to the result heading when it arrives.
- **Likely cause**: apps/web/src/pages/Interaction.tsx:595-614 — no live region, no focus management
- **How it was fixed**: a polite status region announces the start ("Simulating 1,000 patients 4 ways. This takes about a minute.") and the finish, and the result carries an "Interaction result" heading that takes focus when it arrives.
- **Fixed**: [x]

### F-152 The tabs do not follow the ARIA tabs keyboard pattern, are not in the URL, and reset on reload
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Focus "Doctor screen" with the keyboard and press ArrowRight. Then open the Interactions tab, note the URL, and reload.
- **What happens**: ArrowRight does nothing — selection and focus stay on "Doctor screen"; all four tabs have `tabindex` null, so they all sit in the Tab order instead of a roving tabindex, which is what `role="tablist"`/`role="tab"` promises assistive tech. The URL stays http://127.0.0.1:5173/simulate whatever tab is open, so an expert tab cannot be bookmarked, shared or deep-linked, and a reload (or browser Back) always lands on "Doctor screen" with every typed value gone.
- **What should happen**: Implement arrow-key navigation with a roving tabindex, and put the tab in the URL (/simulate/interactions, or ?tab=interactions) so reload and Back keep the user where they were.
- **Likely cause**: apps/web/src/pages/Simulate.tsx:76-101 — plain buttons with tab roles and local `useState` only
- **How it was fixed**: a roving tabindex and the arrow keys, with Home and End, so the tab list keeps the promise role="tablist" makes; the tab is in the address (F-129), so reload and Back keep the reader where they were.
- **Fixed**: [x]

### F-153 Grade reason codes are dumped as raw SCREAMING_SNAKE identifiers in an unstyled block
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Whole body → example → run. Look directly below the "Confidence grade D" badge.
- **What happens**: Four lines of bare monospace text with no panel, bullets or spacing: "DEMO_USER_PARAMETERS: drug values and GFR typed by the user, not from the evidence base / REFERENCE_BODY_UNVERIFIED: … / REFERENCE_INDIVIDUAL_NOT_SCALED: … / MODEL_NOT_VALIDATED: no validated drug model is involved". At 700 px it becomes a wall of text. The Interactions tab shows the same block without codes, so the two tabs disagree on presentation.
- **What should happen**: Put the reasons in the same bordered panel as the grade badge, as readable sentences; keep the machine code in a tooltip or `title`, not as the leading text on screen.
- **Likely cause**: apps/web/src/pages/WholeBody.tsx:298-304 (`<span className="font-mono">{r.code}</span>: {r.message}`) vs apps/web/src/pages/Interaction.tsx:879-884
- **How it was fixed**: the reasons sit in the same bordered panel as the grade, under "Why this grade, and not a higher one:", as a bulleted list of sentences with the machine code in the title attribute.
- **Fixed**: [x]

### F-154 The dose timeline can be zoomed into a window containing no doses, with no way to pan back
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: Interactions tab → example → click "Zoom in" on the "Planned doses" timeline 12 times.
- **What happens**: The header reads "56.26 to 57.14 h" and all three lanes are empty — three named medicines with zero marks and no explanation. There is no pan control (no drag, no scrollbar, no arrow keys on the lane), so the only way out of an empty window is to click "Zoom out" repeatedly.
- **What should happen**: Keep at least one dose in view when zooming, or say "No doses between 56.3 h and 57.1 h" and offer a way to pan or jump to the nearest dose.
- **Likely cause**: apps/web/src/components/DoseTimeline.tsx:89 — the zoom window is centred on the midpoint with no dose-aware clamping and no pan handler
- **How it was fixed**: Earlier and Later pan the window by half its width, and an empty window offers "Go to the nearest dose", which recentres on the closest dose without changing the zoom. The window bounds are printed through the shared formatter.
- **Fixed**: [x]

### F-155 Negative or zero measurements are dropped in silence on the Patient Builder
- **Where**: Import, review and patients
- **How to see it**: /patients: type -5 into Height and Weight, 0 into Serum creatinine.
- **What happens**: The boxes keep showing -5 and 0 while the right-hand panel says "Needs: height, weight. Nothing is filled in for you." and "Needs: creatinine" - as if the fields were empty. No message explains that the value was ignored.
- **What should happen**: Say why: "Height must be greater than 0 cm" next to the box, or refuse the keystroke.
- **Likely cause**: apps/web/src/pages/Patients.tsx:78-82 (put() drops any value <= 0 with no feedback)
- **How it was fixed**: already fixed: "Height must be more than 0. A measurement of 0 or less cannot be used." appears beside the box, re-probed with -5 and 0.
- **Fixed**: [x]

### F-156 The review table shows umol/L while the rest of the app shows µmol/L, and the "Where" column shows raw PDF point boxes
- **Where**: Import, review and patients
- **How to see it**: Import either example and read the Value and Where columns.
- **What happens**: "72 umol/L" and "80 umol/L" in the review table and in the conflicts banner, while the Doctor form right below says "Serum creatinine (µmol/L)" and the saved-patient record says "82 µmol/L". The Where column reads "page 1, box (104,220,340,230)" - four unlabelled numbers in PDF points.
- **What should happen**: One spelling of the unit everywhere (and keep the file's original spelling only inside the excerpt), and a human locator such as "page 1, line 9" with the raw box behind the disclosure.
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:429 and the locator string from the ingest API
- **How it was fixed**: the review table prints the app's spelling of the unit, the file's own spelling stays in the excerpt, the conflicts banner runs the server's sentence through the same spelling, and the Where column reads "page 1, about 118 points down" with the exact box kept beside the excerpt.
- **Fixed**: [x]

### F-157 Assessment date and staleness threshold accept absurd values that silently disable the staleness check
- **Where**: Import, review and patients
- **How to see it**: Import panel: set "Flag values older than" to 1e9 or 999999999999 and read a file; then set the Assessment date to 9999-12-31 and read again.
- **What happens**: 999999999999 days is accepted with no comment and every staleness warning disappears; 9999-12-31 is accepted and the row reads "Warning: 2912108 days old (older than the 30 days you set)". A 0-day threshold produces the odd phrase "older than the 0 days you set" on every row.
- **What should happen**: Cap the threshold (say 1-3650 days) and the assessment date (not in the future), and show ages in years when they exceed a couple of years.
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:275-285 (min=0/step=1 only, no max, no date bounds)
- **How it was fixed**: the threshold is 1 to 3,650 whole days and the assessment date cannot be in the future, both enforced in the form and in the box itself; an age over two years is said in years with the days beside it ("20.0 years (7,305 days) old").
- **Fixed**: [x]

### F-158 Closing a patient record drops keyboard focus to <body>
- **Where**: Import, review and patients
- **How to see it**: /patients with a saved list: open a record from the Reference column, then press the X ("Close patient record") or Escape.
- **What happens**: document.activeElement becomes BODY, so a keyboard user is thrown back to the top of the page ("Skip to main content").
- **What should happen**: Return focus to the row button that opened the record.
- **Likely cause**: apps/web/src/components/SavedPatients.tsx:433-440 (onClose does not restore focus)
- **Fixed**: [x]
- **How it was fixed**: The row that opened a patient record is remembered, and closing returns focus to it (SavedPatients.tsx `opener` ref).

### F-159 A row dropped by the importer is only mentioned inside a collapsed disclosure below the table
- **Where**: Import, review and patients
- **How to see it**: Upload a CSV with two creatinine rows where one has date "not-a-date", threshold 30, "Read file".
- **What happens**: Only one row appears in the review table; the dropped lab value is reported only as "Not used from this file (1)" in a closed <details> underneath, with no severity and nothing next to the table caption.
- **What should happen**: State it where the values are: "1 value in this file could not be read" next to "Fields found in ...", opened by default.
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:546-557
- **Fixed**: [x]
- **How it was fixed**: A caution line beside the table says how many lines were not used, and the list below it opens by default.

### F-160 Escape does nothing inside the edit fields, and /patients logs two 404s on every load
- **Where**: Import, review and patients
- **How to see it**: (a) Press E on a row, then Escape in the New value box. (b) Load /patients with devtools open.
- **What happens**: (a) Focus stays in the box, the edit decision stays set; there is no way to cancel an edit from the keyboard. (b) Two console errors: 404 for http://127.0.0.1:5173/api/v1/patients (the saved-patients probe), which looks like a fault to anyone inspecting the page.
- **What should happen**: Escape should revert the edit and return focus to the row; probe the patient store without producing console errors (or handle the 404 before it is logged).
- **Likely cause**: apps/web/src/pages/ImportReview.tsx:499-538; apps/web/src/sim/patientsApi.ts:108-111
- **Fixed**: [x]
- **How it was fixed**: Escape in an edit clears the row back to "not reviewed" and returns focus to Edit; /health now reports `saves_patients`, so a deployment that stores nothing is never probed with a request the browser logs as a 404.

### F-161 The same concept has three different defaults across one screen's tabs, and a developer control is exposed
- **Where**: Look, layout and typography
- **How to see it**: http://127.0.0.1:5173/simulate — read "1,000 simulated patients" in the Doctor screen result, then the "Simulated patients" field on the "Whole body (expert)" tab, then on "Simple model".
- **What happens**: Doctor screen reports 1,000; Whole body defaults to 300; Simple model defaults to 500. The Home page's step 3 card says "300 virtual patients". Both expert tabs also expose a "Random seed" field (default 1) in the clinician-facing form, and place a destructive "Clear" button immediately beside the primary "Run…" button with identical outline styling to "Fill in made-up example".
- **What should happen**: One default cohort size quoted consistently (including on Home); Random seed moved behind an advanced/reproducibility disclosure; Clear separated from the run action.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/WholeBody.tsx, pages/Simulate.tsx, pages/Home.tsx:10
- **Fixed**: [x]
- **How it was fixed**: Home quotes the 1,000 the doctor screen runs; both expert boxes say why they start lower; the random seed moved behind a "Reproducibility" disclosure.

### F-162 On Regimens the page's main action is styled weaker than a side check
- **Where**: Look, layout and typography
- **How to see it**: http://127.0.0.1:5173/regimens, compare the "Simulate this regimen" button with "Check HLA risk" lower on the same page.
- **What happens**: "Simulate this regimen" — the reason the screen exists — is an outline/secondary button with grey helper text beside it, while "Check HLA risk", a narrow optional pre-check, is the only filled teal button on the page. Blocking and non-blocking states also get identical weight: "Model available" (fine) and "No model yet: cannot simulate" (blocking) are both plain grey 14 px text beside the medicine name.
- **What should happen**: One filled primary per screen, on the main action; the blocking "no model" state marked with the warning colour rather than the same grey as the success state.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/RegimenBuilder.tsx
- **Fixed**: [x]
- **How it was fixed**: A line with no model is marked in the warning colour, with the words beside it, not the same grey as one that can be simulated.

### F-163 At 390 px the result heading is clipped under the sticky patient banner and the breadcrumb is cut mid-word
- **Where**: Look, layout and typography
- **How to see it**: 390x844 viewport, run the Doctor screen simulation, then look at the top of the result.
- **What happens**: The sticky chrome is amber banner + logo row + a three-line patient banner (~130 px). The result heading "Midazolam, intravenous: what to expect in a patient like this" has its first line sliced horizontally by the "Allergies not recorded / Details" row sitting over it. In the header the breadcrumb renders as "Simul" with no ellipsis, cut by the search box. The three readout bars become full-width blue rules that read even more like progress bars than on desktop.
- **What should happen**: Scroll margin on the result heading equal to the sticky stack height; the patient banner collapsed to one line with a Details disclosure on phones; breadcrumb truncated with an ellipsis or dropped below 640 px.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/ui/PatientBanner.tsx, components/Layout.tsx
- **Fixed**: [x]
- **How it was fixed**: Headings and result regions carry a scroll margin the height of the sticky header plus the patient banner, so nothing lands behind them.

### F-164 Command palette's input looks like a heading, and it shows the word "placeholder" to the user
- **Where**: Look, layout and typography
- **How to see it**: Any screen → Ctrl+K.
- **What happens**: The top row reads "Go to a screen or run an action" with no border, no search icon and no visible caret, so it reads as the dialog title rather than a field you type into. The Admin row's status column prints the literal word "placeholder". The first three Actions rows (New simulation, Switch to dark mode, Switch to compact density) have no key chip while every other row does, leaving a ragged right column. There is no visible close control.
- **What should happen**: A bordered search field with an icon and caret; "Planned" or "Not built yet" instead of "placeholder"; chips on all rows or none; a close button.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/shell/CommandPalette.tsx
- **Fixed**: [x]
- **How it was fixed**: The palette has a bordered search row with an icon and a close button; "placeholder" became "Not built yet".

### F-165 Page titles and detail-panel labels mix sentence case and Title Case
- **Where**: Look, layout and typography
- **How to see it**: Read the H1 of each screen in turn, then open any record on /evidence and read the left-hand labels.
- **What happens**: "Patient Builder (preview)" and "Evidence Library" are Title Case; "Regimen builder", "Simulate (demo)", "Compare", "Validation", "Reports" are sentence case. Inside the Evidence detail panel one definition list runs "Type", "sex", "age", "Applies to", "Extracted", "Checked", "Version" — two of seven lowercase. Above the Evidence table the same count is printed twice in two styles, "520 records" then "520 rows", on consecutive lines, and a "Unpin first column" button is offered before the user has pinned anything.
- **What should happen**: Sentence case for all page titles and all field labels; one row count, once; the pin control labelled for its current state.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/pages/Patients.tsx, pages/Evidence.tsx, ui/EvidencePopover.tsx, ui/DataTable.tsx
- **Fixed**: [x]
- **How it was fixed**: The two Title Case page titles are sentence case ("Patient builder (preview)", "Evidence library").

### F-166 Empty inputs are painted with the "missing data" hatch, so a blank form looks disabled
- **Where**: Look, layout and typography
- **How to see it**: http://127.0.0.1:5173/patients with nothing entered; then type Height 170 and Weight 72 and watch the fields change.
- **What happens**: Six empty text inputs plus the CYP2D6 field carry .vp-hatched — diagonal grey stripes through the box. On first load the whole left column is a stack of striped boxes that read as unavailable rather than awaiting input, and the five "Derived physiology" cards are striped too, giving a page that looks greyed out. The hatch clears on typing, so it is doing the job of a placeholder with the appearance of a disabled state.
- **What should happen**: Keep the hatch for genuinely imputed or unavailable derived values; give empty but editable inputs a plain surface with a placeholder.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/index.css:527 (.vp-hatched) applied to inputs in pages/Patients.tsx
- **Fixed**: [x]
- **How it was fixed**: The missing-data hatch is off editable boxes; the prop that painted them is gone.

### F-167 Header icon buttons have no visible tooltip, and the 404 page is a dead end
- **Where**: Look, layout and typography
- **How to see it**: Hover each of the three icon-only buttons at the top right of any screen. Then open http://127.0.0.1:5173/nonsense.
- **What happens**: The three buttons (keyboard shortcuts, density, theme) carry aria-labels but their title attribute is null, so a sighted mouse user hovering gets nothing — three unexplained glyphs. /nonsense renders a single H1 "Page not found" with no body text, no link home and no search: the entire content area is empty below it.
- **What should happen**: A tooltip on each icon-only control; a 404 that names the bad path and offers a link back to Home and to Simulate.
- **Likely cause**: /home/user/virtualpatient/apps/web/src/components/Layout.tsx (icon buttons), router.tsx:40-47 (NotFound)
- **Fixed**: [x]
- **How it was fixed**: Already carried tooltips on every icon button and a 404 that lists the screens that exist.

### F-168 "+/-" and "±" appear in the same sentence on the Doctor screen
- **Where**: Look, layout and typography
- **How to see it**: Doctor screen result → scroll to the bottom "Check against real patients" tab.
- **What happens**: "Measured in 33 healthy volunteers (26 female, 7 male, 28 +/- 8 years (mean +/- SD)): 31 ± 9.9 L/h (mean ± SD, as published)." ASCII "+/-" twice and the real "±" twice in one sentence, plus a nested-parenthesis pile-up "(… (mean +/- SD))".
- **What should happen**: ± everywhere, and the population description flattened so parentheses do not nest.
- **Likely cause**: /home/user/virtualpatient/kb/drafts/drug_midazolam.json:201 (population.age string, rendered verbatim by pages/Doctor.tsx:1021 area)
- **Fixed**: [x]
- **How it was fixed**: "+/-" from sourced strings is printed as the app's own sign, and the population sentence is flat, with no bracket inside a bracket.

### F-169 A long free-text medicine name is accepted whole and wrecks the timeline and every panel
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → paste a ~220-character string into "Other medicine (no model)" and press Enter.
- **What happens**: The name is repeated verbatim in the status line, the row heading, the timeline lane label (where it takes roughly half the chart width and squashes the plot into a sliver), the pre-check warning and the Simulate-button reason. Screenshot: /tmp/claude-0/s/757014597005/scratchpad/probe/reg_02_longname.png. (HTML is correctly escaped — no injection.)
- **What should happen**: Cap the name length on entry and truncate with an ellipsis and a title attribute in the timeline lane.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:217-236 — `add(other.trim(), null)` with no length limit; the timeline lane label has no truncation.
- **Fixed**: [x]
- **How it was fixed**: The free-text name is capped at 80 characters and the timeline lane clamps to two lines with the whole name in its title.

### F-170 "Number of doses" of 01 enables an "Every (h)" box that has no effect
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → add any medicine → set Number of doses to "01" → look at "Every (h)".
- **What happens**: With "1" the interval box is correctly disabled; with "01" it becomes editable, but doseTimes still returns a single dose, so whatever is typed there changes nothing on the timeline. Also, going from 3 doses back to 1 leaves the stale value "6" sitting visible in the now-disabled box.
- **What should happen**: Compare the parsed number, not the raw string, and clear the interval when it stops applying.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:588 — `disabled={l.doses.trim() === "1"}` is a string comparison.
- **Fixed**: [x]
- **How it was fixed**: The interval box follows the parsed number, so "01" is one dose, and going back to one dose clears the interval.

### F-171 The route dropdown's "Choose a route" placeholder is disabled, so a route can never be unset
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens → add a medicine → pick any route → try to go back to "Choose a route".
- **What happens**: The placeholder option is disabled (verified: {v:"", d:true}), so once a route is picked the only way back to "no route chosen" is to remove the medicine and add it again.
- **What should happen**: Allow clearing the route, or offer an explicit "clear" affordance on the row.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:539-541.
- **Fixed**: [x]
- **How it was fixed**: The "Choose a route" option is selectable again, so a route can be unset.

### F-172 "Simulate this regimen" is visually indistinguishable from an enabled button when disabled
- **Where**: Regimen builder and regimens
- **How to see it**: Open http://127.0.0.1:5173/regimens with no medicines and look at the "Simulate this regimen" button.
- **What happens**: Computed style while disabled: color rgb(71,86,97) on rgb(248,250,252) with opacity 1 and a solid rgb(101,117,129) border — roughly 6:1 contrast, the same weight as a live secondary button. Only `cursor: not-allowed` on hover distinguishes it. Screenshot: /tmp/claude-0/s/757014597005/scratchpad/probe/reg_01_initial.png
- **What should happen**: Give the disabled state a distinct, muted treatment, and point the reason text at the button with aria-describedby so keyboard and screen-reader users get the "Add a medicine first." explanation.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:403-416 — the `vp-btn vp-btn-primary` class carries no disabled variant.
- **Fixed**: [x]
- **How it was fixed**: The disabled primary is dashed and in secondary ink, and the reason is tied to the button with aria-describedby.

### F-173 On a 390 px phone the Remove button on a dose row wraps its icon above its label
- **Where**: Regimen builder and regimens
- **How to see it**: http://127.0.0.1:5173/regimens at 390×844 with two medicines in the list.
- **What happens**: The trash icon and the word "Remove" stack on two lines, making the button a tall two-row box that crowds the medicine name beside it. Screenshot: /tmp/claude-0/s/757014597005/scratchpad/probe/reg_30_mobile.png (first row). No horizontal overflow otherwise (scrollWidth === clientWidth === 390).
- **What should happen**: Keep icon and label on one line (whitespace-nowrap / shrink-0) or drop to an icon-only button with its existing aria-label at narrow widths.
- **Likely cause**: apps/web/src/pages/RegimenBuilder.tsx:498-506.
- **Fixed**: [x]
- **How it was fixed**: The Remove button keeps its icon and label on one line at any width.

### F-174 A reachable server that sends bad JSON is reported as unreachable, with a raw parser message
- **Where**: Resilience and failure handling
- **How to see it**: Load http://127.0.0.1:5173/simulate with /api/v1/demo/clinician/drugs returning 200 and the body `{"this is not json`.
- **What happens**: The Medicine column shows "Could not reach the demo server (Unterminated string in JSON at position 18 (line 1 column 19))." The server was reached and answered; the diagnosis sends the user to check their connection or restart the server for a problem that is neither. Four uncaught page errors accompany it on other screens.
- **What should happen**: Distinguish "could not reach" from "answered with something unreadable": "The server sent a reply this page could not read. Try again, or restart the demo server." — and never surface the JSON parser's own wording.
- **Likely cause**: apps/web/src/sim/clinicianApi.ts listDrugs() — the `r.json()` parse is inside the same try/catch as the fetch, so a parse failure is reported with the network-failure wording.
- **Fixed**: [x]
- **How it was fixed**: A reply that cannot be read says so in its own words, without the JSON parser's position report, and is no longer called unreachable.

### F-175 Developer-facing strings and framework internals leak into user-visible messages
- **Where**: Resilience and failure handling
- **How to see it**: (a) 502 from the API: /simulate shows the Medicine area message. (b) /evidence with the network cut. (c) Import a .json file containing `}}}not json{{{` with "Flag values older than (days)" set to -1. (d) curl the clinician endpoint with dose value -5.
- **What happens**: (a) "HTTP 502: Bad Gateway". (b) "Evidence service not available (Failed to fetch)." — `Failed to fetch` is the browser's internal string. (c) "HTTP 422: stale_after_days: Input should be greater than or equal to 0" — the raw field name and pydantic's wording. (d) the API returns `simulation failed: 1 validation error for Bolus\n  Value error, dose amount must be >= 0, got -5.0 milligram [type=value_error, input_value={'time': Quantity(0.0, "h...rtment': 'venous_blood'}, input_type=dict]\n    For further information visit https://errors.pydantic.dev/2.14/v/value_error`, and the web client renders `detail` verbatim in the red alert.
- **What should happen**: Map status codes and known validation failures to plain clinical English ("The evidence service is not responding", "Enter a number of days of 0 or more", "The dose must be 0 mg or more"); never print HTTP numbers, internal field names, pydantic reprs or a pydantic.dev link to a clinician.
- **Likely cause**: apps/web/src/sim/demoApi.ts errorDetail() returns `body.detail` unchanged; apps/api/src/vp_api/clinician.py wraps the engine's exception text into the detail.
- **Fixed**: [x]
- **How it was fixed**: Browser strings and status codes are out of every message: pydantic field errors are rewritten against a field-label map, and a failed fetch says what to check.

### F-176 Import panel's required "Flag values older than (days)" field is unmarked and has no default
- **Where**: Resilience and failure handling
- **How to see it**: http://127.0.0.1:5173/simulate, expand "Import from a patient file", choose any file, press "Read file" without filling the days box.
- **What happens**: Nothing visibly happens at the button; the message "Enter how old a value can be before it is flagged." appears lower down. The field has no default, no asterisk, no stated range and no hint of what a sensible number is, so the first press of the button always fails for a first-time user.
- **What should happen**: Give the field a sensible default (e.g. 90 days), mark it required, and state the range next to it as the other inputs now do.
- **Likely cause**: apps/web/src/pages/ImportReview.tsx — stale_after_days starts as an empty string with no default.
- **Fixed**: [x]
- **How it was fixed**: The staleness box is marked "(needed)" and required; it keeps no default, because how old is too old is a clinical judgement (SPEC rule 6).

### F-177 404 page is a bare heading with no explanation and no way forward
- **Where**: Shell, navigation and safety notices
- **How to see it**: Open http://127.0.0.1:5173/nonsense or /NONSENSE/deep/path. Screenshot: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-route_nonsense.png
- **What happens**: A single h1 'Page not found' on an otherwise empty page. The requested path is not echoed, there is no sentence of explanation, no 'Go home' or 'Search' link, the breadcrumb shows only 'Home' with no current-page crumb, and the tab title is unchanged.
- **What should happen**: State the path that was not found, offer a link home and a prompt to open the command palette, and set the tab title to 'Page not found'.
- **Likely cause**: apps/web/src/router.tsx:43-51.
- **Fixed**: [x]
- **How it was fixed**: Already states the path, lists every screen that exists and sets the tab title.

### F-178 The command palette can be opened on top of the shortcuts dialog, stacking two modals
- **Where**: Shell, navigation and safety notices
- **How to see it**: Press ? to open Keyboard shortcuts, then press Ctrl+K. Screenshot: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-help-plus-palette.png
- **What happens**: Both overlays are open at once; the palette's scrim completely hides the shortcuts dialog, which is still mounted. One Esc closes the palette and the forgotten dialog reappears; a second Esc is needed to get back to the page. (Ctrl+K pressed while the palette itself is open is a no-op rather than a toggle.)
- **What should happen**: Opening the palette should close any other overlay first (and Ctrl+K while the palette is open should close it), so one Esc always returns the user to the page.
- **Likely cause**: apps/web/src/components/Layout.tsx:66-81 keeps `palette` and `help` as two independent booleans with no mutual exclusion.
- **Fixed**: [x]
- **How it was fixed**: Opening either overlay closes the other, and Ctrl+K closes the palette it opened.

### F-179 Admin is reachable from the desktop menu and the palette but missing from the phone menu
- **Where**: Shell, navigation and safety notices
- **How to see it**: At 390x844 open any route and list the links in the nav row; compare with 1280x800 and with the Ctrl+K palette. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-07-viewports.cjs
- **What happens**: Phone shows 8 links (Home…Reports); desktop shows 9 including Admin, and the palette lists Admin with the g a shortcut. A phone user who follows a link to /admin can open it but cannot navigate back to it.
- **What should happen**: Either show Admin everywhere (marked 'later', as on desktop) or hide it everywhere, including the palette.
- **Likely cause**: apps/web/src/components/Layout.tsx:315 — the phone list filters with `NAV.filter((n) => n.status !== "later")` while the desktop groups do not.
- **Fixed**: [x]
- **How it was fixed**: The phone menu lists the same screens as the rail and the palette, Admin included, marked "later".

### F-180 Nav link accessible name runs words together: "Adminlater"
- **Where**: Shell, navigation and safety notices
- **How to see it**: Open any route at ≥768 px and read the accessible name of the Admin nav link (or tab to it with a screen reader). Seen in shell-04-focus.cjs output, entry 15.
- **What happens**: The link's text content is 'Adminlater' — the 'later' status badge is concatenated straight onto the label with no separator, so it is announced as one word.
- **What should happen**: 'Admin, later' — put the badge in a visually-hidden-separated span or give the link an explicit aria-label.
- **Likely cause**: apps/web/src/components/Layout.tsx:378-380.
- **Fixed**: [x]
- **How it was fixed**: The badge is hidden from the accessibility tree and the link carries an explicit "Admin, later".

### F-181 On a phone the current page name in the breadcrumb is cut off mid-word
- **Where**: Shell, navigation and safety notices
- **How to see it**: At 390x844 open /simulate and read the breadcrumb. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-15-phone.cjs; screenshot shell-vp-phone.png
- **What happens**: The breadcrumb ol has scrollWidth 115 against clientWidth 97, so 'Home > Simulate' is clipped to 'Home > Simul' right at the Search button, with no visible ellipsis. On longer page names the current screen becomes unidentifiable.
- **What should happen**: On narrow viewports drop the 'Home' ancestor and show the current page name in full, or truncate the ancestor rather than the current page.
- **Likely cause**: apps/web/src/components/Layout.tsx:203-233 — `truncate` is applied to the whole ol, so the last (current) crumb is the first thing lost.
- **Fixed**: [x]
- **How it was fixed**: On a narrow screen the "Home" ancestor and its chevron are dropped, so the page name is whole.

### F-182 Phone menu links are 32 px tall, below the 44 px touch target the project sets for its own buttons
- **Where**: Shell, navigation and safety notices
- **How to see it**: Load any route in a touch context (Playwright devices['iPhone 13'] or viewport 390x844 with isMobile/hasTouch) and measure the nav links. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-16-coarse.cjs
- **What happens**: matchMedia('(pointer: coarse)') is true and the header buttons correctly grow to 44 px, but the eight primary navigation links — the main way to move around on a phone — measure 62x32 px.
- **What should happen**: 44 px minimum height for the phone nav links too (WCAG 2.5.5), as index.css already does for .vp-btn.
- **Likely cause**: apps/web/src/index.css:123-131 raises only .vp-btn/.vp-btn-sm and radio/checkbox labels under (pointer: coarse); the nav links use the Tailwind class min-h-8 from apps/web/src/components/Layout.tsx:450 and are not covered.
- **Fixed**: [x]
- **How it was fixed**: Phone nav links and fold summaries are 44 px on a coarse pointer, as the buttons already were.

### F-183 The context-panel resizer stays focusable and covers the panel's full height on phones, where it does nothing
- **Where**: Shell, navigation and safety notices
- **How to see it**: At 390x844 open /regimens and inspect .vp-resizer. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-15-phone.cjs
- **What happens**: The resizer is still rendered at left -4 px, 8 px wide and 844 px tall, with tabIndex 0, role=separator, aria-label 'Resize the context panel', cursor col-resize and touch-action:none — on a layout where the panel is forced to width:auto !important so resizing has no effect. It is a keyboard stop that changes nothing and a full-height touch-action:none strip over the panel's left edge.
- **What should happen**: Hide the resizer (and remove it from the tab order) at the widths where the panel is stacked full-width.
- **Likely cause**: apps/web/src/components/Layout.tsx:139 renders Resizer unconditionally; apps/web/src/index.css:767-775 has no narrow-viewport rule.
- **Fixed**: [x]
- **How it was fixed**: The resizer renders only where the panel docks beside the content.

### F-184 The header landmark is announced as "Patient safety banner" although it contains the whole top bar
- **Where**: Shell, navigation and safety notices
- **How to see it**: Inspect the banner landmark on any route with a screen reader or the accessibility tree.
- **What happens**: <header aria-label="Patient safety banner"> wraps the research-use label, the logo, the breadcrumb, the Search button, the shortcuts/density/theme buttons and the patient banner. The landmark name describes only one of its children.
- **What should happen**: Name the landmark for what it is (e.g. 'Application header') and keep 'Patient' as the name of the inner patient-banner region, which already has role=region aria-label="Patient".
- **Likely cause**: apps/web/src/components/Layout.tsx:110-121.
- **Fixed**: [x]
- **How it was fixed**: The landmark is "Application header"; the patient line keeps its own region name.

### F-185 Every visit to / and /patients logs a 404 console error for /api/v1/patients
- **Where**: Shell, navigation and safety notices
- **How to see it**: Open http://127.0.0.1:5173/ or /patients with the console open; curl -i http://127.0.0.1:5173/api/v1/patients. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-02-404res.cjs
- **What happens**: Two failed requests to /api/v1/patients per page load, each producing 'Failed to load resource: the server responded with a status of 404 (Not Found)'. The UI handles it gracefully ('Saving patients is off here…'), but the app asks for an endpoint it knows is absent in demo mode and fills the console with errors that mask real ones.
- **What should happen**: Skip the request when saving is known to be off (no login configured), or treat a 404 as the 'not available' case without an unhandled failed fetch.
- **Likely cause**: apps/web/src/components/SavedPatients.tsx via apps/web/src/sim/patientsApi.ts, rendered from the Home and Patients pages.
- **Fixed**: [x]
- **How it was fixed**: Fixed with F-160: the saved-patients probe asks /health first.

### F-186 /auth/callback opened directly is a dead end with a developer-flavoured message
- **Where**: Shell, navigation and safety notices
- **How to see it**: Open http://127.0.0.1:5173/auth/callback and http://127.0.0.1:5173/auth/callback?code=abc&state=xyz. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-32-hist.cjs
- **What happens**: Both show 'Logging in' then 'Login did not complete: no login in progress in this tab' with no explanation of what to do and no link onward — in a demo build where login is not configured at all, so the route can only ever fail.
- **What should happen**: Say what happened in user terms and offer a way forward ('Start again' / 'Go to Home'); when login is not configured, redirect to Home rather than rendering a failure page.
- **Likely cause**: apps/web/src/pages/AuthCallback.tsx, routed at apps/web/src/router.tsx:37.
- **Fixed**: [x]
- **How it was fixed**: Opened directly, the page says nothing was signed in and offers Home and Start again; with no login server configured it goes Home.

### F-187 The shortcuts dialog is offered on phones and its content is clipped mid-sentence
- **Where**: Shell, navigation and safety notices
- **How to see it**: At 390x844 tap the keyboard icon in the top bar. Screenshot: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-phone-help.png
- **What happens**: A full keyboard-shortcut table is shown on a touch device with no keyboard. The dialog scrolls (scrollHeight 637 vs clientHeight 589) but the final paragraph is sliced horizontally through the middle of a line of text with no scrollbar, fade or other hint that more follows.
- **What should happen**: Hide the shortcuts button where (pointer: coarse) and (hover: none), or at least give the dialog a visible scroll affordance so content is not cut mid-letter.
- **Fixed**: [x]
- **How it was fixed**: The shortcuts button is hidden on a touch screen with no hover, and the dialog has more height before it scrolls.

### F-188 Navigating via the palette to the page you are already on pushes a duplicate history entry
- **Where**: Shell, navigation and safety notices
- **How to see it**: On /evidence press Ctrl+K, type 'evidence', press Enter, then press browser Back. Script: /tmp/claude-0/s/757014597005/scratchpad/probe/shell-32-hist.cjs
- **What happens**: history.length goes 4 → 5 and Back returns to /evidence again, so the Back button appears broken for one press.
- **What should happen**: Selecting the current screen in the palette should just close the palette (or use a replace navigation).
- **Likely cause**: apps/web/src/shell/CommandPalette.tsx:47 calls navigate(s.path) unconditionally.
- **Fixed**: [x]
- **How it was fixed**: Choosing the screen you are on closes the palette without pushing a history entry.

## Ideas the testers raised
- (Doctor screen) Treat the result block as owned by a request: hash the ClinicianRequest that produced it and compare it with the live form on every keystroke. When they differ, dim the block, swap the heading to "Result for the previous inputs" and show a prominent "Inputs changed — press Simulate" bar. This single change closes the stale-result, stale-error and stale-report-confirmation faults at once.
- (Doctor screen) Put the real limits on every number input (age 30–100, creatinine 20–1200 µmol/L, dose, interval, infusion duration, doses 1–200, assay CV/SD) and print the normal or usual range under each box in muted text — "Serum creatinine (µmol/L) · usual adult 45–90 female, 60–110 male", "Number of doses · 1 to 200". Today only Age has a hint and it is awkwardly doubled up as "Age (30 to 100) (years)".
- (Doctor screen) Show a therapeutic/target band for the drug on the concentration chart and under the headline cards (for midazolam, the sedation range used in the source), so a lone "25.6 mcg/L" is readable against something. Right now no measurement on the screen has a reference range of any kind.
- (Doctor screen) When measured levels are present, make the updated numbers the headline and demote the population prediction, or at minimum label the top cards "before the measured levels" in the same weight as the chart caption, and add a one-line summary above the fold: "Using the patient's 2 levels, exposure is 3.9x the population prediction."
- (Doctor screen) Add a route-level error boundary and runtime validation of the API response (a zod schema or a hand-written guard on the half-dozen fields the page dereferences). Any failure should keep the shell and the typed form and offer Try again instead of a stack trace.
- (Doctor screen) Add a Cancel button while a run is in flight (the AbortController already exists) and state the real duration — my runs were 17 to 25 s, not "a few seconds". Disable "Download report (HTML)" while it builds, as Simulate already is.
- (Doctor screen) Fix the hovered-disabled button rule in index.css so `.vp-btn-primary:disabled` wins over `:hover`, and give the running state a legible label plus the elapsed seconds on the button itself.
- (Doctor screen) Keep the four model tabs mounted (render all panels, hide inactive ones) so a misclick cannot destroy a finished run and a filled form; or persist the Doctor form to sessionStorage so a reload or a crash is survivable.
- (Doctor screen) Make the server's HTML report use the same formatter as the screen — mcg, mcg·h/L, 5 mg, 50 years — and until then put the warning on the Download button, not on a page the user may never open.
- (Doctor screen) Translate server rejections into field-level messages: map `reference_body:`, `number_of_doses:` and Pydantic text onto the labels the clinician sees, and attach the message to the offending input rather than to a single alert at the bottom of the form.
- (Doctor screen) Make the Grade badge open on click and tap as well as hover (Radix Popover alongside Tooltip), since on a phone its explanation is currently unreachable.
- (Doctor screen) Add plausibility guards: refuse (or loudly flag) a dose or infusion duration orders of magnitude outside anything a patient could receive, rather than rendering "4,240,000,000 mcg/L" in the same typography as a real answer.
- (Doctor screen) Add a visible, honest "What this run used" summary line inside the result header — drug, route, dose, number of doses, interval, sex, age, creatinine — so the shown numbers can always be checked against the inputs that produced them without scrolling back up.
- (Expert screens (whole body, interactions, simple model)) Make every result self-describing: a compact "Run inputs" header above each result block echoing drug, dose, schedule, patient age/sex/creatinine, samples and seed, plus a timestamp — so a printed or screenshotted result can never be read against the wrong inputs.
- (Expert screens (whole body, interactions, simple model)) Invalidate results on edit: dim the result and show a "These numbers are from your previous inputs — run again" ribbon the moment any field that feeds the run changes, with a "Run again" button in the ribbon.
- (Expert screens (whole body, interactions, simple model)) Disable the mouse wheel on every number input app-wide (one change in the shared `Num` component), and add explicit stepper buttons for the fields where nudging is genuinely wanted.
- (Expert screens (whole body, interactions, simple model)) Add a reference-range line under every input: plausible clinical range for patient values (creatinine, GFR, age), typical literature range for drug parameters (fu 1–100%, B:P 0.5–1.5, Ki 0.001–10 mg/L, kdeg 0.005–0.1 /h, Kp 0.3–20), and the server's accepted range for run controls (samples 50–2,000). Colour the box amber when a value is accepted but outside the usual range, red when it will be refused.
- (Expert screens (whole body, interactions, simple model)) Give the Interactions tab a "Clear" button and give both expert tabs a "Save these settings" / "Load settings" pair (localStorage or the existing SaveRun backend), so an hour of typing survives a tab switch, a reload or a crash.
- (Expert screens (whole body, interactions, simple model)) Keep the tab in the URL (/simulate/interactions, /simulate/whole-body) and keep tab state alive across switches, so Back, reload, bookmarking and sharing all work.
- (Expert screens (whole body, interactions, simple model)) Add a Cancel button and an honest progress line ("Simulating 1,000 patients, 4 ways — usually about 80 seconds") for every run, and scroll/focus to the result when it lands.
- (Expert screens (whole body, interactions, simple model)) Wrap the Simulate page in an error boundary that keeps the shell and the form, shows "Something went wrong drawing this result" plus a Copy-details link, and never shows a stack trace to a clinician.
- (Expert screens (whole body, interactions, simple model)) Translate server validation errors into field-level messages in the user's own units and attach them to the box that is wrong (highlight it, focus it, scroll to it) instead of one raw string at the bottom of the form.
- (Expert screens (whole body, interactions, simple model)) Check the fm sum live under the enzyme panel ("CYP3A 70% + CYP2C 20% = 90% of hepatic clearance, 10% through other routes") rather than letting the server refuse it after a round trip.
- (Expert screens (whole body, interactions, simple model)) Pre-run plausibility screen: a short list of "Are you sure?" items before an expensive run (dose over 10 g, horizon over 30 days, 1,000 doses, Kp all zero, fu at the boundary), each dismissible, so absurd runs are caught before 80 seconds are spent.
- (Expert screens (whole body, interactions, simple model)) A library of ready-made worked examples beyond the single made-up one — a strong reversible inhibitor, a time-dependent inactivator, an inducer, and an inhibitor-plus-inducer pair — each labelled as invented, so the engine's behaviours can be compared without typing 60 fields each time.
- (Expert screens (whole body, interactions, simple model)) Kp helper: a "Suggest Kp from logP, pKa and fu" assist (clearly labelled as a prediction, grade D), plus named presets (hydrophilic, lipophilic, basic), because typing eleven partition coefficients by hand is the slowest step on the whole-body form.
- (Expert screens (whole body, interactions, simple model)) Save and compare runs: keep the last few runs per tab and show the AUC ratios or tissue peaks side by side, which is what this screen is actually for and is currently impossible without screenshots.
- (Expert screens (whole body, interactions, simple model)) Sticky action bar with Run / Cancel / Clear on these very long forms (4,400 px on a phone), plus a section index so the user can jump between Patient, Enzymes, Medicines and Run.
- (Import, review and patients) Re-check instead of going stale: when the assessment date or the staleness threshold changes while a result is on screen, re-run the import automatically (debounced) or grey the table and show a "Check again with 30 days" button.
- (Import, review and patients) Busy and single-flight: disable "Read file" and "Use reviewed values" while a request is in flight, label them "Reading file..." / "Applying...", and abort the previous request so only the newest answer can render.
- (Import, review and patients) Provenance chip on the filled-in patient: "From made-up-lab-report.pdf, reviewed 23 Dec 2026, 5 values accepted, 1 edited", with a "Clear imported values" button that empties exactly the fields the import set.
- (Import, review and patients) Plausible-range guard on every edited value, with the normal range printed under the box (serum creatinine 60-110 umol/L, weight 40-200 kg, height 140-200 cm, QT 350-450 ms), and a hard refusal outside a wider physiological limit.
- (Import, review and patients) Reference ranges on the Patient Builder too: a quiet line under Age, Height, Weight, Creatinine, QT and RR giving the usual adult range and the range the equations are validated for, so the eGFR/LBW blocks stop being a surprise.
- (Import, review and patients) Require a reason for every edit, offer three one-click reasons ("transcription error", "unit wrong in the file", "superseded by a newer result"), and show the reason in the review table so it is visible before applying.
- (Import, review and patients) Protect work in progress: confirm before loading a second file while decisions exist, keep the review across the Doctor/Simple tab switch, and save decisions to sessionStorage so a reload or Back does not wipe them.
- (Import, review and patients) Mobile layout for the review: below 640 px turn each candidate into a card (field, value, checks, then a full-width Accept / Edit / Reject segmented control) instead of a clipped five-column table.
- (Import, review and patients) Bulk actions with a guard: "Accept all values with no warnings" and "Reject everything older than N days", both showing exactly how many rows they will touch, so a 30-value lab report is not 30 individual clicks.
- (Import, review and patients) Cap and group large files: refuse more than a few hundred candidates with a clear message, group repeated observations of the same analyte into one row with "12 more results for this test" behind a disclosure, and virtualise the table.
- (Import, review and patients) Plain-language errors with the fix in them: "That file is 20 MB; the reader takes PDFs up to 10 MB", "Enter a whole number of days, 1 or more", "That file is not a PDF (it starts with a PNG header)" - never a status code.
- (Import, review and patients) Diff view for conflicts: show the two conflicting values side by side with their dates and sources and a single "Keep this one" button each, instead of two id links that scroll the page.
- (Import, review and patients) A "what will be used" summary above "Use reviewed values": the exact patient that will be built (sex, age, creatinine with units, weight) so the clinician checks the result rather than the inputs.
- (Import, review and patients) Safer CSV export everywhere: escape leading = + - @, add a UTF-8 BOM, and name the file with the filter in it (saved-patients-with-runs-2026-12-23.csv).
- (Import, review and patients) PDF viewer affordances: a "Fit page" zoom and an expand-to-full-height toggle (the pane is fixed at 38svh, about a quarter of an A4 page), plus next/previous box buttons tied to the review rows.
- (Import, review and patients) Show the unread count and the import's confidence summary next to the table caption, and let the user sort the review table by "needs attention first".
- (Import, review and patients) Normalise units for display (always µmol/L, mcg/L, kg) while keeping the file's raw text in the excerpt, so the review screen and the Doctor screen never disagree about how a unit is spelled.
- (Import, review and patients) Undo for the Patient Builder Clear already exists - extend the same pattern to the import review ("Review discarded. Undo.") so an accidental file load is recoverable.
- (Import, review and patients) A keyboard help line that matches reality: add Escape (cancel edit), Enter (open the Where excerpt) and Shift+A (accept all remaining) to the J/K/A/E/R hint, and make Escape work.
- (Import, review and patients) Session audit panel: list every decision made in this session (field, before, after, reason, time) under the import, exportable, so the demo's "not written to the audit log" note has something concrete behind it.
- (Look, layout and typography) Put a reference range under every input and every derived readout, as quiet 12 px text in the label row: "Serum creatinine — typical 60–110 µmol/L", "BMI 24.9 kg/m² (normal 18.5–24.9)", "eGFR 79.5 mL/min/1.73 m² (normal ≥ 90)", "QTc 412 ms (prolonged > 450 ms men, > 470 ms women)". Colour the value only when it falls outside the band — that is colour used for meaning, and it is the single biggest readability win available here.
- (Look, layout and typography) Add a dose-range check to each medicine row: show the licensed adult range for the chosen drug and route beside the Dose field, and mark the entry amber when it is above it. Midazolam IV sedation is a well-known example; the same slot serves every drug added later.
- (Look, layout and typography) Fix the unit story once, centrally: one display unit per quantity (mcg/L for plasma), one spelling of the micro prefix, one GFR convention, and route every number through a formatter that appends the unit — then the Doctor screen ranges, the organ list and the Evidence table all get units for free.
- (Look, layout and typography) Split user-facing text from engineering text at the component boundary: SeverityAlert takes a plain sentence plus an optional technical detail that renders inside a collapsed "Technical detail" row. That removes RANGE_NOT_STATED_IN_SOURCE, W-33, A-00xx and the build-script path from four screens at once.
- (Look, layout and typography) Collapse the type scale to four sizes (page title 28, section 20, subsection 16, body 14) and apply it everywhere, and set one content measure (1152 px) that no screen overrides. Those two changes alone remove the "unfinished" feeling across Validation, Simulate and Regimens.
- (Look, layout and typography) Make side panels overlay rather than reserve: the Regimens pre-check and the Doctor "Why this result" panel should dock as a sticky, scroll-following column of the same height as the content, or collapse to a chip when they have one line to say. Right now both reserve a column for a box that ends after 110-410 px.
- (Look, layout and typography) Rebuild the body map on one sequential ramp derived from the accent (light = low, saturated = high), a hairline neutral silhouette, and a legend that carries the unit on each band. Sort the organ list by level descending with a toggle to anatomical order, and align values on the decimal with tabular numerals.
- (Look, layout and typography) Give charts a real legend (median line + band swatch + dose markers), move the series label inside the plot, end the x axis on a labelled tick at the simulation horizon, and replace the bare "PNG SVG CSV" words with one "Export" button holding a menu.
- (Look, layout and typography) Replace native browser validation with the design system's error state: field border in the critical colour, a persistent message naming the missing value and its expected range, focus moved to the first offending field, and a summary at the top of the form when more than one is missing.
- (Look, layout and typography) Build one styled Select component and retire every raw <select>; label the dose unit control; put the Evidence filters on a shared width grid with the checkbox on the selects' centre line.
- (Look, layout and typography) Drop the full-page watermark (the amber banner plus the per-page caution already say it three times) or at minimum move it below the dialog layer so it stops painting over the command palette and the shortcuts sheet.
- (Look, layout and typography) Give the Doctor screen a sticky result summary strip: once a run finishes, keep the drug, regimen and the three headline numbers in a thin bar at the top so that scrolling back up to change an input never separates the clinician from the result those inputs produced.
- (Look, layout and typography) Replace Home's "What each section does today" table — seven rows all reading "Working (demo)" — with a short start action ("Start a new simulation") and a recent-runs list. The table is the largest element on the landing screen and carries almost no information.
- (Look, layout and typography) Add a visible print/report preview style check: Reports and Validation are the two screens with no chart and no subtitle, and Reports is the only page whose H1 has no description line — give both the same page-header pattern as the rest.
- (Evidence, validation and reports) Put the Evidence filters, the sort and the open record id in the query string so a reviewer can send a colleague the exact record behind a number — that is the page's stated purpose ("Show evidence") and today it cannot be linked to at all. Add a "Copy link to this record" button in the drawer.
- (Evidence, validation and reports) Add a "Clear all filters" button next to the facets and in the "No records match" empty state; resetting four controls by hand is the only way back today.
- (Evidence, validation and reports) Give each evidence record a stable permalink route (/evidence/<id>) that renders the drawer full-width on a phone, where the current layout pushes the panel far below a 520-row table.
- (Evidence, validation and reports) Show the normal/plausible range beside each evidence value where the KB has one (plausibility_range records exist as a type) so a reader can see at a glance whether 29600 g is credible for that parameter.
- (Evidence, validation and reports) Reports: add a "Generated <date, time, timezone>" line and a per-page running head (drug, patient summary, snapshot ID, research-use banner) plus "Page n of m" so a loose page is still identifiable and still marked.
- (Evidence, validation and reports) Reports: offer a "Copy snapshot ID" button and a short human label for the run (drug, dose, route, date) in the toolbar, so the sheet on screen can be matched to a printout later.
- (Evidence, validation and reports) Reports: keep the last run in sessionStorage keyed on the snapshot ID, and list the last few runs of the session so the user can print an earlier one instead of re-running a 30 s simulation.
- (Evidence, validation and reports) Reports: spell out the assumptions in full sentences on the sheet (A-0025 … A-0028 are meaningless on paper) and move machine codes like RANGE_NOT_STATED_IN_SOURCE and the W-33 ticket note into brackets after plain English.
- (Evidence, validation and reports) Reports: add "Markdown" and "CSV of the result table" alongside the HTML download, and make the server report pass the same wording rules as the screen before offering it at all.
- (Evidence, validation and reports) Validation: show the date of the last validation run and the KB snapshot the table refers to; the footer already has a "KB snapshot: none" slot that stays empty here.
- (Evidence, validation and reports) Validation: link each drug row to its records in the Evidence library (filtered by entity_ref) and to the Doctor screen prefilled with that drug — the dashboard is currently a terminal page with one outgoing link.
- (Evidence, validation and reports) Validation: build the predicted-vs-observed scatter now with an empty, axis-labelled frame showing the 2-fold lines, so the shape of the eventual evidence is visible rather than a text box describing it.
- (Evidence, validation and reports) Validation: let the acceptance thresholds be read from the API rather than copied into the web bundle, or show the source file and the sync-test name on the page so a reader knows the numbers are enforced.
- (Evidence, validation and reports) Admin: either hide the nav entry until it exists, or ship the cheap half now — the KB snapshot list, the evidence verification queue and a read-only audit log of runs are all already in the data the demo API returns.
- (Evidence, validation and reports) DataTable: add a density toggle that is honoured, a "fit columns to width" action, and sticky column headers that stay legible when the table scrolls horizontally; fixing the table-layout bug first would remove the 2329 px scroll that causes most of the complaints above.
- (Evidence, validation and reports) Add a global "what changed" line to Evidence: the bundle hash and record count the current engine is pinned to, shown next to the drafts banner, so a user can tell whether the library they are reading is the one that produced their report.
- (Regimen builder and regimens) Clear every result the moment its inputs change. The static calculator, the HLA panel and any future pre-check should move to a single pattern: hash the inputs with the result, and when the current input hash differs, either blank the result or overlay it with "inputs changed — press Calculate again". This one change kills three of the critical findings.
- (Regimen builder and regimens) Make the builder→doctor handoff carry units, not bare numbers. Pass {value, unit} quantities (0.5 h) and let the receiver convert, so the 60× infusion error becomes impossible by construction; add a test that round-trips every builder field through the doctor screen's request.
- (Regimen builder and regimens) Give the pre-check teeth where the data exists: maximum single and daily dose per drug from the label (midazolam IV bolus 2.5–5 mg in an adult, titrated), a minimum sensible dosing interval, and an age/renal flag. Each one as a sourced rule with its own grade so the "no dose-limit checks yet" note can start shrinking.
- (Regimen builder and regimens) Put a normal range under every number box in the area: Ki, KI, kinact, kdeg, Emax, EC50 and d all have typical in-vitro ranges; fm and Fg are 0–100%; "Every (h)" is 4–24 h for most schedules. The static calculator currently gives a clinician twelve bare boxes with no sense of what a plausible value looks like.
- (Regimen builder and regimens) Add an "Every N hours" preset row (q4h, q6h, q8h, q12h, daily) and a doses cap with a stated maximum, which also removes the crash input entirely.
- (Regimen builder and regimens) Persist the regimen in sessionStorage with an explicit "Unsaved regimen — restored from this tab" banner, wire the real unsaved state into the status bar, and add a beforeunload guard. A prescribing draft should survive an accidental reload.
- (Regimen builder and regimens) Replace the single-step Undo with a short removal history ("Amiodarone, Bisoprolol removed · Undo all · Undo last") and keep removed rows visible as struck-through for a few seconds.
- (Regimen builder and regimens) On /compare, lead the verdict column with the median ratio ("B median 2.0× A") and show the band-overlap statement as a secondary line; add a paired-run mode (same seeds for A and B) so the per-patient difference can be stated honestly rather than disclaimed.
- (Regimen builder and regimens) Give /compare a "what to change" shortcut: a button that returns to Simulate with scenario A's inputs prefilled, so the "change one thing and run again" instruction is actually followable without retyping the whole form.
- (Regimen builder and regimens) Let the HLA panel ask only for the alleles the chosen drug uses, add HLA-B*57:01 and HLA-B*58:01 inputs, and show a per-drug "what this check covers / what it does not" line before submission. Extend the same panel shape to the other CPIC HLA pairs (phenytoin/HLA-B*15:02, dapsone/HLA-B*13:01) as the rules are read in.
- (Regimen builder and regimens) Add a route errorElement for the app so a render crash keeps the shell, the regimen and a "something went wrong, your regimen is still here" message instead of a raw React Router stack trace.
- (Regimen builder and regimens) Add a "Print / export this regimen" action from the builder (medicines, doses, routes, schedule, the full pre-check list including the not-checked notes, and the timeline) so the draft can leave the tab as a record rather than only as a simulation.
- (Resilience and failure handling) Add an errorElement/ErrorBoundary to every route in apps/web/src/router.tsx that keeps the shell, the nav and both safety notices, shows one plain sentence, and offers "Try again", "Go to Home" and "Reset saved settings" (the last clearing the vp-* localStorage keys). No clinical user should ever see a JavaScript stack trace.
- (Resilience and failure handling) Wrap all localStorage access in a tiny safeStorage module with try/catch on both get and set, validating each value against its allowed set before use, so neither corrupt values nor blocked storage can stop the app from mounting.
- (Resilience and failure handling) Put every response parse inside the same try/catch as its fetch, across patientsApi, clinicianApi, demoApi, hlaApi, ingestApi, interactionApi and pbpkApi, and give every loading state a terminal failure branch so no spinner can be permanent. A shared `safeJson(r)` helper would cover all of them at once.
- (Resilience and failure handling) Stamp each result with the request hash it came from and compare it against the live form on every keystroke; when they differ, dim the result and overlay "These numbers are for the previous inputs — press Simulate". Also print the regimen and patient in the result heading ("Midazolam 5 mg IV bolus, single dose — female, 60 y, creatinine 80 micromol/L") so the numbers can always be traced to their inputs.
- (Resilience and failure handling) Give every run a timeout (60 s soft, 180 s hard) plus a visible Cancel button wired to the AbortController that already exists, and change the progress wording once past the expected duration instead of repeating "usually a few seconds" at 190 s.
- (Resilience and failure handling) Make the footer's API indicator live: poll /health on an interval with a timeout, mark it down after any failed API call, and show a "last checked HH:MM" timestamp so a stale badge can never read as current.
- (Resilience and failure handling) Add plausibility bounds to creatinine, dose, number of doses, weight, height, QT and RR on both sides — min/max on the inputs with the normal range in the label (the pattern already started with "Age (30 to 100)"), and 422s from the API naming the field, matching the good behaviour age already has.
- (Resilience and failure handling) Never silently drop a typed value: in Patients.tsx send what the user typed and let the server explain, or show an inline "must be greater than 0" under the field. The current "Needs: RR" beside a box containing 0 is the kind of mismatch that erodes trust in everything else on the screen.
- (Resilience and failure handling) Preserve the Doctor screen's form and last result across sub-tab switches and in-app navigation (lift into the existing ScenarioProvider or sessionStorage), warn before a reload that would discard a run, and stop the footer saying "Nothing unsaved" while unsaved input or an unsaved run exists.
- (Resilience and failure handling) Add a single user-facing error mapper on the client that turns status codes and known detail patterns into clinical English, and strip HTTP numbers, pydantic reprs and browser internals from everything rendered in a [role=alert].
- (Resilience and failure handling) Cap the API request body size and truncate any echoed user input in error details to ~100 characters; reject non-finite numbers in the Quantity validator with a 422 so NaN/Infinity can never reach the solver.
- (Resilience and failure handling) Add an empty-state branch wherever a list can legitimately come back empty (drugs, routes, evidence records, saved patients) saying what is missing and what the user can do, and disable the action that depends on it with the reason attached rather than leaving a button that appears to do nothing.
- (Shell, navigation and safety notices) Per-route document titles ('Simulate — VirtualPatient (research use only)') plus an aria-live page-change announcement, so tabs, history, bookmarks and screen readers can tell the screens apart.
- (Shell, navigation and safety notices) A real ErrorBoundary/errorElement that keeps the research-use banner and the decision-support footer on screen, explains the failure in one sentence, and offers 'Reload' and 'Reset saved layout' — with every localStorage read and write wrapped in try/catch so blocked site data degrades to defaults instead of a blank page.
- (Shell, navigation and safety notices) Make the shell's save indicator real: a useDirty() hook pages call when a form is touched and when a run is saved, which drives 'Unsaved changes' / 'Saved 14:02', arms the existing beforeunload guard, and prompts before an in-app route change. Pair it with session-level draft persistence so a reload does not erase a half-built patient.
- (Shell, navigation and safety notices) Put the shell's own safety line into print output: a one-line @media print header/footer carrying 'Research use only. Not validated for clinical use.' and 'Decision support only. Not a prescription.' on every printed page from every screen, plus the patient identity, the run timestamp, the KB snapshot and the model version.
- (Shell, navigation and safety notices) Wire the footer's reproducibility fields to the run on screen (KB snapshot id, model version, engine version, run id) and make them clickable to the 'Why this result' panel; poll /health every 30 s so 'API: connected' is a live claim and show a clear 'offline — results on screen may be stale' strip when it fails.
- (Shell, navigation and safety notices) Mark the patient banner stale: when any input that fed the banner changes after a run, grey it and label it 'from the last run — inputs have changed', with a 'Re-run' button in the banner itself. Add the age unit and sanity bounds, and show weight, eGFR and the dosing weight used, each formatted through ui/format.
- (Shell, navigation and safety notices) Encode tab and panel state in the URL (/simulate?view=whole-body) so Back undoes a tab switch, a colleague can be sent a link to the exact view, and the dead useCrumb hook can finally show the tab in the breadcrumb.
- (Shell, navigation and safety notices) Scope keyboard shortcuts to the focused layer: no single-key or g-chord action while a dialog or the palette is open, Ctrl+K toggles the palette, Esc always returns focus to the control that opened the overlay, and show a transient 'g …' chord indicator so users know the chord is armed.
- (Shell, navigation and safety notices) Make the palette worth the Ctrl+K: search patients, drugs, saved runs and evidence records, offer recent screens first, and add high-value actions (Start a new simulation from this patient, Open the last report, Copy the reproducibility snapshot).
- (Shell, navigation and safety notices) Fix the nav geometry once: max-height instead of height on .vp-nav, its own internal scroll, a z-index above the content but below the header, and a single breakpoint shared by the flex row and the context panel so the 768–1023 px window stacks the panel instead of crushing the page to 235 px.
- (Shell, navigation and safety notices) Give the collapsed rail a correct and obvious 'you are here' state (accent bar plus filled icon on the active item only), keep the tooltips, and add a 'pinned patient' chip so a clinician working in the rail still sees who the numbers are about.
- (Shell, navigation and safety notices) A global status/alert area in the shell: a toast region for 'Run finished', 'Report saved', 'Connection lost', and a count of unresolved critical alerts in the patient banner that stays visible across routes rather than per page.

## Found after the tester session (F-189 onward)
These were found by later sweeps and by the browser tests themselves, not by the eight
testers. They are kept in the same form so the fix and the test that holds it are recorded
the same way. Until this header was added they ran on from the ideas list above, which made
them look like ideas rather than faults.

### F-189 Section jump links on the patient builder are smaller than a touch target and too close together
- **Where**: Patient Builder
- **How to see it**: /patients, with any saved patient loaded. axe-core, rules target-size and target-offset, 80 violations.
- **What happens**: Each jump link in the "Sections" strip is about 20 px tall, and the rows are 4 px apart, so the safe clickable space around one is 16.8 px across where WCAG 2.2 AA asks for 24 px. Two neighbouring links are easy to hit by mistake on a touch screen, and the brief's own quality bar names the same number.
- **What should happen**: every link at least 24 px tall with at least 24 px of clear space.
- **How it was fixed**: min-h-6 and py-1 on each link, and the strip's gaps widened to 24 px across and 12 px down. axe passes in light and dark.
- **Fixed**: [x]

### F-190 Both "first dose on the regimen clock" boxes refuse hour 0, which is the app's own example
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: /simulate → Interactions (expert) → "Fill in made-up example". Read the second medicine's "First dose, on the regimen clock".
- **What happens**: The example fills 0 h, and the same box prints "0 h is outside what is physically possible, so it looks like a typing mistake (1 to 8,760 h)." The screen's own help line two rows above says "0 h is the first dose of any medicine in the regimen", so the app contradicts itself and calls its own example impossible.
- **What should happen**: hour 0 is the start of the regimen clock and the commonest answer; the box should accept it.
- **Likely cause**: both start boxes were given `ranges.horizon`, the simulation horizon, which cannot be zero. A start time and a horizon are different quantities.
- **How it was fixed**: a `start_h` range of 0 to 8,760 h added in apps/api/src/vp_api/ranges.py, and both boxes in apps/web/src/pages/Interaction.tsx read it. Re-probed: all three start boxes now read "Accepted here: 0 to 8,760 h" and the example raises nothing.
- **Fixed**: [x]

### F-191 Both expert screens let the run button be pressed while a box is refusing its value, and pressing it does nothing at all
- **Where**: Expert screens (whole body, interactions, simple model)
- **How to see it**: /simulate → Interactions (expert) → "Fill in made-up example" → set "Number of doses" to 201 → press "Run interaction".
- **What happens**: The button stays live. Pressing it produces no run, no new message and no change anywhere: the only text on the screen is the field's own message, which is forty boxes up the page and easy to miss. The reader presses again, and nothing happens again.
- **What should happen**: the button says it is waiting, and names the box to look at.
- **Likely cause**: the field knew it was refusing the value; the form did not. `blocking` lived inside Num and was never lifted.
- **How it was fixed**: a FieldIssues registry (apps/web/src/ui/fieldIssues.tsx) that each Num registers into while it refuses, and the form reads: the run button is disabled and one sentence under it names the boxes ("Run interaction is waiting on a box that cannot be used as typed: Number of doses. Each one says what it will take."). Both expert screens use it. A form with no provider is unaffected, so no screen is forced to adopt it.
- **Fixed**: [x]

### F-192 Twenty-nine numeric boxes say nothing about what they will take, and three screens have no range under any box at all
- **Where**: Simple model and whole-body expert screens, the regimen builder's interaction panel, the doctor screen's measured levels, the published-model reproducibility fold
- **How to see it**: /simulate -> Simple model. Read under any box. Then /simulate -> Whole body (expert), and the Kp grid.
- **What happens**: The Simple model screen shows no range under any of its fourteen boxes, and the whole-body screen shows one only under age and the patient count. A reader typing a clearance, a volume, an absorption rate, a Kp or a target window has nothing on the screen telling them what the box will accept, so a slipped keystroke is found by a refusal after a run, or not found at all. Two boxes in the doctor screen's measured-levels block and the Ki, kinact, KI, kdeg, Emax, EC50 and d boxes of the regimen builder are the same.
- **What should happen**: every box a number is typed into shows what it will take, under the box, labelled as the app's own check and not as a clinical range, exactly as the dose and creatinine boxes already do.
- **Likely cause**: the ranges work was done screen by screen and stopped at the clinician-facing ones; no check held the rest.
- **How it was fixed**: seventeen rows added to `ACCEPTED` in apps/api/src/vp_api/ranges.py, each a bound the body or the arithmetic sets with its reasoning in a comment beside it (clearance against cardiac output, an apparent volume against the largest reported in man, a fraction against one, a fold-induction against the strongest reported, a seed against what the generator takes), and every `<Num>` on every screen wired to the matching field. A test in tools/tests/test_web_ranges_sync.py now fails if any numeric box on any screen has no range under it, so this cannot come back one box at a time.
- **Fixed**: [x]

### F-193 A parameter key copied off a result finds nothing in the evidence library
- **Where**: Evidence library search, from any results screen
- **How to see it**: /simulate -> Published model -> run -> open "Every number this model used", copy `vancomycin.cl_typical`, paste it into /evidence -> Search.
- **What happens**: "No records match." The record exists and is one click away by other means, but the search reports nothing, so a reader checking a number against its source is told the number has no record.
- **What should happen**: the pasted key finds its one record. A key is the most exact thing a reader can search for and should be the easiest.
- **Likely cause**: the search matched `name` and `entity_ref` separately and nothing held the two joined by the dot, so "vancomycin.cl_typical" matched neither half.
- **How it was fixed**: the joined key added to the draft catalogue's haystack and to the database catalogue's SQL (`entity_ref || '.' || name ILIKE`), with a test over both in packages/evidence/tests/test_catalog.py. Each parameter name in the published-model table is now also a link to the library filtered by that key, so the copying is not needed at all.
- **Fixed**: [x]

### F-194 The validation page lists one drug model when the app can run two
- **Where**: Validation
- **How to see it**: /validate -> "Drug models".
- **What happens**: One row, Midazolam. Vancomycin, which the Published model tab runs and which is no more validated than midazolam, is absent from the table and from the coverage matrix, so the page the reader goes to for "what can this app do and how well" under-reports the app by half.
- **What should happen**: every model the app can run is listed, whichever engine runs it, each saying where its numbers come from.
- **Likely cause**: the page read the whole-body engine's drug endpoint only, which is the only one that existed when it was written.
- **How it was fixed**: the page now asks both engines at once and merges them into one table with a new "Model" column ("Whole-body physiology and knowledge-base drug values", "Published population model"); the coverage matrix picks up the published model's routes and its blocked ones with their reasons. One engine answering is not an error, so an older server still reports on what it has. Three browser tests in apps/web/e2e/validation.spec.ts.
- **Fixed**: [x]

### F-195 A blocked route appears as a lowercase id beside properly named columns
- **Where**: Validation coverage matrix, and any screen that prints a route
- **How to see it**: /validate -> "Coverage by route". Read the column headings.
- **What happens**: "intraventricular" sits beside "Intravenous bolus" and "By mouth". The screens' name map held three routes out of the twenty-four the engine knows, so anything else fell back to the raw id with the underscores taken out.
- **What should happen**: every route a screen can print has a plain name.
- **Likely cause**: the map was written for the three routes a drug used at the time and nothing held it to the engine's list.
- **How it was fixed**: apps/web/src/ui/routeNames.ts now names all twenty-four SPEC routes plus intraventricular, in the reader's words rather than the registry's ("Into the spinal fluid", not "Intrathecal" alone), and tools/tests/test_web_route_names_sync.py fails if the engine knows a route the screens cannot name. The registry itself stays exactly SPEC 7.3's list: a model may block a route SPEC does not list, and that stays with the model.
- **Fixed**: [x]

### F-196 A curve that goes below zero is drawn under the chart, not on it
- **Where**: Every band chart, found on the new Effect (expert) tab
- **How to see it**: Effect (expert), with E0 = 0 and a negative Emax, so the whole effect curve is negative. The panel draws axes and a blank plot.
- **What happens**: the chart maps a value to `top + height - (c / yTop) * height`, so a negative value lands below the plot floor and is clipped away. The reader sees an empty chart and no warning, which reads as "no effect" when the truth is "a large effect in the other direction".
- **What should happen**: a chart whose data goes below zero shows it, with the axis labelled down to where the data reaches.
- **Likely cause**: the component was written for concentrations, which are never negative, and an effect is the first thing it has been asked to draw that can be.
- **How it was fixed**: BandChart takes `allowNegative`; the floor is then the lowest value drawn, rounded outwards, and the y ticks run from that floor. The default is still zero, so every concentration chart keeps the honest baseline. The Effect screen passes it, and also names the y axis "Effect" instead of "Concentration" (apps/web/src/components/BandChart.tsx, apps/web/src/pages/Effect.tsx).
- **Fixed**: [x]


### F-197 Leaving an expert tab mid-run leaves the Run button dead for good
- **Where**: Simple model, Interactions (expert), Whole body (expert), Effect (expert). The doctor screen already recovered from this; the four expert tabs did not.
- **How to see it**: start a run on any expert tab, switch to another tab before it finishes, wait, then come back.
- **What happens**: the panel is unmounted when the tab changes, so the request resolves into a component that no longer exists and nothing ever clears the kept `{kind: "running"}`. The tab comes back showing "Running..." with the button disabled, and stays that way until the whole page is reloaded. The reader has no way to tell that nothing is running, and the form they filled in is unusable.
- **What should happen**: a run that was in flight when the reader left is reported as interrupted, in a sentence, with the button usable again. The controller that could have cancelled it went with the component, so the run genuinely cannot be waited for; saying so is honest, leaving a spinner is not.
- **How it was fixed**: `useInterruptedRun` in `apps/web/src/shell/keptState.ts`, which the doctor screen's own recovery was folded into so there is one copy. Checked end to end for three tabs in `apps/web/e2e/interrupted-run.spec.ts`, and for every screen that keeps a run by `tools/tests/test_web_no_stuck_run.py`, which reads the source so a sixth screen cannot forget it.
- **Fixed**: [x]

### F-198 The published effect screen ran with a box that was refusing its value
- **Where**: Published effect, when it was first written. Found by its own browser test before the screen shipped, not by a reader.
- **How to see it**: fill in the example, change the age to 9, press Run.
- **What happens**: the age box says 9 years is outside the range the model was fitted to, and the form submits anyway. The server then refuses it, so no wrong number reaches the screen, but the reader is told twice and the second telling arrives after a wait, as if the refusal were the server's doing rather than something the screen already knew.
- **What should happen**: a box that is refusing its value holds the run back, and the form names the box. The server's own check stays as the backstop: the screen must never be the only thing standing between a patient outside a model's population and an answer.
- **How it was fixed**: the screen is wrapped in `FieldIssues`, and `onSubmit` turns a refused box into the run's own error message with `issuesSentence`, the same way the published model screen already named its boxes (F-191). Checked by "a patient outside the study's population is refused before anything is sent" in `apps/web/e2e/published-effect.spec.ts`, which fails if a POST goes out at all.
- **Fixed**: [x]

### F-199 On a phone the parameter table's locator column was clipped away, not scrollable
- **Where**: Published effect, the "Every number this used, and where it is printed" table.
- **How to see it**: open the screen at 390 px wide, run the example, open the table.
- **What happens**: the table is 593 px wide in a 358 px box. The "Where it is printed" and "Checked by a second person" columns run off the right edge with no scrollbar and no sign that anything is missing, so on a phone the table shows a list of numbers with no sources. The whole reason that table exists is to say where each number is printed.
- **What should happen**: the table scrolls sideways and says that it does, which is what `TableScroller` was written for after the same thing happened to the validation table (F-054).
- **How it was fixed**: the table is wrapped in `TableScroller`, and the value, key and locator cells were given right padding so adjacent columns do not read as one run of text. Checked at 390 px by "on a phone the table scrolls sideways instead of clipping its last column" in `apps/web/e2e/published-effect.spec.ts`, and looked at in a real browser: 593 px of table in a 358 px box, hint shown, locator column fully readable once scrolled.
- **Fixed**: [x]

### F-200 Draft vocabularies and database vocabularies had drifted apart, and only a CI run with Postgres said so
- **Where**: `kb/drafts/patient_equations.json`, the levetiracetam FDA label source, and then every record in `kb/drafts/reference_intervals.json`. Not found by a tester: found by reading a CI log, twice.
- **How to see it**: run the knowledge-base import against a real database. Locally the database tests are skipped, so everything passes.
- **What happens**: the source says `"kind": "label"`. The source table takes `fda_label`, not `label`, so every import fails with `CheckViolation: new row for relation "source" violates check constraint "source_kind_check"` and a row dump that names a UUID rather than the file. Two CI tests failed on it on every run that had Postgres attached, and the message points at the database rather than at the typo.
- **What should happen**: a draft that the database will refuse is refused where it is written, naming the file, the source key and the kinds that are allowed.
- **The real cause**: word lists that the two sides each kept their own copy of, and nobody had ever compared. `source.kind`: the model took `doi, pmid, guideline, book, label`, the database takes nine kinds including `fda_label` and not `label`. One column over, `parameter_record.entity_type`: the model had `reference_interval`, which the table did not take, and the table had `transporter` and `other`, which the model did not. The importer passes both through untouched. Fixing the first alone was a plaster, and the next CI run proved it by failing on the second: every reference-interval record in the knowledge base was unimportable, and had been since the day that draft landed.
- **How it was fixed**: `source.kind` on the model is now the database's list word for word, and the draft says `fda_label`. Migration `0007_entity_types` adds `reference_interval` to the table, which the app already works in, and the model gains `transporter` and `other`, so that list matches too; nothing is removed, so no row already stored becomes invalid. `packages/evidence/tests/test_draft_vocabularies.py` now walks **every** list the two sides share, compares each in both directions, reads the database's out of the migrations (the upgrade half only, and anchored on the table, because `kind` is a column on three tables with different vocabularies), and separately checks every draft. Seen to fail on both real mismatches, one at a time.
- **Fixed**: [x]

### F-201 A browser test mocked a URL the app never calls, and passed on a real server instead
- **Where**: `apps/web/e2e/interrupted-run.spec.ts`, the Interactions case; and `apps/web/e2e/regimen-builder.spec.ts`, which mocked `/api/v1/routes` for an app that calls `/api/v1/demo/clinician/routes`.
- **How to see it**: stop the demo API, then run the spec. With the server up it passes; with it down it fails, which is the wrong way round for a test that mocks its server.
- **What happens**: Playwright's `page.route` with a pattern nothing matches is silent. The request went to the real demo server I had left running on port 8000, and the test passed on that server's genuine slowness. With no server the request failed at once, so there was no run in flight to interrupt, and the test read the resulting error as the interruption it was looking for.
- **What should happen**: a mocked URL that the app never requests is a typo, and nothing about it should be quiet.
- **How it was fixed**: `vp-lint-e2e-routes` reads every API-shaped string in the browser tests and every API path the app has a literal for, resolving paths built from a base constant, and fails on a mock that matches none of them. It is in `tools/check_all.sh` and in CI. The two wrong URLs were corrected, the interrupted-run spec now waits for the request before it asserts anything, and `tools/tests/test_lint_e2e_routes.py` checks the guard itself. Seen to fail on the original typo.
- **Fixed**: [x]

### F-202 The file import is on the screen nobody looks on
- **Where**: `/patients` (Patient builder) and `/simulate` (doctor screen). Found by looking for the upload the way the person who asked for it would: opening the screen about the patient and reading what is there.
- **How to see it**: ask "where do I put my blood test PDF?", then open Patient builder. It takes measurements by hand, says what is not built yet, and says nothing about reading a file. The home page's line about this screen even reads "typed in or imported from a FHIR record", which points at a screen that cannot import.
- **What happens**: the only file input in the app is on the doctor screen, under Simulate. Someone who does not already know that types every value by hand, or concludes the import is not there.
- **What should happen**: the screen about the patient says where the import is and links to it.
- **Why not just move the import**: the import fills in a run (patient plus regimen plus what it could not read), and the builder is a preview that stores nothing. Moving it would make it look as though the file had been saved. A pointer is the honest fix.
- **How it was fixed**: Patient builder now carries a line naming what the reader accepts (lab report PDF, FHIR R4, CSV labs), linking to Simulate, and saying plainly that this preview does not read files. A browser test follows the link and checks a file input is there when it arrives.
- **Fixed**: [x]

### F-203 A decimal comma became a ten-fold dose, and the browser called it valid
- **Where**: every numeric box in the app (`Num` in `apps/web/src/ui/Field.tsx`). Found by typing what a tired person types: units in the box, spaces, and a decimal comma.
- **How to see it**: on the doctor screen, type `2,5` in Dose. The box holds `25`.
- **What happens**: `<input type="number">` drops a comma without a word. `2,5` becomes `25`, `88,4` becomes `884`, `0,125` becomes `0125`. The browser then reports `validity.valid` as true and `valueAsNumber` as 25, so nothing downstream has any way to know. Most of the world writes a decimal comma, including every country whose first language is not English, and a ten-fold dose read from a typed comma is exactly the quiet mistake this app exists to prevent.
- **What should happen**: the number the person wrote is the number used, or they are told it was not.
- **Why it took two tries**: a number input cannot hold `2.` at all (setting that value empties the box), so turning the comma into a point as it is typed does not work: the first attempt made `2,5` read as `5`, which is worse. The comma is now caught before the browser sees it, what was in the box is kept, and the next digits become the fraction. `,5` reads as 0.5, `2,` stands as 2, and `selectionStart` being null on a number input means the caret is assumed to be where typing leaves it, at the end.
- **How it was fixed**: `Num` reads a decimal comma (and the Arabic decimal separator) as a decimal point, and says underneath that it did, so nothing changes quietly. The note stays while that number is still being edited and goes when the decimal point does. A comma waiting for its fraction is cleared when the box is left or changed by any other route, so it cannot turn a later number into a fraction. Nine browser tests cover it, on the doctor screen's real boxes.
- **Fixed**: [x]

### F-204 Eighteen targets a pointer must hit were under 24px
- **Where**: breadcrumb links in `Layout.tsx`, the screen table's links on Home, the sex and acute-illness radios on Patient builder, the three mechanism boxes on Regimen builder, and the link to Simulate that F-202 had just added. Found by measuring every focusable element on every screen, not by looking.
- **How to see it**: nothing to see. Each one reads correctly and works with a mouse. On a phone, or with an unsteady hand, an 18px-high link is a target that takes two or three tries.
- **What happens**: eight links on Home at 54×18, both breadcrumb links at 38×18 and 56×20, and seven radios and boxes whose labels were 20px high. The UI brief and WCAG 2.2 AA 2.5.8 both put the floor at 24px.
- **What should happen**: small text can stay small; the area a pointer has to hit cannot.
- **Then eleven more, which the first test could not see**: that test runs with no API, so it measures empty screens. With the real server up, Evidence's seven column-header sort buttons were 20px high and Validation's four footnote markers were 17x20, the worst of the lot, and the test passed all the while. A second test mocks one record and one drug so both screens render their tables, and measures them populated.
- **How it was fixed**: one shared rule, `.vp-hit`, gives 24px of height without changing the text size, put on the label of a radio or a check box, since the label is the target and the input is not. The browser tests measure every focusable element on every screen, empty and populated, count a wrapping label as part of the target, and fail with the list. Seen to report 28 when the rule is taken away.
- **What the sort buttons needed was not a minimum height**: giving them one moved the columns. The ID column grew by about 50px and a patient name that used to fit was truncated, which a visual baseline caught. The cell's own vertical padding moves onto the button instead: the target becomes the full height of the header cell, the cell is exactly as tall as it was, and the dark and light baselines are unchanged pixel for pixel. That is not what shipped: it passed here and failed in CI, twice, where the columns moved and a name was truncated, for a reason that does not reproduce in this container (M-59). What shipped cannot have the effect at all: the button keeps the box it always had, and an absolutely positioned overlay inside it covers the header cell. Being out of flow it changes no measurement in any browser, the whole cell now sorts on a click, and a test clicks the corner of a cell to prove it.
- **One thing deliberately left at 8px**: a column resize handle sits on the line between two headers, and a 24px one would cover the sort button beside it. WCAG 2.2 AA 2.5.8 allows that under Essential, and 2.5.7 is met because the handle also works with the arrow keys. The test exempts it by name and a third test presses the arrow keys and checks the width really changes, so the exemption is earned rather than assumed.
- **Fixed**: [x]

### F-205 The screen said a creatinine was far outside the usual range; the saved report did not
- **Found by**: feeding the doctor screen impossible numbers, one at a time, and reading what
  came back. A serum creatinine of 3,000 µmol/L, which no living person has, runs: it is
  inside the 1 to 5,000 µmol/L this app accepts, and the box says plainly that it is outside
  the usual range. The report the run produces is a file people save, print and attach to a
  record, away from the form, and it printed "Serum creatinine: 3,000 µmol/L" with nothing
  to say that was remarkable. The report's own docstring says it repeats what the screen
  showed.
- **Not a fault, checked while looking**: the grade was D, "must not inform any treatment",
  at both an ordinary and an impossible creatinine, so there was never false confidence, and
  the report already carried "the source gives no validity range ... shown as extrapolated
  rather than blocked" for the eGFR equation.
- **How it was fixed**: the server now builds the same sentence the box builds, from the same
  ranges, and the report carries it as an alert. Nothing new was invented to do it: the
  comparison is against the reference interval already in the knowledge base, and a bound in
  another unit is skipped rather than converted, which SPEC §14 forbids. The four sentences
  live twice, once in the browser and once on the server, so a test reads the screen's copy
  out of `Field.tsx` and compares; changing one word of the screen's wording makes it fail,
  which was checked. Twelve tests cover it, two of them end to end against the real report.
- **Fixed**: [x]

### F-206 Every contour line was half a pixel wide, so the body was invisible
- **Found by**: building the 3D body and looking at it. WebGL ignores `linewidth` on a plain
  line and draws one device pixel whatever the material asks for. At a device pixel ratio of
  2 that is half a CSS pixel, so the body's wireframe all but vanished and the organs floated
  in empty space with nothing around them.
- **How it was fixed**: `LineSegments2` with `LineMaterial`, which builds each segment as a
  screen-space quad and so is genuinely as wide as it is asked to be. The material has to be
  told the canvas size for that, which the resize handler now does. One consequence worth
  knowing: the renderer counts the whole wireframe as triangles, not lines, which is why the
  scene-is-not-empty test reads triangles.
- **Fixed**: [x]

### F-207 A stack of horizontal cross-sections is not a body, seen from the front
- **Found by**: looking at the first render. A horizontal cross-section seen head-on projects
  to a flat dash, so the whole figure was a ladder of horizontal stripes with no outline at
  all. The idea only works at an angle, and the front is the view the panel opens on.
- **How it was fixed**: a second family of cuts, vertical ones front to back, from the same
  marching-squares code with the axes permuted. The two families trade places as the body
  turns: head-on the vertical cuts carry the outline and the horizontal ones give the depth,
  and at a quarter turn the reverse. Neither alone is enough and both together cost one
  geometry.
- **Fixed**: [x]

### F-208 `EdgesGeometry` outlined the tessellation, so every organ looked like a barrel
- **Found by**: looking at the organs. An ellipsoid has no sharp edges, so what
  `EdgesGeometry` found at a 24-degree threshold was the sphere's own latitude rings, and
  each organ came out banded like a barrel.
- **How it was fixed**: a back-face hull instead, a slightly larger copy of the solid seen
  from the inside, which has no such artefact and gives a clean outline from every angle. It
  has to be scaled about the organ's own centre, not the scene origin, or every organ lifts
  off its position; the geometry is already translated to where the organ sits, so the
  outline's position compensates.
- **Fixed**: [x]

### F-209 The body disappeared whenever skin held the lowest level, which is most of the time
- **Found by**: reading the first good render. The flat body map draws skin as the body's
  outline, and the 3D view inherited that: the whole wireframe took the skin's shade. Skin is
  usually the least exposed tissue, so it usually gets the palest step of the ramp, and the
  body it was drawing went nearly white on a white page. The structure of the picture was
  carrying a value, and the value kept winning.
- **How it was fixed**: two passes of the same wireframe. A neutral one underneath that is
  always legible and is structure, not data, and the skin's own colour over the top. Skin
  keeps its shade and the body keeps its shape whatever that shade is.
- **Fixed**: [x]

* **F-210. Play through time timed out in CI, and only in CI.** 465 of 466 browser tests
  passed; the one failure was the body map reaching 18 of 24 hours inside the 10-second
  timeout. Measured rather than guessed: play takes 3.3 s on the flat diagram and 5.5 s in the
  3D view locally, against an ideal of 2.9 s, because the scene redraws on every step and a
  machine with no graphics card rasterises roughly 89,000 triangles in software each time. A
  CI runner is slower still. Fixed by raising that one timeout to 60 s with the measurements
  written beside it. A pixel-ratio optimisation was tried first and *measured as useless*
  (5,471 ms before, 5,707 ms after), so it was reverted rather than shipped: the cost is
  vertex-bound, not fill-bound. Thinning the contours would have fixed the clock by spoiling
  the still picture people actually read, so it was rejected.

* **F-211. Chung's geometric means would have been averaged with everyone else's arithmetic
  means.** When oral arms joined the validation set, four Chung 2006 arms were eligible on
  every structural test: right drug, right route, right measure, extractable from the primary
  text. They are reported as GEOMETRIC means, and the other seven arms as arithmetic means.
  For a log-normally distributed exposure the geometric mean is systematically the smaller of
  the two, so mixing them would have biased the observed side downward and flattered a model
  that already under-predicts. Nothing in the arm schema records which statistic a number is,
  so no check would have caught it. Fixed by naming the two Chung arms in an explicit
  exclusion set on both the endpoint and the independent test, each with the reason written
  beside it, and by listing them in the Validation screen's "what was left out, and why". The
  arms stay in the knowledge base: the fault is in comparing them, not in having them.

* **F-212. A test file can pass while asserting the opposite of what it claims.** The new
  oral absorption tests slow the absorption rate eightfold and assert that exposure does not
  move. A fixture that silently failed to change the rate would make every assertion in the
  file vacuously true, and the file would report success. Caught before it could happen, and
  fixed by adding a guard test that fails unless Tmax actually moves. The general shape is
  worth remembering: any test built on "change X, see Y stay still" needs a companion test
  that X really changed.

* **F-213. Typing a measured level under the oral route crashed the server.** The Monte Carlo
  run samples the absorption rate and passes it into the model builder; the Bayesian TDM fit
  varies clearance alone and passes a parameter map without it. The builder read it
  unconditionally, so the first oral TDM request raised `KeyError: 'ka'` and the screen got a
  500. Nothing caught it, because every TDM test used an intravenous dose and every oral test
  skipped TDM: the fault lived exactly in the gap between two passing suites. Fixed by having
  the builder fall back to the population median, and by three tests that cross the gap.

* **F-214. Fitting clearance to an early oral level silently turned absorption into
  clearance.** Once the crash was fixed, a level drawn 0.5 h after a 10 mg oral dose moved the
  clearance estimate from 31.7 to 53.6 L/h. That is not a clearance measurement: with ka =
  3.18/h, `exp(-ka . t)` says a fifth of the dose was still in the gut. Only clearance is
  fitted, so a patient who absorbs more slowly than average has that difference pushed into
  their clearance, and the screen would have shown a confident wrong number. Fixed by
  reporting the fraction still unabsorbed and saying what it means, rather than by blocking
  TDM or by quietly fitting absorption as well on one data point (A-0052). The same arithmetic
  shows why the usual clinical habit of sampling at a trough is also the right one here: at 6 h
  the unabsorbed fraction is about 5 parts in a thousand million.

* **F-215. A single invalid key made the whole CI file unparseable, and GitHub reported it as a
  failed run with no logs.** `continue-on-error: true` is not among the keys GitHub accepts on a
  job that calls a reusable workflow (`name`, `needs`, `if`, `permissions`, `uses`, `with`,
  `secrets`, `strategy`, `concurrency`). The file parsed as YAML, so nothing local caught it,
  and the run failed before any job existed: no job list, no logs, only "this run likely failed
  because of a workflow file issue". The second fault in the same push was the mirror of it: a
  called workflow cannot hold more permission than the job calling it, so the OIDC exchange
  would have been refused at run time even once the file parsed. Both are now held by
  `tools/tests/test_deploy.py`, which checks the key list and the granted token rather than
  trusting that the file looks right.

* **F-216. On an oral dose the interactions screen showed a "worst case" that its own answer
  walked straight past.** The static cross-check computed a clearance ratio,
  `CL(CL_int) / CL(CL_int . f)`, which is the AUC ratio for a dose given into the blood. For a
  dose given by mouth it is not: an oral dose passes the liver before reaching the circulation,
  and for a linear well-stirred model `AUC_oral = F_gut . f_abs . Dose / (fu_b . CL_int)`, which
  depends on intrinsic clearance alone and not on liver blood flow. The oral bound is therefore
  `1 / f`, and it is always the larger of the two, because the clearance ratio is held down by a
  flow that first pass cancels out. Measured with a reversible CYP3A inhibitor: the screen
  offered 4.96 while its own simulation returned 5.83, so the sentence beside it, "the dynamic
  answer should lie between 1 and this value", was false on screen. The code had the right
  instinct and the wrong conclusion: its note already said "for an IV victim the ratio uses the
  well-stirred liver, not the oral AUC formula of ICH M12", written while the oral route was
  blocked and left behind when it was opened. Fixed by choosing the formula from the victim's
  route, with the bound now holding on all three routes (oral 7.65 against 8.40).

* **F-217. An oral interaction is still under-predicted, and now says so.** Inhibiting an enzyme
  that sits in the gut wall, as CYP3A4 does, lets more of each oral dose through the gut. The
  gut availability on record is one measured number with no inhibited counterpart, and ICH M12's
  gut term needs a gut concentration this model does not compute, so the fraction stays fixed
  (A-0053). Holding it fixed invents nothing but is not conservative, so the result now carries
  a warning, in the warnings list where a reader will see it rather than in small print under a
  formula, saying which way the error runs. Raised for inhibition only: induction of a gut
  enzyme pushes an oral dose the other way, so the same sentence would be false.

* **F-218. An interaction result listed no route assumptions at all.** The doctor screen cites
  the route's own assumptions on every result; the interactions screen, which simulates the same
  victim on the same route, cited none of them, so an oral interaction never mentioned the
  absorption values it was built on. Fixed by listing the route's assumptions there too.

* **F-219. The interactions screen could not ask for an oral interaction at all.** It sent
  `route: "iv_bolus"` whatever the drug offered, and its label said "Victim drug (intravenous
  bolus)", so the oral AUC bound, the gut-wall warning and the oral absorption values were
  unreachable from the screen even once the server answered them. Its own test fixture had
  drifted to `routes: ["iv_bolus"]`, a fourth private copy of the drug list, so a screen that
  offered one route looked correct in its tests. Fixed with a route radio group built from the
  drug's own routes, the shared fixture in place of the copy, and an infusion duration field;
  the example fill now picks a route so it is still runnable. The same fault had already been
  found and fixed on the doctor screen: a hard-coded route list is a pattern worth grepping for
  whenever a route opens.

* **F-220. One route had two names depending on which screen you were on.** The dose timeline
  said "IV bolus", "IV infusion" and "by mouth"; the doctor screen said "Intravenous bolus",
  "Intravenous infusion (constant rate)" and "Oral". Three tables in all: one in the server's
  `clinician.py`, one in the web timeline, and the registry that is supposed to be the only
  place a route is named. Fixed by calling `vp_routes.route(id).name` on the server and a single
  shared `routeName` in the web app, which the doctor screen used to define privately. A test
  now asserts every route on a timeline is a name the registry itself gives.

* **F-221. The regimen builder went on refusing oral after the oral route had opened.** It
  kept its own list of simulable routes, `new Set(["iv_bolus", "iv_infusion"])`, and said
  "Choose an intravenous route: only these are modelled", which stopped being true the day
  oral midazolam was modelled. The builder already checked the drug's own route list a few
  lines earlier, so this was a second, staler gate on top of a correct one. It now refuses
  only a route the drug itself has no model for, and names the ones it does have. Third
  instance of the same pattern in a week: a route list written down anywhere but the registry
  goes stale without anything failing.

* **F-222. A course the app accepts but cannot answer.** 200 doses six-hourly is inside every
  bound there was: 1,218 simulated hours against a one-year window limit. Measured on this
  container it takes about nine minutes, so the hosted demo's request times out after five and
  the reader is left with a spinner and nothing to read. The window a run may cover is now
  bounded by the measured cost per simulated hour per patient and the time one request is
  allowed, which comes to 232 hours at the doctor screen's 1,000 patients and 3,875 at the 60
  of an engine check, and a longer course is refused with the hours it asked for, the limit,
  and what to change. Bounding the window alone, which is what I wrote first, refused a
  600-hour settling check costing under a second; the cost is the window times the patients. The limit is also served to the form, so the box that makes a course long
  states it before the run rather than after it. The real fix is cheaper arithmetic, not a
  tighter bound: see the worklog.

* **F-223. Two figures contradicting each other, side by side, both right.** Put the victim's
  first dose 5,000 hours after a ten-dose course and the simulated AUC ratio is 1.00 exactly,
  while the screening cross-check beside it reads 7.28. Both are correct: the cross-check is
  the worst case at the other medicine's highest unbound level, and by the victim's dose the
  enzyme has been back to baseline for thousands of hours. Nothing on screen said they were
  describing moments 5,000 hours apart, so a reader had no way to tell which to believe. The
  screen now says it, with the gap in hours, when every enzyme is within 2% of baseline at the
  victim's dose and the screening figure is itself plainly an interaction. The existing
  "still changing" warning could not catch this: at 5,000 hours nothing is changing, which is
  the whole point. Settled and suppressed are not the same state.

* **F-224. The hosting notes named the wrong emergency brake.** "To hard-stop, set
  `--max-instances 0`" was exactly backwards: Cloud Run documents 0 as *removing* the
  service-level limit and reverting to the default of 100 instances. Someone following that
  sentence to stop a runaway bill would have uncapped the service instead. Replaced with the
  spend cap budget, which Google now applies to Cloud Run and which actually pauses usage, plus
  `gcloud run services delete` as the absolute stop. The notes also called `--cpu-boost` free
  when it is billed at the boosted rate for the whole startup (8 vCPU for this four-core
  service), and quoted a free allowance of "roughly 9,000 simulations a month" without
  accounting for London being a Tier 2 region where the allowance, computed at Tier 1 prices,
  buys materially less. All three were mine, all three were about money, and none of them was
  caught by any check, because the project has no test that reads a claim about a third party
  and goes to look. A test now pins the `--max-instances 0` sentence, since that one reads as
  sensible and could be written again by anyone.

* **F-225. The committed Cloud Run setup would have failed on a fresh project.** Three defects,
  none of which could be caught from here: `setup.sh` never enabled `iam.googleapis.com` or
  `cloudresourcemanager.googleapis.com`, so creating the service accounts and binding their
  roles fails on a project that has never used them; it never enabled `compute.googleapis.com`,
  which Cloud Run needs because it falls back to the Compute Engine default service account
  when given no runtime identity; and the build was left to run as whatever account Cloud Build
  defaults to, which since mid-2024 is that same Compute Engine account and which, in an
  organization created after 3 May 2024, is granted nothing automatically. The five roles the
  script granted were all on the deploying account, while the image push and the source read
  happen as the *build* account, so they landed on the wrong identity. The build now has its
  own account with the three rights Google documents for one, and the workflow names it.

* **F-226. Asking for no between-patient variability returned HTTP 500.** The accepted band for
  a coefficient of variation advertised 0 to 500 per cent, so 0 was a value the screens invited.
  The engine refuses it, correctly: a CV of zero is not a narrow distribution but no
  distribution, and ``LogNormal``'s own validator says "use a fixed value, not a distribution".
  But that validator ran in a constructor outside the try block that turns engine failures into
  a worded 422, so the refusal reached the reader as a bare 500 and the screen turned it into
  "something went wrong, try again later" — advice no amount of trying could satisfy, on three
  of the Simulate tabs. The refusal is now made where the other input refusals are made, in the
  app's own words, saying what the reader can do instead; the distribution building moved inside
  the guard so nothing else can escape the same way; and the advertised band starts at 0.1 per
  cent, so no screen promises a value the engine will reject. Caught by driving the app, not by
  a test: three tests now cover it, including that neither pydantic's nor the engine's wording
  reaches the reader.

* **F-227. Half of all patients had no creatinine bound at all, and a test said otherwise.**
  Three screens asked for ``ranges.serum_creatinine_female``. The server has never served a
  field by that name: ``_FIELD_ALIAS`` maps that internal reference key onto
  ``serum_creatinine``, where both sexes' bands sit together under a qualifier. So for a female
  patient the lookup returned ``undefined`` and the box showed no reference range, no accepted
  range, and — because the bound comes from those hints — **no upper limit**: 999,999 µmol/L was
  accepted on the interactions screen and on the saved-patient form with nothing said. For a
  male patient the same screens showed the woman's reference range beside him. The same dead
  convention was used for ``weight_female`` and ``height_female``, which fell through to the
  unsexed entry and printed both sexes' ranges at once.

  The worse half is that ``tools/tests/test_web_ranges_sync.py`` exists precisely to catch a
  screen asking for a range the server does not serve, and it passed, because its ``served()``
  added the alias KEYS to the set of served names. The guard was vacuous for exactly the names
  it was most needed for. All five call sites now use ``forSex``, through one module-level
  helper so the form and the request builder cannot disagree; ``served()`` counts only what is
  emitted; and the repaired guard was mutation-tested by reintroducing the dead name, which it
  now refuses.

* **F-228. Four boxes printed a range that described a different quantity from the box.** Each
  box states what it will take, and the statement is also the bound the box enforces, so a band
  from the wrong field is not a cosmetic slip: it misstates the limit and then enforces the
  wrong one.

  * "Assay SD at low levels (mcg/L)" was handed the **mg/L** band, so it printed a ceiling a
    thousand times too small beneath a mcg/L label.
  * The interactions screen's **Ki, KI and EC50** boxes are labelled mg/L and are sent as mg/L,
    but printed the **µmol/L** band: a molar range under a mass unit, which is not a conversion
    error but a different physical quantity. (The regimen builder's own µmol/L boxes are
    correct, and were left alone.)
  * "Level N: time after first dose" borrowed the **simulation-window** band. Both are in
    hours, so this one is not a unit mismatch at all: the fault is the floor. The window starts
    at 1 hour because simulating less is pointless, so a blood level drawn half an hour after an
    intravenous bolus was refused as "outside what is physically possible", and so was a
    pre-dose trough recorded at the moment of the dose. The server accepts both and flags them
    as early samples. A ``level_time_h`` band now exists, starting at 0.

  Two guards were added, because one could not cover both shapes. A unit check compares each
  box's declared unit against the unit of the band it is handed, with counted things (doses,
  patients) named explicitly rather than waved through; it catches the mcg/L and µmol/L faults
  on mutation. The level-time fault needed its own test, since the units agreed and only the
  bound was wrong; it checks the binding rather than the text, after the first version of it
  was tripped by the explanatory comment beside the box.

* **F-229. The one unit formatter had two holes, and a test held one of them open.** The rule
  that rewrites a unit for display handled ``**2`` and ``**3`` and no other power, so the
  Mosteller divisor, which is in ``m**4``, came out as ``m··4``: the power fell through to the
  multiplication rule and became two middle dots. This was recorded as F-051 and again as F-092
  and ticked Fixed in both. It is now every power, sign included.

  The second hole was the rewriter for units inside a sentence the server wrote. It folded
  micrograms into the micromole rule and so wrote "µg/L" into prose, the exact spelling the
  other formatter exists to remove, in the same sentence as a box labelled mcg/L. Its own test
  asserted that behaviour, which is why no check caught it: the assertion was what was wrong,
  not the code it described. The app's stated rule is mcg and never µg, so the test now says
  that. A second defect came out of fixing it: ``\b`` never matches before "µ", which is not a
  word character, so an already-Greek "µg/L" slipped through the new rule untouched.

* **F-230. The validation screen said six things about itself, and three were untrue.** The
  caution notice named one route when there are two, three arms when there are six, and said
  "every arm came out within 2-fold" when one oral arm is 2.05-fold and the set as a whole
  fails the acceptance rule. The drug table said "N into a vein" for arms that are half oral.
  The home page said "no prediction has been compared with a measured blood level", which the
  same app's validation screen contradicts. The published-effect model's grade reason ended
  "so its accuracy here is unknown", when one prediction from it has been checked and came out
  within 1.5-fold.

  A caution notice that overstates how well a model did is the worst place in the app for a
  number to be wrong, so none of it is written down any more: every clause is derived from the
  data the screen is showing. The grade reason now says what was compared, against what, and
  why one point is not a validation set.

  Three smaller faults on the same screen: the chart keyed its points on the study name, so two
  arms of one study logged a duplicate-key error on every load and React dropped one of them; the
  y-axis title sat where the widest tick label is drawn and covered it, which the viewBox now
  leaves room for (widening the margin instead would have made the plot oblong and the
  half-and-double lines wrong, a worse fault than the one being fixed); and both charts carried
  the same test id, which a spec had already worked around with ``.first()`` rather than saying
  which chart it meant. Correcting that nearly reversed the test: ``.first()`` was the
  intravenous chart, not the oral one.

* **F-231. A saved report spelled the same dose differently from the screen that produced it.**
  The report formatted the request's quantities with pint's own ``f"{q:~P}"``, which writes
  micrograms as "µg", years as "yr", a trailing zero the rounding rule removes and no thousands
  separator. The footer on that same page says micrograms are never written as µg. F-006
  recorded this and ticked it Fixed, having fixed the response side and not the request side.
  The derived-values endpoint had it too, printing "70.0 kg" beside a screen reading "70 kg".

  There is now one helper for a pint quantity, in the display module both halves of the product
  already share, and the display tests hold each case with pint's own output beside it, so the
  difference is the point of the test rather than a coincidence. The population-model refusal
  turned out to be fine: the API rewords it in the screen's own units before it is shown.

  Fixing the derived one exposed another: the helper's argument is optional, which the checker
  could not see through a dict comprehension, so the old f-string would have printed the word
  "None". The ``type: ignore`` that hid it is gone.

* **F-232. The Evidence screen could not name two thirds of what the server sends it.** Its
  table of source kinds held four entries against the server's nine, so a value quoted from a
  regulator's product information, a published dataset or a book showed the raw wire id:
  "fda_label", "uk_smpc", "dataset". One of its four, "label", is not a server kind at all: it
  is a leftover of F-200, which corrected the same word in the draft model and the database and
  left the third copy on the screen. The three regulators are now named separately, because
  which regulator approved a product information is the point of recording it.

  Two records also carried pint's long form, "hour * microgram / liter", which parses to exactly
  the same quantity as "ug*h/L", so no value was wrong; what was wrong is that no screen
  shortens a spelled-out name, so one column read "hour * microgram / liter" where its other
  rows read "mcg·h/L". The knowledge base now refuses a unit with whitespace or a spelled-out
  name at load, where there is one loader and many screens. The first version of that rule also
  refused "L/day" and "1/day", which are already the short spelling, and took eight correct
  records with it.

  The screen had its own copy of the exponent rule, which is how the negative power came to be
  handled there and nowhere else. The copy is gone and the rule is in the shared formatter.

* **F-233. Five fields were not kept across a tab switch, and one of them made a correct
  result look wrong.** The panels are mounted one at a time, so a screen's answers live in
  ``useKept`` rather than in the panel. The doctor screen's route and infusion length, and the
  interactions screen's drug, route and infusion length, were plain ``useState``, so leaving
  the tab and coming back emptied exactly those while every other box survived.

  On the interactions screen that leaves a form that looks filled in and cannot be run: with
  no drug, no route is offered at all. On the doctor screen it is worse than losing the value.
  The screen compares the form against the inputs it last ran, to say when a result no longer
  describes the patient on screen. With the route cleared the two no longer matched, so a
  reader who switched tab to read the whole-body panel came back to a correct result marked
  "from the previous inputs. Run it again to bring them up to date." The advice was wrong and
  the result was fine.

  The interactions screen's Clear also left the route and the infusion length behind, so
  emptying the form could leave an infusion length box with no route chosen for it to belong
  to.

  Worth recording about the tests rather than the code: the first version of the Clear test
  passed against the unfixed code, because the example it filled the form from sets no route,
  so there was nothing to leave behind. The second version caught the route and still missed
  the length, because the length's box is only rendered once a route is chosen, so checking
  that it was absent said nothing. Both halves are now exercised by choosing a route, clearing,
  and choosing a route again; dropping either line of the fix now fails with the stale value
  printed.

* **F-234. The FHIR reader never asked whose results it was reading.** Nothing looked at
  ``Observation.subject`` in either direction, so a bundle holding two people's results was read
  as one patient's record and the second person's creatinine was offered for acceptance with
  nothing saying it was not theirs. A result belonging to somebody not in the bundle at all was
  offered the same way. For a tool whose whole job is to take values into a patient's record,
  that is the worst class of fault on this list: a correct number about the wrong person.

  Three rules now, and the difference between them matters:

  * **More than one patient in the bundle**: the whole file is refused. Not "take the first
    one": nothing in the file says which of them the reader meant, and guessing is the fault.
  * **A resource naming a different patient**: not offered, and listed under what was not read,
    naming the patient it does belong to.
  * **A resource naming nobody**: offered, with a warning on the value itself. R4 allows the
    subject to be left out, so refusing it would reject legal FHIR; accepting it silently is
    what must not happen.

  Both reference forms count as the same patient, "p1" and "Patient/p1", and
  ``AllergyIntolerance`` is read too, which names its patient in ``patient`` rather than
  ``subject``.

  Every fixture in the tests omitted the subject, which is legal but not what a real extract
  looks like, and is how a field nothing read came to look covered. They now carry one, and a
  test builds the other two cases on purpose. All four parts of the fix were checked by breaking
  them one at a time.

  Separately, the import review said "1 line in this file was not used" when the PDF reader had
  skipped fifty: the list it counts holds one entry per thing skipped, and that reader writes
  one entry per page covering every line on it. The sentence now describes what it counts, and
  each entry still carries its own count where it has one.

* **F-235. A refusal in the import review spoke pint's notation.** A lab value in the wrong
  kind of unit was refused with "unit 'cm' is not a [substance] / [length] ** 3", in the column
  a pharmacist is meant to act on. ``Dimension.value`` is the right string for checking a
  quantity and the wrong one for a person. It now says what the field is and what the app takes
  it in: "unit 'cm' cannot be a serum creatinine, which this app takes in µmol/L". The unit is
  spelled for a reader in a second table, because vp_ingest and vp_reporting are the same layer
  and cannot share a formatter, and a test keeps the two spellings of each unit in step.

* **F-236. Compare ignored the measured levels.** The screen read ``data.headline``, the
  population prediction, and never ``data.tdm.headline_after``. So two runs differing only in
  the levels taken from the patient compared as "Same median", while the exposure the app would
  actually report for them differed several-fold: the entire point of having taken a level. The
  charts had the same gap, drawing the population band for a run whose own result screen draws
  the updated one.

  Both now read what each scenario actually reports. Where only one of the two was updated, the
  screen says so, because a population prediction and a Bayesian update are different kinds of
  answer and comparing them silently would trade one fault for another.

* **F-237. Three faults in the one numeric field every form uses.**

  * ``acceptedBounds`` took the FIRST plausible band while ``rangeProblem`` refuses a value
    failing ANY of them, so with two bands the box accepted values the screen then refused and
    the browser's own check, which exists as the backstop, let them through. It now takes the
    narrowest, which is what the app enforces.
  * A refusal quoted the typed value through ``formatNumber``, which rounds to three
    significant figures, in the same sentence as bounds printed exactly. Typing 50,001 into a
    box capped at 50,000 read "50,000 mg is outside what is physically possible (0.0001 to
    50,000 mg)", which reads as a contradiction.
  * Two bands of one kind sharing a label and a qualifier collided on their React key, so one
    of the two hints was dropped and a duplicate-key error logged.

  Also on the interactions screen: it was the one form of the three without ``noValidate``, so
  the browser's own bubble ("Value must be less than or equal to 100") covered the app's
  refusal, which says what is wrong in the reader's own units.

* **F-238. Four in the shell.**

  * Ctrl or Cmd+K could not close the palette it opens. The handler returns early while a
    modal is open, and the palette is a modal; the shell's own comment beside the toggle said
    it worked. Every other modal still swallows the key, which is the point of that guard.
  * ``labelFor`` matched the path exactly, while React Router matches case-insensitively and
    ignores a trailing slash. So "/Simulate" and "/simulate/" rendered the real screen under a
    tab reading "Page not found", which is what a reader sees in the tab strip, in history and
    in a bookmark.
  * The Admin screen promised "Planned for Phase 0", which shipped weeks ago. Nothing schedules
    it, so it now says no phase has been scheduled rather than naming a finished one.
  * The kept panel width was range-checked on the way in and not on the way out. The resizer
    clamps what it writes, so only a stale or hand-edited value is out of range, which is
    exactly the case: a width of 5,000 gave a panel wider than the window with its own resize
    handle off screen, and no way back.

* **F-239. Four on the doctor and published-model screens.**

  * "Add a measured level" had no cap. The server takes twenty, so the twenty-first was typed
    in full and then refused by Pydantic with a message naming an internal model. The cap is
    now served alongside every other limit and read from there, and the button stops at it. No
    cap at all until the server has said what it is: a fallback number would either invent a
    limit the server does not have or, guessing low, refuse a level it would accept.
  * The footer compared the form against the inputs of the last run, so it read "Nothing
    unsaved" at exactly the moment there was a result worth losing. Nothing on this screen is
    kept at rest (SPEC §12), so a reload throws away the form and the result together.
  * The result heading's route table named three routes and fell back to the raw id, so a
    fourth route would have put "iv_bolus" into a clinical heading. It now falls back to the
    app's plain-words table. The three-route table stays: "oral" belongs in a clinical heading
    and "by mouth" in a column someone skims, and both are wanted.
  * The published-model screen swapped underscores for spaces instead of using that table, so
    it was the one place in the app saying "iv infusion". Its own test asserted that, which is
    why nothing caught it.

* **F-240. Five boxes on the regimen builder stated no range at all.** Dose, number of doses,
  interval, first dose and infusion length were raw inputs on a screen where every other number
  says what it will take, and all five limits were already served. They stay raw rather than
  becoming the shared field, because they sit in a five-column grid with their own labels and
  unit selects; what they were missing is the range, not the component. The hint list is now
  one component shared with that field rather than a second copy of it.

  The dose box carries its own unit select, and the server states that band in milligrams.
  Printed as served it would have put "0.0001 to 50,000 mg" under a box holding micrograms and,
  worse, bounded a microgram value by milligram numbers: 50,000 mcg is 50 mg, well inside the
  real limit, so the browser would have refused valid doses. The band is converted into
  whichever unit the box is showing.

  The infusion box asks in hours and the only served limit was in minutes, so that range is now
  served in hours too rather than converted on the screen, which is what F-228 was about.

* **F-241. A printed report of a run with measured levels led with the prediction it replaced.**
  The first table sat under a bare "Results" heading, so a reader took it as the answer and
  stopped, while the numbers the run actually reports are further down. The heading now names
  which table it is, and says where the reported numbers are.

  The measured concentrations themselves appeared nowhere on the sheet, only the count of them.
  That is the input the whole update rests on, and a printed record without it cannot be checked
  against the lab report it came from.

* **F-242. The 44 px touch-target rule applied to nothing.** It sat in ``@layer components``,
  where a Tailwind utility beats it, and every element it names carries one. On a phone the
  menu's links were 32 px (``min-h-8``), the radio and checkbox labels 24 to 28 px (``min-h-7``,
  ``min-h-target``) and a fold's summary 41 px. F-182 recorded the nav links and was ticked
  Fixed; the rule it added never took effect on any of them.

  The block is now in no layer, which is what a floor under a whole class of controls has to be,
  and still behind ``@media (pointer: coarse)`` so a mouse keeps the denser sizes.

  The existing phone tests set the viewport and not ``hasTouch``, so ``(pointer: coarse)`` never
  matched and they passed for months against a rule that did nothing. The new spec sets both,
  measures every control the floor names on five screens, and checks the mouse case too.

* **F-243. The validation screen's own file header was a month out of date.** It said "three
  midazolam intravenous arms", naming a date, after a second route and three more arms had been
  added. The page's prose had been written from it, which is how F-230 happened. The header no
  longer states how many arms there are or which routes: that is read off the response, where
  it cannot go stale.

* **F-244. Eight boxes printed a range they would refuse.** A box with ``positive`` refuses 0
  with "must be more than 0", and printed the served band underneath it as "Accepted here: 0 to
  130 years". The box contradicted itself, and a reader who followed the printed range was
  refused. The server states magnitude and not any one box's rule, so the field now marks a
  plausible band whose low is 0 and prints "more than 0 to 130 years".

* **F-245. Each box on the doctor screen bounded its own value and nothing bounded the
  combination.** 10 doses a day apart is inside every band on the form and 240 hours of
  simulation, which the server refuses; 200 doses a day apart is 4,800 hours. The refusal came
  after the click, from the server, when the form had everything it needed to say so while it
  was being filled in.

  The span is the server's own arithmetic:

      tau  = the interval, or the observation window for a single dose
      tail = the observation window if tau is shorter than it, else tau
      span = tau x (doses - 1) + tail + infusion duration

  The observation window is now served alongside the other limits rather than written down on
  the screen a second time, and the form warns and turns the button off, like every other
  problem on it. Checked against the real server at the boundary: 223 hours is accepted and
  draws no warning, 240 hours is refused and the server names the same 240 hours back. The
  screen refuses nothing the server would take.

* **F-246. The login landing page had no test at all.** Noted, not fixed: with no login server
  configured it navigates Home, which is right, and nothing on it is wrong. It is the one route
  in the app with no coverage, so a change to the login code could break it silently.

* **F-247. A second comment stating which validation group is currently accepted.** Same trap as
  F-243, in the file the screen reads its types from. Reworded to state the rule; the outcome
  is read off the response.

* **F-248. Engine refusals reached the reader as engine-speak.** Three separate faults in one
  sentence, all on the whole-body route:

  * A liver clearance of zero came back as **"simulation failed: medianmedian must be a
    positive Quantity"**. Each pattern that strips pydantic's apparatus also ate the whitespace
    around it, and pydantic puts the field path and the message on separate lines, so removing
    the noise between them ran the two together. They are now separated, the dotted path is
    spelled as the screen labels it, and the validator no longer repeats its own field name or
    names a Python type.
  * **"blood: plasma ratio must be > 0, got 0.0 dimensionless"**: a rule that put a space after
    every colon split the engine's own name, and the arithmetic notation and pint's unit word
    are not what a reader writes or sees. The colon rule is gone, which was only there because
    the noise patterns ate the space after "simulation failed:", and "must be > 0, got X" is
    restated as "must be above zero; you entered X".
  * **"simulation failed"** for a value the model will not take. Nothing failed; nothing ran.
    It sent the reader looking for a broken app instead of at the box they had just typed in.
    A ValueError is now "this cannot be simulated as entered", an ArithmeticError still says the
    simulation failed.

  And a general class names only its own field, so both of the request's log-normal
  distributions refused with a bare "median". Each is named where it is built.

* **F-249. Whole-body boxes printed a zero the engine refuses.** Seven boxes on that screen feed
  values the engine divides by and none declared itself positive, so each printed "Accepted
  here: 0 to X" under a box whose zero would be refused. Same shape as F-244, on the screen
  F-244 did not reach.

  Which of the seven was settled by putting every one to the real engine, not by reading the
  code. It refuses a fraction unbound, a blood:plasma ratio, a liver clearance median and any
  Kp of zero. It **accepts** a GFR, a renal secretion clearance and a reabsorbed fraction of
  zero, which are anuria, no active secretion and no reabsorption: marking those three would
  have refused real input, which is worse than the fault. Five boxes marked, two left alone, and
  the test fails in both directions.

* **F-250. "1 other line(s) not read".** The only place in the app writing a plural that way.
  The count itself was checked against the sample report and is right.

* **F-251. A safety warning whose only marker was a dingbat.** The measured-level warnings on
  the doctor screen and the interaction warnings beside them were drawn as a plain amber list
  led by a bare "⚠". `docs/DESIGN_SYSTEM.md` says a semantic colour always carries an icon and
  a word, and these had neither: U+26A0 is a text glyph, not the app's icon set, and screen
  readers disagree about it (VoiceOver reads "warning", NVDA often reads nothing), so for some
  readers a clinical warning was colour alone, against SPEC §11.2. The warning that matters
  most here is the one saying a measured level sits several assay SDs from the fitted curve,
  which asks the reader to check its timing and its units.

  Both lists are now the app's own notice, which carries the word, as the course-span warning
  does. The other places using a semantic text colour were checked and left: each either has
  `role="alert"` or `role="status"`, or says its state in the words ("Unsaved changes", "X years
  cannot be an age", "dose not entered"), so none of them is colour alone. The evidence badge
  keeps its glyph because it is followed by the word "Disputed".
