import { Download, Printer } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";

import { BandChart } from "../components/BandChart";
import {
  downloadReport,
  showUnit,
  type ClinicianRequest,
} from "../sim/clinicianApi";
import { useScenarios, type Scenario } from "../state/scenarios";
import { ConfidenceBadge, isGrade } from "../ui/ConfidenceBadge";
import { EmptyState } from "../ui/EmptyState";
import { assumptionSentence } from "../ui/assumptions";
import { routeName } from "../ui/routeNames";
import {
  formatCount,
  formatHours,
  formatNumber,
  formatQuantity,
  tallMan,
} from "../ui/format";

/**
 * Reports (SPEC §11.3 item 10, brief §8.9). A print preview of the latest run on A4 or US
 * Letter, built in the browser from the same result and with the same formatter as the screen,
 * so every number reads exactly as it did there. It shows everything the spec asks a report to
 * carry: patient summary, regimen, results with their ranges, alerts, the grade with its
 * reasons, assumptions, the full citation list and the reproducibility snapshot.
 */

/** Standard paper sizes (ISO 216 A4, ANSI Letter), for the preview and the printed page. */
export const PAPER = {
  a4: { label: "A4", css: "A4", width: "210mm", minHeight: "297mm" },
  letter: {
    label: "US Letter",
    css: "letter",
    width: "8.5in",
    minHeight: "11in",
  },
} as const;
type Paper = keyof typeof PAPER;

/** The printed page's size and margin (the margin is paper layout, not a screen spacing). */
const pageRule = (size: string) => `@page { size: ${size}; margin: 12mm; }`; // tokens-ok: print page margin

function regimenRows(req: ClinicianRequest, drug: string): [string, string][] {
  const rows: [string, string][] = [
    ["Drug", tallMan(drug)],
    ["Route", routeName(req.route)],
    ["Dose", formatQuantity(req.dose.value, req.dose.unit)],
    ["Number of doses", formatCount(req.number_of_doses)],
  ];
  if (req.interval)
    rows.push([
      "Time between doses",
      formatQuantity(req.interval.value, req.interval.unit),
    ]);
  if (req.infusion_duration)
    rows.push([
      "Infusion duration (each dose)",
      formatQuantity(req.infusion_duration.value, req.infusion_duration.unit),
    ]);
  return rows;
}

function Rows({ rows, testId }: { rows: [string, string][]; testId: string }) {
  return (
    <dl
      className="grid grid-cols-[minmax(0,14rem)_minmax(0,1fr)] gap-x-4 gap-y-1"
      data-testid={testId}
    >
      {rows.map(([k, v]) => (
        <div key={k} className="contents">
          <dt className="text-ink-2">{k}</dt>
          <dd className="tabular-nums">{v}</dd>
        </div>
      ))}
    </dl>
  );
}

function H({ children }: { children: string }) {
  return (
    <h3 className="mt-6 border-b border-line-strong pb-1 text-base font-semibold">
      {children}
    </h3>
  );
}

