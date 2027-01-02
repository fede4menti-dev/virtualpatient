import {
  useEffect,
  useRef,
  useState,
  type ChangeEvent,
  type KeyboardEvent,
} from "react";
import {
  buildPatient,
  importDocument,
  type Candidate,
  type DecisionIn,
  type ImportRequest,
  type ImportResponse,
  type ReviewedPatient,
} from "../sim/ingestApi";
import { rangeProblem, rangeText } from "../ui/Field";
import {
  formatCount,
  formatExact,
  formatNumber,
  formatUnit,
  unitsInText,
} from "../ui/format";
import { useKept } from "../shell/keptState";
import { useRanges } from "../shell/useRanges";
import { PdfPages } from "../ui/PdfPages";
import { TableScroller } from "../ui/TableScroller";

/**
 * Document Import Review (SPEC §5, §11.3 item 3): upload, then accept, edit or reject every
 * field. Conflicts sit at the top. "Use reviewed values" stays disabled until every critical
 * field has a decision and each conflict keeps at most one value; the server checks again.
 */

/** The decisions, as text, so a change after an apply can be noticed. */
function decisionStamp(choices: Record<string, Choice>): string {
  return Object.entries(choices)
    .sort(([a], [b]) => a.localeCompare(b))
    .map(([id, c]) => `${id}:${c.action}:${c.value}:${c.unit}:${c.reason}`)
    .join("|");
}

const LABEL: Record<string, string> = {
  sex: "Sex",
  birth_date: "Date of birth",
  creatinine: "Serum creatinine",
  weight: "Weight",
  height: "Height",
  allergy: "Allergy",
  medication: "Medication",
  condition: "Condition",
};

/**
 * The served range field that judges each kind of value, where one exists.
 *
 * An edited value had no check of any kind: a creatinine of 999,999 umol/L typed into the
 * review went straight into the form and the audit entry, and the only range check in the
 * whole path was the one the extractor ran on the file's own value
 * (docs/FAULT_LIST.md F-017).
 */
const RANGE_FIELD: Record<string, string> = {
  creatinine: "serum_creatinine",
  weight: "weight",
  height: "height",
};

type Choice = {
  action: "accept" | "edit" | "reject";
  value: string;
  unit: string;
  reason: string;
};

const today = () => new Date().toISOString().slice(0, 10);

/**
 * The longest staleness threshold this screen accepts, in days.
 *
 * Ten years. A threshold beyond that turns the check off without saying so, which is what
 * 999,999,999,999 days did (docs/FAULT_LIST.md F-157). It is a setting of this screen, not a
 * clinical claim about how long a value stays useful.
 */
const MAX_STALE_DAYS = 3650;

/**
 * A locator a reader can act on, with the exact one kept beside the excerpt.
 *
 * The column read "page 1, box (72.02,118.3,180.5,129.4)": four PDF points, of no use to
 * anyone checking the page (docs/FAULT_LIST.md F-156). The page is what a reader needs; the
 * box is for a bug report.
 */
export function readableLocator(locator: string): string {
  const box = /^page (\d+), box \(([\d.,\s-]+)\)$/.exec(locator);
  if (!box) return locator;
  const top = Number(box[2]!.split(",")[1]);
  return Number.isFinite(top)
    ? `page ${box[1]}, about ${formatNumber(Math.round(top))} points down`
    : `page ${box[1]}`;
}

type Kind = ImportRequest["kind"];

const kindOf = (name: string): Kind => {
  const n = name.toLowerCase();
  return n.endsWith(".csv") ? "csv" : n.endsWith(".pdf") ? "pdf" : "fhir";
};

/** A PDF goes to the server as base64; FHIR and CSV go as text. */
const readFile = (blob: Blob, kind: Kind) =>
  kind !== "pdf"
    ? blob.text()
    : new Promise<string>((resolve, reject) => {
        const r = new FileReader();
        r.onload = () => resolve(String(r.result).split(",", 2)[1] ?? "");
        r.onerror = () =>
          reject(r.error ?? new Error("could not read the file"));
        r.readAsDataURL(blob);
      });

const EXAMPLES = [
  { name: "made-up-patient.fhir.json", label: "Load made-up FHIR file" },
  { name: "made-up-lab-report.pdf", label: "Load made-up lab report (PDF)" },
] as const;

