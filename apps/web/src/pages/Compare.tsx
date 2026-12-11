import { BandChart } from "../components/BandChart";
import type { ClinicianRequest, ClinicianResponse } from "../sim/clinicianApi";

/**
 * What-if comparison (SPEC §11.3 item 6): scenario A kept from an earlier run, scenario B the
 * latest run. Shows what changed, the headline numbers side by side, and both charts on one
 * scale. It never says which is better: the clinician decides.
 */
export interface Scenario {
  req: ClinicianRequest;
  data: ClinicianResponse;
}

const LABELS: [keyof ClinicianRequest, string][] = [
  ["sex", "Sex"],
  ["age", "Age"],
  ["creatinine", "Serum creatinine"],
  ["drug", "Drug"],
  ["route", "Route"],
  ["infusion_duration", "Infusion duration"],
  ["dose", "Dose"],
  ["number_of_doses", "Number of doses"],
  ["interval", "Time between doses"],
  ["tdm", "Measured levels"],
];

function show(v: unknown): string {
  if (v === undefined || v === null) return "not given";
  if (typeof v === "object" && "value" in v && "unit" in v) {
    const q = v as { value: number; unit: string };
    return `${q.value} ${q.unit}`;
  }
  if (typeof v === "object" && "levels" in v) return `${(v as { levels: unknown[] }).levels.length} level(s)`;
  return String(v);
}

/** The request fields that differ between A and B, as readable text. */
export function changes(a: ClinicianRequest, b: ClinicianRequest): { label: string; a: string; b: string }[] {
  return LABELS.flatMap(([k, label]) => {
    const x = show(a[k]);
    const y = show(b[k]);
    return JSON.stringify(a[k] ?? null) === JSON.stringify(b[k] ?? null) ? [] : [{ label, a: x, b: y }];
  });
}

const fmt = (x: number) => (Math.abs(x) >= 100 ? x.toFixed(0) : Math.abs(x) >= 1 ? x.toPrecision(3) : x.toPrecision(2));

export function CompareView({ a, b, onClear }: { a: Scenario; b: Scenario; onClear: () => void }) {
  const diff = changes(a.req, b.req);
  const top = Math.max(...a.data.plasma.p95, ...b.data.plasma.p95);
  const names = a.data.headline.map((m) => m.name);
  return (
    <section className="space-y-3 rounded border border-neutral-400 p-3 dark:border-neutral-600" data-testid="compare">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-semibold">What-if: scenario A against scenario B (latest run)</h2>
        <button type="button" className="rounded border border-neutral-500 px-3 py-1" onClick={onClear}>
          Clear scenario A
        </button>
      </div>
      <p className="text-sm">
        Side by side for comparison only. The app does not pick between them: the clinician decides.
      </p>
      {diff.length === 0 ? (
        <p data-testid="compare-same">Nothing differs between A and B.</p>
      ) : (
        <table className="text-sm" data-testid="compare-changes">
          <caption className="text-left font-semibold">What changed</caption>
          <thead>
            <tr>
              <th scope="col" className="pr-4 text-left">Input</th>
              <th scope="col" className="pr-4 text-left">A</th>
              <th scope="col" className="text-left">B</th>
            </tr>
          </thead>
          <tbody>
            {diff.map((d) => (
              <tr key={d.label}>
                <th scope="row" className="pr-4 text-left font-normal">{d.label}</th>
                <td className="pr-4">{d.a}</td>
                <td>{d.b}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <table className="w-full text-sm" data-testid="compare-metrics">
        <caption className="text-left font-semibold">Results (median, 5th to 95th percentile)</caption>
        <thead>
          <tr>
            <th scope="col" className="pr-4 text-left">Quantity</th>
            <th scope="col" className="pr-4 text-left">A</th>
            <th scope="col" className="text-left">B</th>
          </tr>
        </thead>
        <tbody>
          {names.map((n, i) => {
            const ma = a.data.headline[i]!;
            const mb = b.data.headline.find((m) => m.name === n) ?? b.data.headline[i];
            return (
              <tr key={n}>
                <th scope="row" className="pr-4 text-left font-normal">
                  {n}
                  {mb && mb.name !== n && <span className="block text-xs">B: {mb.name}</span>}
                </th>
                <td className="pr-4">
                  {fmt(ma.p50)} ({fmt(ma.p05)} to {fmt(ma.p95)}) {ma.unit}
                </td>
                <td>{mb ? `${fmt(mb.p50)} (${fmt(mb.p05)} to ${fmt(mb.p95)}) ${mb.unit}` : "not available"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <div className="grid gap-3 lg:grid-cols-2">
        {(
          [
            ["A", a],
            ["B", b],
          ] as const
        ).map(([tag, s]) => (
          <BandChart
            key={tag}
            title={`Scenario ${tag}: ${s.data.drug} plasma concentration (median and 5th to 95th percentile)`}
            times={s.data.times}
            timeUnit="h"
            p05={s.data.plasma.p05}
            p50={s.data.plasma.p50}
            p95={s.data.plasma.p95}
            unit="µg/L"
            yTopAtLeast={top}
          />
        ))}
      </div>
    </section>
  );
}