/** The report itself: a sheet of paper, light whatever the screen theme. */
export function ReportSheet({
  scenario,
  paper,
}: {
  scenario: Scenario;
  paper: Paper;
}) {
  const { req, data } = scenario;
  const k = data.kidney;
  const cc = data.clearance_check;
  const s = data.snapshot;
  const size = PAPER[paper];
  const warnings = [...k.flags, ...(data.tdm?.warnings ?? [])];
  const patient: [string, string][] = [
    ["Sex", req.sex === "female" ? "Female" : "Male"],
    [
      "Age",
      req.age.unit === "year"
        ? `${formatNumber(req.age.value)} years`
        : formatQuantity(req.age.value, req.age.unit),
    ],
    [
      "Serum creatinine",
      formatQuantity(req.creatinine.value, req.creatinine.unit),
    ],
    [
      "eGFR",
      `${formatQuantity(k.egfr_ml_min_173, "mL/min/1.73 m²")} (${k.formula})`,
    ],
    ["Checklist", "None of the exclusions apply (confirmed by the user)"],
    ["Body used", data.body_note],
  ];
  const snapshot: [string, string][] = [
    ["Snapshot ID", s.snapshot_id],
    ["Request hash", s.request_hash],
    ["Drug model", s.drug_bundle],
    ["Physiology", s.physiology_bundle],
    ["Equations", s.equations_bundle],
    ["Code commit", s.code_commit],
    ["Solver", s.solver],
    ["Random seed", formatCount(s.seed)],
    ["Simulated patients", formatCount(s.samples)],
  ];

  return (
    <article
      className="vp-light vp-paper"
      style={{ width: size.width, minHeight: size.minHeight }}
      aria-label={`Report preview, ${size.label}`}
      data-testid="report-sheet"
      data-paper={paper}
    >
      <p className="vp-paper-banner" data-testid="report-research">
        Research use only. Not validated for clinical use.
      </p>
      <header className="mt-4 flex flex-wrap items-start justify-between gap-4">
        <div>
          <h2 className="text-xl font-semibold">
            {tallMan(data.drug)} simulation report
          </h2>
          <p className="text-sm text-ink-2">
            Decision support only. Not a prescription. The clinician decides.
          </p>
        </div>
        {isGrade(data.grade) && <ConfidenceBadge grade={data.grade} />}
      </header>

      <H>Why this grade</H>
      <ul
        className="list-disc space-y-1 pl-6"
        data-testid="report-grade-reasons"
      >
        {data.grade_reasons.map((r) => (
          <li key={r.code}>{r.message}</li>
        ))}
      </ul>

      <H>Patient</H>
      <Rows rows={patient} testId="report-patient" />

      <H>Regimen</H>
      <Rows rows={regimenRows(req, data.drug)} testId="report-regimen" />

      <H>{data.tdm ? "Results before the measured levels" : "Results"}</H>
      <p className="text-sm text-ink-2">
        Median, with the 5th to 95th percentile of {formatCount(data.samples)}{" "}
        simulated patients.
        {data.tdm
          ? " This is the population prediction for a patient like this one, before their own measured levels were used. The numbers this run reports are under \u201cUpdate with measured levels\u201d below."
          : ""}
      </p>
      <table className="mt-2 w-full text-sm" data-testid="report-results">
        <thead>
          <tr className="border-b border-line-strong text-left">
            <th scope="col" className="py-1 pr-4">
              Result
            </th>
            <th scope="col" className="py-1 pr-4">
              Median
            </th>
            <th scope="col" className="py-1">
              5th to 95th percentile
            </th>
          </tr>
        </thead>
        <tbody className="tabular-nums">
          {data.headline.map((m) => (
            <tr key={m.name} className="border-b border-line align-top">
              <th scope="row" className="py-1 pr-4 text-left font-normal">
                {m.name}
                <span className="block text-ink-2">{m.explanation}</span>
              </th>
              <td className="py-1 pr-4 whitespace-nowrap">
                {formatNumber(m.p50)} {showUnit(m.unit)}
              </td>
              <td className="py-1 whitespace-nowrap">
                {formatNumber(m.p05)} to {formatNumber(m.p95)}{" "}
                {showUnit(m.unit)}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-sm">{data.peak_note}</p>

      <div className="vp-paper-keep mt-4">
        <BandChart
          title={`${tallMan(data.drug)} plasma concentration (median and 5th to 95th percentile)`}
          times={data.times}
          timeUnit={data.times_unit}
          unit={data.plasma.unit}
          p05={data.plasma.p05}
          p50={data.plasma.p50}
          p95={data.plasma.p95}
          initialLog
        />
      </div>

      <H>Alerts</H>
      <ul className="list-disc space-y-1 pl-6" data-testid="report-alerts">
        {warnings.map((w) => (
          <li key={w}>
            <strong>Check this result:</strong> {w}
          </li>
        ))}
        <li>
          <strong>No safety checks for this drug yet:</strong> QT, organ
          toxicity and dose-limit checks are not built, so no safety alert does
          not mean the regimen is safe.
        </li>
      </ul>

      <H>Notes</H>
      <ul className="list-disc space-y-1 pl-6" data-testid="report-notes">
        {[data.variability, data.renal_note, k.note].map((n) => (
          <li key={n}>{n}</li>
        ))}
        <li data-testid="report-clearance">
          Clearance check: predicted {formatQuantity(cc.predicted_p50, cc.unit)}{" "}
          (5th to 95th percentile {formatNumber(cc.predicted_p05)} to{" "}
          {formatQuantity(cc.predicted_p95, cc.unit)}); observed{" "}
          {formatNumber(cc.observed_mean)} ±{" "}
          {formatQuantity(cc.observed_sd, cc.unit)} (mean ± SD) in{" "}
          {cc.observed_source}. {cc.note}
        </li>
      </ul>

      {data.tdm && (
        <>
          <H>Update with measured levels</H>
          <ul className="list-disc space-y-1 pl-6" data-testid="report-tdm">
            <li>
              {formatCount(data.tdm.n_levels)} measured level
              {data.tdm.n_levels === 1 ? "" : "s"}. {data.tdm.method}
            </li>
            <li>
              Measured:{" "}
              {data.tdm.measured_levels
                .map(
                  (c, i) =>
                    `${formatNumber(c)} ${showUnit("ug/L")} at ${formatHours(
                      data.tdm!.measured_times[i] ?? 0,
                    )} after the first dose`,
                )
                .join("; ")}
              .
            </li>
            <li>
              Clearance before:{" "}
              {formatQuantity(data.tdm.clearance_before.p50, "L/h")} (
              {formatNumber(data.tdm.clearance_before.p05)} to{" "}
              {formatNumber(data.tdm.clearance_before.p95)}).
            </li>
            <li>
              Clearance after:{" "}
              {formatQuantity(data.tdm.clearance_after.p50, "L/h")} (
              {formatNumber(data.tdm.clearance_after.p05)} to{" "}
              {formatNumber(data.tdm.clearance_after.p95)}).
            </li>
            {data.tdm.headline_after.map((m) => (
              <li key={m.name}>
                After update, {m.name}: {formatNumber(m.p50)} {showUnit(m.unit)}{" "}
                ({formatNumber(m.p05)} to {formatNumber(m.p95)})
              </li>
            ))}
          </ul>
        </>
      )}

      <H>Assumptions</H>
      <ul className="list-disc space-y-1 pl-6" data-testid="report-assumptions">
        {/* In words, not as bare codes: on paper "A-0025, A-0026" tells its reader nothing
            (docs/FAULT_LIST.md F-055). The text is generated from docs/MODEL_ASSUMPTIONS.md. */}
        {data.assumptions.map((a) => (
          <li key={a}>{assumptionSentence(a)}</li>
        ))}
      </ul>

      <H>Sources</H>
      <ol
        className="list-decimal space-y-1 pl-6"
        data-testid="report-citations"
      >
        {data.citations.map((c) => (
          <li key={c.key}>
            {c.title} ({c.year}).{" "}
            <span className="font-mono">{c.identifier}</span>
          </li>
        ))}
      </ol>

      <H>Reproducibility snapshot</H>
      <p className="text-sm text-ink-2">
        Running the same snapshot again gives the same numbers.
      </p>
      <dl
        className="mt-1 grid grid-cols-[minmax(0,10rem)_minmax(0,1fr)] gap-x-4 gap-y-1 text-sm"
        data-testid="report-snapshot"
      >
        {snapshot.map(([key, v]) => (
          <div key={key} className="contents">
            <dt className="text-ink-2">{key}</dt>
            <dd className="break-all">
              <code className="font-mono">{v}</code>
            </dd>
          </div>
        ))}
      </dl>

      <footer className="mt-8 border-t border-line-strong pt-2 text-sm">
        Decision support only. Not a prescription. Research use only. Snapshot{" "}
        <code className="font-mono">{s.snapshot_id.slice(0, 12)}</code>
      </footer>
    </article>
  );
}

export function ReportsPage() {
  const { latest } = useScenarios();
  const [paper, setPaper] = useState<Paper>("a4");
  const [status, setStatus] = useState<{
    kind: "working" | "done" | "error";
    text: string;
  } | null>(null);
  const [writing, setWriting] = useState(false);
  const printing = useRef(false);
  // Open at the top of the sheet, not at the scroll position of the page before.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, []);

  if (!latest) {
    return (
      <section aria-labelledby="page-title" className="space-y-4">
        {/* Printing with nothing to report produced a sheet carrying a button and no
            research-use marking at all (docs/FAULT_LIST.md F-139). The page rule is emitted
            here too, and the sheet says what it is. */}
        <style>{pageRule(PAPER[paper].css)}</style>
        <p className="hidden print:block">
          VirtualPatient — research use only. Nothing to report: no simulation
          had been run when this sheet was printed.
        </p>
        <h1
          id="page-title"
          className="text-2xl font-semibold tracking-tight print:hidden"
        >
          Reports
        </h1>
        <EmptyState
          className="print:hidden"
          title="No result to report yet"
          body="Run a simulation first; its report appears here, ready to print. Results are kept for this browser tab only, so a reload clears them."
          action={
            <Link to="/simulate" className="vp-btn vp-btn-primary">
              Go to Simulate
            </Link>
          }
        />
      </section>
    );
  }

  // window.print() blocks until the dialog closes in some browsers and returns at once in
  // others, where three clicks opened three dialogs stacked on each other
  // (docs/FAULT_LIST.md F-145). One at a time, with a short window after it.
  const print = () => {
    if (printing.current) return;
    printing.current = true;
    try {
      window.print();
    } finally {
      // Long enough to swallow a double click, short enough that a second print is never
      // refused for an appreciable time.
      window.setTimeout(() => {
        printing.current = false;
      }, 1000); // literal-ok: interaction guard, not a clinical value
    }
  };

  const download = () => {
    // One at a time: each press started another server run of the same simulation, and
    // nothing on screen said a run was under way (docs/FAULT_LIST.md F-138).
    if (writing) return;
    setWriting(true);
    setStatus({ kind: "working", text: "Preparing the file…" });
    void downloadReport(latest.req).then((o) => {
      setWriting(false);
      if (!o.ok)
        return setStatus({
          kind: "error",
          text: `Could not make the file: ${o.message}`,
        });
      const url = URL.createObjectURL(o.data.blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = o.data.name;
      a.click();
      URL.revokeObjectURL(url);
      setStatus({ kind: "done", text: `Saved as ${o.data.name}.` });
    });
  };

  return (
    <section aria-labelledby="page-title" className="space-y-4">
      {/* The printed page takes this size; the screen preview matches it. */}
      <style>{pageRule(PAPER[paper].css)}</style>
      <div className="space-y-4 print:hidden" data-testid="report-toolbar">
        <h1 id="page-title" className="text-2xl font-semibold tracking-tight">
          Reports
        </h1>
        <p className="max-w-prose text-ink-2">
          Report of the latest simulation, laid out as it will print. Every
          number is written exactly as on the results screen.
        </p>
        <div className="flex flex-wrap items-center gap-4">
          <fieldset className="flex items-center gap-3">
            <legend className="sr-only">Paper size</legend>
            <span aria-hidden="true" className="text-sm font-semibold">
              Paper size
            </span>
            {(Object.keys(PAPER) as Paper[]).map((p) => (
              <label
                key={p}
                className="inline-flex min-h-target items-center gap-1"
              >
                <input
                  type="radio"
                  name="paper"
                  value={p}
                  checked={paper === p}
                  onChange={() => setPaper(p)}
                />
                {PAPER[p].label}
              </label>
            ))}
          </fieldset>
          <button
            type="button"
            className="vp-btn vp-btn-primary"
            onClick={print}
          >
            <Printer aria-hidden="true" size={16} strokeWidth={1.5} />
            Print or save as PDF
          </button>
          <button
            type="button"
            className="vp-btn"
            onClick={download}
            disabled={writing}
            aria-busy={writing || undefined}
          >
            <Download aria-hidden="true" size={16} strokeWidth={1.5} />
            {writing
              ? "Preparing the file…"
              : "Download the server's HTML report"}
          </button>
        </div>
        <p
          className="max-w-prose text-sm text-ink-2"
          data-testid="report-server-note"
        >
          The downloaded file is made by the server from the same run. It does
          not yet follow every medication display rule the screen follows
          (micrograms are not written as mcg, and some numbers keep a trailing
          zero). The printed report does, so use it instead until the file is
          fixed.
        </p>
        {status &&
          (status.kind === "error" ? (
            <p
              role="alert"
              className="vp-notice vp-tone-critical text-sm"
              data-testid="report-status"
            >
              {status.text}
            </p>
          ) : (
            <p role="status" className="text-sm" data-testid="report-status">
              {status.text}
            </p>
          ))}
      </div>
      <div className="vp-paper-desk" data-testid="report-desk">
        <ReportSheet scenario={latest} paper={paper} />
      </div>
    </section>
  );
}