/** Every check says its level in words, never by colour alone (brief §6.2). */
/** Jump buttons shown per conflict; the rest are reached in the table. */
const CONFLICT_JUMPS = 6;

/** What vp_ingest.pdf_text.MAX_BYTES allows, so the refusal happens before the upload. */
const MAX_FILE_BYTES = 10_000_000;

const SEVERITY_WORD = {
  blocking: "Blocking",
  warning: "Warning",
  info: "Note",
} as const;

export function ImportReview({
  onBuilt,
}: {
  onBuilt: (p: ReviewedPatient) => void;
}) {
  const ranges = useRanges();
  // Kept across tab switches and nav: the panel unmounts with its tab, and a half-finished
  // review used to vanish without a word (docs/FAULT_LIST.md F-072). In memory only, like
  // every other kept form: nothing a patient typed reaches the browser's storage (SPEC §12).
  const [file, setFile] = useKept<{
    name: string;
    kind: Kind;
    content: string;
  } | null>("import.file", null);
  const [refDate, setRefDate] = useKept("import.refDate", today());
  const [stale, setStale] = useKept("import.stale", "");
  const [result, setResult] = useKept<{
    req: ImportRequest;
    data: ImportResponse;
  } | null>("import.result", null);
  const [choices, setChoices] = useKept<Record<string, Choice>>(
    "import.choices",
    {},
  );
  const [message, setMessage] = useState<string | null>(null);
  const [focusRow, setFocusRow] = useState(0);
  const rows = useRef(new Map<number, HTMLTableRowElement>());
  // One read at a time, and only the newest answer counts. Pressing Read file twice used to
  // start two reads, and whichever finished last was shown, newer or not.
  const [reading, setReading] = useState(false);
  const readSeq = useRef(0);
  // The decisions the applied patient was built from, so a changed decision marks it stale.
  const [panelOpen, setPanelOpen] = useKept("import.panelOpen", false);
  const [builtWith, setBuiltWith] = useKept<string | null>(
    "import.builtWith",
    null,
  );

  // Decisions that have not been applied are lost on a reload or a Back; the browser's own
  // prompt is the only way to warn before the page goes (F-072).
  const unapplied =
    Object.keys(choices).length > 0 && builtWith !== decisionStamp(choices);
  useEffect(() => {
    if (!unapplied) return;
    const warn = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [unapplied]);

  const load = (name: string, content: string) => {
    const reviewed = Object.keys(choices).length;
    if (
      reviewed > 0 &&
      !window.confirm(
        `Discard ${reviewed} reviewed value${reviewed === 1 ? "" : "s"} and read ${name} instead?`,
      )
    )
      return;
    setFile({ name, kind: kindOf(name), content });
    setResult(null);
    setChoices({});
    setBuiltWith(null);
    setMessage(null);
  };

  const onFile = (e: ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0];
    if (!f) return;
    // The server reads at most 10 MB. Sending more meant 3 s of base64, a 27 MB upload and
    // then "String should have at most 13333337 characters" (F-071).
    if (f.size > MAX_FILE_BYTES) {
      setMessage(
        `${f.name} is ${formatNumber(f.size / 1_000_000, 1)} MB. ` +
          `This screen reads files up to ${MAX_FILE_BYTES / 1_000_000} MB.`,
      );
      e.target.value = "";
      return;
    }
    void readFile(f, kindOf(f.name)).then(
      (t) => load(f.name, t),
      () => setMessage(`Could not read ${f.name}.`),
    );
  };

  const onImport = async () => {
    if (!file) return setMessage("Choose a file first.");
    if (stale === "")
      return setMessage("Enter how old a value can be before it is flagged.");
    const days = Number(stale);
    // Bounded: 999,999,999,999 days was accepted and every staleness warning simply
    // disappeared, and 0 days made the check fire on a value measured the same morning
    // (docs/FAULT_LIST.md F-157). Ten years is longer than any clinical value stays useful.
    if (!Number.isInteger(days) || days < 1 || days > MAX_STALE_DAYS)
      return setMessage(
        `How old a value can be is a whole number of days, 1 to ${formatCount(MAX_STALE_DAYS)}.`,
      );
    if (refDate.trim() === "")
      return setMessage(
        "Enter the assessment date, so ages can be worked out.",
      );
    if (Number.isNaN(Date.parse(refDate)))
      return setMessage(
        "The assessment date is not a date this screen can read.",
      );
    // A date in the future made every value "2,912,108 days old" (F-157). The assessment is
    // when the patient was seen, which cannot be after today.
    if (Date.parse(refDate) > Date.parse(today()))
      return setMessage(
        `The assessment date cannot be in the future. Today is ${today()}.`,
      );
    if (reading) return;
    const req: ImportRequest = {
      filename: file.name,
      kind: file.kind,
      content: file.content,
      reference_date: refDate,
      stale_after_days: days,
    };
    const mine = ++readSeq.current;
    setReading(true);
    setMessage(`Reading ${file.name}...`);
    const out = await importDocument(req);
    if (mine !== readSeq.current) return; // a newer read is in flight
    setReading(false);
    if (!out.ok) return setMessage(out.message);
    setResult({ req, data: out.data });
    setChoices({});
    setBuiltWith(null);
    setMessage(null);
  };

  /** Put a row back to "not reviewed", dropping whatever was typed into its edit (F-160). */
  const clear = (c: Candidate) =>
    setChoices((o) => {
      const { [c.id]: _gone, ...rest } = o;
      return rest;
    });
  const set = (c: Candidate, patch: Partial<Choice>) =>
    setChoices((o) => ({
      ...o,
      [c.id]: {
        ...(o[c.id] ?? {
          action: "accept",
          value: c.value,
          unit: c.unit ?? "",
          reason: "",
        }),
        ...patch,
      },
    }));

  const open: string[] = [];
  if (result) {
    if (result.data.candidates.length === 0)
      open.push("this file gave no values to review");
    for (const c of result.data.candidates) {
      if (c.critical && !choices[c.id])
        open.push(`${LABEL[c.name]} (${c.id}) not reviewed`);
      // An edit is a changed clinical value: the audit entry must say why, or it records
      // {before, after, reason: ""} and nobody can tell what happened (F-073).
      const ch = choices[c.id];
      if (ch?.action === "edit") {
        if (ch.reason.trim() === "")
          open.push(`${LABEL[c.name]} (${c.id}) edited without a reason`);
        if (ch.value.trim() === "")
          open.push(`${LABEL[c.name]} (${c.id}) edited to an empty value`);
        // The same check the form's own boxes run, so a slipped keystroke is caught here
        // rather than being carried into the simulation and the audit entry (F-017).
        const field = RANGE_FIELD[c.name];
        const hints = field ? (ranges[field] ?? []) : [];
        if (hints.length > 0 && ch.value.trim() !== "") {
          const n = Number(ch.value);
          if (!Number.isFinite(n))
            open.push(
              `${LABEL[c.name]} (${c.id}) edited to "${ch.value.trim()}", which is not a number`,
            );
          else {
            const bad = rangeProblem(ch.value, hints);
            if (bad)
              open.push(
                // The typed number exactly as typed: rounding it to three figures would
                // print 999,999 as "1,000,000", a different number from the one refused.
                `${LABEL[c.name]} (${c.id}) edited to ${formatExact(n)}` +
                  `${ch.unit ? ` ${formatUnit(ch.unit)}` : ""}, which is outside ` +
                  `${bad.kind === "plausible" ? "what this app accepts here" : `the ${bad.label.toLowerCase()}`}: ` +
                  `${rangeText(bad)}`,
              );
          }
        }
      }
      // A value the server will refuse: accepting it here only buys a 422 later (F-069).
      const blocking = c.issues.filter((i) => i.severity === "blocking");
      if (blocking.length > 0 && choices[c.id]?.action === "accept")
        open.push(
          `${LABEL[c.name]} (${c.id}) cannot be accepted as it is: ` +
            `${blocking[0]!.message}. Edit it or reject it.`,
        );
    }
    for (const x of result.data.conflicts) {
      const kept = x.candidate_ids.filter(
        (id) => choices[id] && choices[id]!.action !== "reject",
      );
      if (kept.length > 1 || x.candidate_ids.some((id) => !choices[id]))
        open.push(`conflict on ${LABEL[x.name]}: keep one value`);
    }
  }

  const cands = result?.data.candidates ?? [];
  const reviewed = cands.filter((c) => choices[c.id]).length;
  const inConflict = new Set(
    result?.data.conflicts.flatMap((x) => x.candidate_ids) ?? [],
  );
  const goRow = (i: number) => {
    const n = Math.max(0, Math.min(cands.length - 1, i));
    setFocusRow(n);
    const row = rows.current.get(n);
    row?.focus();
    // A pinned PDF viewer can cover a row the browser thinks is in view: move it below.
    const viewer = row
      ?.closest("[data-testid=import-review]")
      ?.querySelector(".vp-pdf-viewer");
    if (row && viewer) {
      const under =
        viewer.getBoundingClientRect().bottom - row.getBoundingClientRect().top;
      if (under > 0) window.scrollBy(0, -under - 8);
    }
  };
  /** Review by keyboard (brief §8 item 3): J and K move, A accepts, E edits, R rejects. */
  const onRowKey = (
    e: KeyboardEvent<HTMLTableRowElement>,
    i: number,
    c: Candidate,
  ) => {
    if (e.target !== e.currentTarget || e.altKey || e.ctrlKey || e.metaKey)
      return;
    const k = e.key.toLowerCase();
    if (k === "j" || e.key === "ArrowDown") goRow(i + 1);
    else if (k === "k" || e.key === "ArrowUp") goRow(i - 1);
    else if (k === "a") {
      set(c, { action: "accept" });
      goRow(i + 1);
    } else if (k === "r") {
      set(c, { action: "reject" });
      goRow(i + 1);
    } else if (k === "e") {
      set(c, { action: "edit" });
      window.setTimeout(() => {
        const box = document.getElementById(`edit-value-${c.id}`);
        if (!(box instanceof HTMLInputElement)) return;
        box.focus();
        // select, not just focus: the caret landed after the number, so a typed correction
        // was appended to the value being corrected.
        box.select();
      }, 0);
    } else return;
    e.preventDefault();
  };

  const pages = result?.data.pages ?? [];
  const selected = pages.length ? (cands[focusRow]?.id ?? null) : null;

  const onBuild = async () => {
    if (!result) return;
    const ds: DecisionIn[] = Object.entries(choices).map(([id, c]) => ({
      candidate_id: id,
      action: c.action,
      ...(c.action === "edit"
        ? { value: c.value, unit: c.unit || undefined }
        : {}),
      reason: c.reason,
    }));
    const out = await buildPatient(result.req, ds);
    if (!out.ok) return setMessage(out.message);
    setMessage(null);
    setBuiltWith(decisionStamp(choices));
    onBuilt(out.data);
  };

  return (
    <details
      className="vp-fold vp-panel px-4 py-1"
      data-testid="import"
      // Open across a tab switch while a review is in progress: the panel used to come back
      // collapsed and looked as though the work had been thrown away (F-072).
      open={panelOpen}
      onToggle={(e) => setPanelOpen((e.target as HTMLDetailsElement).open)}
    >
      <summary className="font-semibold">
        Import from a patient file (optional): lab report PDF, FHIR R4 JSON or
        CSV labs
      </summary>
      <div className="mt-2 space-y-3">
        <p className="text-sm">
          Nothing from the file is used until you review it. Demo only: use
          made-up files, never real patient data. CSV columns: loinc, value,
          unit, date.
        </p>
        <p className="text-sm">
          PDF: text-based lab reports only. A scan or photo has no text to read
          (that needs OCR, which is not built yet). The reader looks only for
          serum creatinine, weight, height, sex and date of birth, and shows
          where on the page it found each one.
        </p>
        <div className="flex flex-wrap items-end gap-3">
          <label className="block text-sm">
            File
            <input
              type="file"
              accept=".pdf,.json,.csv,application/pdf,application/json,text/csv"
              onChange={onFile}
              className="mt-1 block"
            />
          </label>
          {EXAMPLES.map((x) => (
            <button
              key={x.name}
              type="button"
              className="vp-btn"
              onClick={() =>
                void fetch(`/examples/${x.name}`)
                  .then((r) => r.blob())
                  .then((b) => readFile(b, kindOf(x.name)))
                  .then(
                    (t) => load(x.name, t),
                    () => setMessage(`Could not load ${x.name}.`),
                  )
              }
            >
              {x.label}
            </button>
          ))}
          <label className="block text-sm">
            Assessment date
            <input
              type="date"
              required
              max={today()}
              value={refDate}
              onChange={(e) => setRefDate(e.target.value)}
              className="mt-1 block vp-input"
            />
          </label>
          {/* This box is a setting of this screen, not a measurement, so no source states a
              range for it: what it accepts is said under it all the same (F-093). */}
          <label className="block text-sm">
            Flag values older than (days){" "}
            {/* Marked, and left empty: how old is too old is a clinical judgement, and the
                specification forbids a plausible-sounding default for one
                (docs/FAULT_LIST.md F-176, SPEC rule 6). */}
            <span className="text-ink-2">(needed)</span>
            <input
              type="number"
              min="1"
              max={String(MAX_STALE_DAYS)}
              step="1"
              required
              value={stale}
              onChange={(e) => setStale(e.target.value)}
              className="mt-1 block w-32 vp-input"
              aria-describedby="stale-hint"
            />
            <span id="stale-hint" className="mt-1 block text-ink-2">
              1 to {formatCount(MAX_STALE_DAYS)} whole days. A value older than
              this is marked as old; it is never dropped or changed.
            </span>
          </label>
          <button
            type="button"
            className="vp-btn vp-btn-primary"
            disabled={reading}
            aria-busy={reading || undefined}
            onClick={() => void onImport()}
          >
            {reading ? "Reading file..." : "Read file"}
          </button>
        </div>
        {file && <p className="text-sm">Loaded: {file.name}</p>}
        {message && (
          <p
            role="alert"
            className="vp-notice vp-tone-danger"
            data-urgency="Action needed"
            data-testid="import-message"
          >
            {message}
          </p>
        )}
        {result && (
          <div className="space-y-3" data-testid="import-review">
            {result.data.conflicts.length > 0 && (
              <div
                className="vp-notice vp-tone-caution"
                data-urgency="Caution"
                data-testid="import-conflicts"
              >
                <p className="font-semibold">
                  Conflicts: keep one value for each
                </p>
                <ul className="text-sm">
                  {result.data.conflicts.map((x) => (
                    <li key={x.name}>
                      {LABEL[x.name]}: {unitsInText(x.message)}{" "}
                      {/* At most a handful of jump buttons: one per value turned a conflict
                          over hundreds of readings into hundreds of buttons (F-070). */}
                      {x.candidate_ids.slice(0, CONFLICT_JUMPS).map((id) => (
                        <button
                          key={id}
                          type="button"
                          className="mr-2 inline-flex min-h-target min-w-target items-center justify-center font-mono text-accent underline underline-offset-2"
                          aria-label={`Go to row ${id}`}
                          onClick={() =>
                            goRow(cands.findIndex((c) => c.id === id))
                          }
                        >
                          {id}
                        </button>
                      ))}
                      {x.candidate_ids.length > CONFLICT_JUMPS && (
                        <span className="text-ink-2">
                          and {x.candidate_ids.length - CONFLICT_JUMPS} more in
                          the table below
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <div className="space-y-1" data-testid="import-progress">
              <p role="status" className="text-sm font-semibold">
                {reviewed} of {cands.length} reviewed
              </p>
              <div className="vp-meter" aria-hidden="true">
                <span
                  style={{
                    width: `${cands.length ? (100 * reviewed) / cands.length : 0}%`,
                  }}
                />
              </div>
              <p className="text-sm text-ink-2">
                Keyboard: focus a row, then <kbd className="vp-kbd">J</kbd> and{" "}
                <kbd className="vp-kbd">K</kbd> move,{" "}
                <kbd className="vp-kbd">A</kbd> accepts,{" "}
                <kbd className="vp-kbd">E</kbd> edits,{" "}
                <kbd className="vp-kbd">R</kbd> rejects.
              </p>
            </div>
            <div className="space-y-3">
              {pages.length > 0 && (
                <PdfPages
                  document={result.data.document}
                  pages={pages}
                  candidates={cands}
                  label={(c) => LABEL[c.name] ?? c.name}
                  selected={selected}
                  onSelect={(id) => goRow(cands.findIndex((c) => c.id === id))}
                />
              )}
              {/* Said where the values are, not only in a folded list below the table: a
                  reader comparing the file with the screen had no way to know a line had
                  been dropped (docs/FAULT_LIST.md F-159). */}
              {result.data.unread.length > 0 && (
                <p
                  role="status"
                  className="vp-notice vp-tone-caution text-sm"
                  data-testid="import-unread-note"
                >
                  {/* Notes, not lines. These are one entry per thing skipped, and the PDF
                      reader writes one entry per PAGE covering every line it did not read, so
                      a note reading "page 1: 50 other line(s) not read" was announced here as
                      "1 line in this file was not used" (F-234). Each entry carries its own
                      count where it has one, which is the only place a real number exists. */}
                  {result.data.unread.length === 1
                    ? "One thing in this file was not used."
                    : `${formatCount(result.data.unread.length)} things in this file were not used.`}{" "}
                  Every one is listed under "Not used from this file", below the
                  table, with how many lines it covers where it covers more than
                  one. Nothing was changed in the file.
                </p>
              )}
              <TableScroller label="the Accept, Edit and Reject column">
                <table className="w-full min-w-[42rem] text-sm">
                  <caption className="text-left font-semibold">
                    Fields found in {result.data.document}
                  </caption>
                  <thead>
                    <tr>
                      <th scope="col" className="pl-2 text-left">
                        Field
                      </th>
                      <th scope="col" className="text-left">
                        Value
                      </th>
                      <th scope="col" className="text-left">
                        Where
                      </th>
                      <th scope="col" className="text-left">
                        Checks
                      </th>
                      <th scope="col" className="text-left">
                        Decision
                      </th>
                    </tr>
                  </thead>
                  <tbody>
                    {result.data.candidates.map((c, i) => {
                      const ch = choices[c.id];
                      return (
                        <tr
                          key={c.id}
                          ref={(el) => {
                            if (el) rows.current.set(i, el);
                          }}
                          tabIndex={i === focusRow ? 0 : -1}
                          onFocus={(e) =>
                            e.target === e.currentTarget && setFocusRow(i)
                          }
                          onKeyDown={(e) => onRowKey(e, i, c)}
                          aria-label={`${LABEL[c.name] ?? c.name} ${c.value} ${c.unit ?? ""}, ${ch ? `${ch.action}ed` : "not reviewed"}${inConflict.has(c.id) ? ", in conflict" : ""}`}
                          className={`vp-review-row border-t border-line align-top ${inConflict.has(c.id) ? "vp-review-conflict" : ""}`}
                          data-selected={c.id === selected}
                          data-testid={`cand-${c.id}`}
                          data-decision={ch?.action ?? "none"}
                          data-candidate={c.id}
                        >
                          <th
                            scope="row"
                            className="py-1 pr-2 pl-2 text-left font-normal"
                          >
                            {LABEL[c.name] ?? c.name}
                            {c.critical && (
                              <span className="block text-xs font-semibold">
                                needed
                              </span>
                            )}
                            {inConflict.has(c.id) && (
                              <span className="block text-xs font-semibold text-warning">
                                in conflict
                              </span>
                            )}
                            <span className="block text-xs">{c.id}</span>
                          </th>
                          <td className="pr-2">
                            {/* The app's one spelling of the unit: this column printed the
                                file's "umol/L" next to a form saying "µmol/L" for the same
                                quantity (docs/FAULT_LIST.md F-156). The file's own spelling
                                is kept in the excerpt below, where it belongs. */}
                            {c.value} {c.unit ? formatUnit(c.unit) : ""}
                            {c.observed_on && (
                              <span className="block text-xs whitespace-nowrap">
                                dated {c.observed_on}
                              </span>
                            )}
                          </td>
                          <td className="pr-2">
                            <details className="vp-fold">
                              <summary>
                                <span className="grid">
                                  <span>{readableLocator(c.locator)}</span>
                                  <span className="text-xs font-normal text-ink-2">
                                    Confidence {c.confidence}
                                  </span>
                                </span>
                              </summary>
                              <code className="block break-all text-xs">
                                {c.excerpt}
                              </code>
                              {readableLocator(c.locator) !== c.locator && (
                                <span className="block text-xs text-ink-2">
                                  Exactly: {c.locator}
                                </span>
                              )}
                              <span className="text-xs">
                                {c.extraction}, confidence {c.confidence}
                                {c.code ? `, code ${c.code}` : ""}
                              </span>
                            </details>
                          </td>
                          <td className="pr-2">
                            <ul>
                              {c.issues.map((i) => (
                                <li
                                  key={i.code}
                                  className={
                                    i.severity === "blocking"
                                      ? "font-semibold text-critical"
                                      : ""
                                  }
                                >
                                  {SEVERITY_WORD[i.severity]}: {i.message}
                                </li>
                              ))}
                            </ul>
                          </td>
                          <td>
                            <div
                              role="radiogroup"
                              aria-label={`Decision for ${c.id}`}
                              className="flex flex-col xl:flex-row xl:gap-3"
                            >
                              {(["accept", "edit", "reject"] as const).map(
                                (a) => {
                                  const word =
                                    a === "accept"
                                      ? "Accept"
                                      : a === "edit"
                                        ? "Edit"
                                        : "Reject";
                                  return (
                                    <label
                                      key={a}
                                      className="flex min-h-target items-center gap-1"
                                    >
                                      <input
                                        type="radio"
                                        className="h-4 w-4"
                                        name={`d-${c.id}`}
                                        // Five rows of a bare "Accept" tell a screen
                                        // reader nothing about which value it accepts.
                                        aria-label={`${word} ${c.id}, ${
                                          LABEL[c.name] ?? c.name
                                        }`}
                                        checked={ch?.action === a}
                                        onChange={() => set(c, { action: a })}
                                      />
                                      {word}
                                    </label>
                                  );
                                },
                              )}
                            </div>
                            {ch?.action === "edit" && (
                              <div
                                className="mt-1 grid gap-1"
                                // Escape cancels the edit and puts the row back to "not
                                // reviewed", returning focus to the Edit control: there was
                                // no way to change one's mind from the keyboard
                                // (docs/FAULT_LIST.md F-160).
                                onKeyDown={(e) => {
                                  if (e.key !== "Escape") return;
                                  e.preventDefault();
                                  e.stopPropagation();
                                  clear(c);
                                  requestAnimationFrame(() =>
                                    document
                                      .querySelector<HTMLElement>(
                                        `[name="d-${c.id}"][aria-label^="Edit ${c.id}"]`,
                                      )
                                      ?.focus(),
                                  );
                                }}
                              >
                                <label className="grid text-xs">
                                  New value
                                  <input
                                    id={`edit-value-${c.id}`}
                                    aria-label={`New value for ${c.id}`}
                                    value={ch.value}
                                    onChange={(e) =>
                                      set(c, { value: e.target.value })
                                    }
                                    className="vp-input w-32"
                                  />
                                </label>
                                {c.unit !== null && (
                                  <label className="grid text-xs">
                                    Unit
                                    <input
                                      aria-label={`New unit for ${c.id}`}
                                      value={ch.unit}
                                      onChange={(e) =>
                                        set(c, { unit: e.target.value })
                                      }
                                      className="vp-input w-32"
                                    />
                                  </label>
                                )}
                                <label className="grid text-xs">
                                  Reason for the change
                                  <input
                                    aria-label={`Reason for ${c.id}`}
                                    value={ch.reason}
                                    onChange={(e) =>
                                      set(c, { reason: e.target.value })
                                    }
                                    className="vp-input w-32"
                                  />
                                </label>
                              </div>
                            )}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </TableScroller>
            </div>
            {result.data.unread.length > 0 && (
              <details className="vp-fold text-sm" open>
                <summary>
                  Not used from this file ({result.data.unread.length})
                </summary>
                <ul>
                  {result.data.unread.map((u) => (
                    <li key={u}>{u}</li>
                  ))}
                </ul>
              </details>
            )}
            {open.length > 0 && (
              <ul className="text-sm" data-testid="import-open">
                {open.map((o) => (
                  <li key={o}>Still open: {o}</li>
                ))}
              </ul>
            )}
            {builtWith !== null && builtWith !== decisionStamp(choices) && (
              <p
                role="status"
                className="vp-notice vp-tone-caution"
                data-urgency="Caution"
                data-testid="import-decisions-changed"
              >
                <strong>
                  A decision has changed since these values were used.
                </strong>{" "}
                The patient fields still hold what was applied before. Press
                "Use reviewed values" again to apply the current decisions.
              </p>
            )}
            <button
              type="button"
              disabled={open.length > 0}
              className="vp-btn vp-btn-primary"
              onClick={() => void onBuild()}
            >
              {builtWith === null
                ? "Use reviewed values"
                : "Use reviewed values again"}
            </button>
          </div>
        )}
      </div>
    </details>
  );
}
