import { Trash2 } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router";

import { DoseTimeline, type TimelineLine } from "../components/DoseTimeline";
import { useKept } from "../shell/keptState";
import { useRanges } from "../shell/useRanges";
import { ContextPanelContent, useUnsavedWork } from "../shell/ShellContext";
import {
  listDrugs,
  listRoutes,
  registryRouteName,
  type ClinicianRequest,
  type DrugInfo,
  type RouteListing,
} from "../sim/clinicianApi";
import { DrugSearch, type DrugEntry } from "../ui/DrugSearch";
import { acceptedBounds, RangeHints, type RangeHint } from "../ui/Field";
import { EmptyState } from "../ui/EmptyState";
import { formatCount, formatNumber, tallMan } from "../ui/format";
import { SeverityAlert, type Severity } from "../ui/SeverityAlert";

/**
 * Regimen Builder (UI brief §8 item 4, SPEC §11.3 item 4). The clinician finds a drug, sets
 * dose, unit, route and schedule per medicine, sees every dose on one timeline and a live
 * pre-check. Frontend only: the pre-check says what it cannot check rather than implying
 * safety, and only a regimen the doctor screen can run is handed to Simulate.
 */

type DoseUnit = "mg" | "mcg";

export interface RegimenLine {
  key: number;
  name: string;
  /** Drug model id, or null for a medicine without a model (timeline and pre-check only). */
  drugId: string | null;
  dose: string;
  unit: DoseUnit;
  route: string;
  infusionHours: string;
  doses: string;
  interval: string;
  start: string;
}

/** What the doctor screen accepts from the builder (it re-checks everything itself). */
export interface DoctorPrefill {
  drug: string;
  route: ClinicianRequest["route"];
  dose: string;
  doses: string;
  interval: string;
  /**
   * How long each infusion runs, in MINUTES.
   *
   * The builder asks for hours and the doctor screen asks for minutes. The field used to be
   * called `duration` and was passed straight across, so half an hour arrived as half a
   * minute: a sixty-fold error in the peak level, with nothing on screen to show for it.
   * The unit is in the name so neither screen can guess again.
   */
  durationMinutes: string;
}

/** "a", "a and b", "a, b and c": the one place this screen writes a list into a sentence. */
function listed(names: readonly string[]): string {
  if (names.length === 0) return "no route";
  if (names.length === 1) return names[0]!;
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]!}`;
}

/** Hours to minutes, for the one handover that crosses the two screens' units. */
const MINUTES_PER_HOUR = 60;

/** Micrograms in a milligram: the one conversion the dose box offers. */
const MCG_PER_MG = 1000;
/** Decimal places a dose is written to. Below this a dose is written in micrograms. */
const DOSE_PLACES = 6;

/**
 * A dose exactly as entered: never rounded away, leading zero, thousands separators (ISMP).
 *
 * A tester typed a dose under half a microgram and the timeline drew it as "0 mg", then a
 * conversion line claimed 0 mg was 0.0001 mcg. A dose is never written as zero unless it is
 * zero: anything smaller than the places shown is written in full instead.
 */
export const exactDose = (x: number) => {
  if (!Number.isFinite(x)) return "not a number";
  const text = x.toLocaleString("en-GB", {
    maximumFractionDigits: DOSE_PLACES,
  });
  if (x !== 0 && Number(text.replace(/,/g, "")) === 0)
    return formatNumber(x, 3);
  return text;
};

/**
 * A dose converted between mg and mcg, without the floating-point tail.
 *
 * 0.1 mg became 99.99999999999999 mcg in the box while the message said 100 mcg. Doses are
 * decimal amounts, so the conversion is done on the decimal text.
 */
export function convertDose(value: number, to: DoseUnit): number {
  const scaled = to === "mcg" ? value * MCG_PER_MG : value / MCG_PER_MG;
  return Number(scaled.toPrecision(DOSE_PLACES + 6));
}

/**
 * A dose as plain decimal text for the box itself, never in exponent form.
 *
 * `String(1e-7)` is "1e-7", so converting a very small dose to mcg and back wrote scientific
 * notation into an editable dose box (docs/FAULT_LIST.md F-027). The value is unchanged;
 * only its spelling is. No thousands separators here: the box is typed in, not read.
 */
export function doseBoxText(value: number): string {
  if (!Number.isFinite(value)) return "";
  const plain = String(value);
  if (!plain.includes("e") && !plain.includes("E")) return plain;
  // Enough places for the smallest dose the app takes, then the trailing zeros removed.
  return value.toFixed(20).replace(/0+$/, "").replace(/\.$/, "");
}
const num = (s: string) => (s.trim() === "" ? NaN : Number(s));

/** Dose times on the regimen clock, or null while the schedule is incomplete. */
/**
 * The most doses one line may hold.
 *
 * The same number the server accepts (vp_api.demo.MAX_DOSES). The screen used to build the
 * whole array whatever was typed, so a slipped keystroke in "Number of doses" built a
 * million-element timeline and crashed the app.
 */
export const MAX_DOSES = 200;

export function doseTimes(l: RegimenLine): number[] | null {
  const n = num(l.doses);
  const start = l.start.trim() === "" ? 0 : num(l.start);
  if (
    !Number.isInteger(n) ||
    n < 1 ||
    n > MAX_DOSES ||
    !Number.isFinite(start) ||
    start < 0
  )
    return null;
  if (n === 1) return [start];
  const every = num(l.interval);
  if (!Number.isFinite(every) || every <= 0) return null;
  return Array.from({ length: n }, (_, i) => start + i * every);
}

interface Check {
  severity: Severity;
  /**
   * What this check is about, unique across the list.
   *
   * Two lines for the same medicine built the same title, and the list was keyed by title, so
   * React saw duplicate keys and dropped one medicine's warning (docs/FAULT_LIST.md F-105).
   * A per-line check carries its line's key; a whole-regimen one carries its own name.
   */
  id: string;
  title: string;
  reason: string;
}

/** Live pre-check. Every "not checked" is said, so silence never reads as safe. */
export function preCheck(
  lines: RegimenLine[],
  routes: Map<string, RouteListing>,
  drugs: DrugInfo[],
): Check[] {
  const out: Check[] = [];
  const seen = new Map<string, number>();
  for (const l of lines) {
    const name = tallMan(l.name);
    seen.set(l.name.toLowerCase(), (seen.get(l.name.toLowerCase()) ?? 0) + 1);
    const model = drugs.find((d) => d.id === l.drugId);
    if (!model) {
      out.push({
        severity: "warning",
        id: `${l.key}:no-model`,
        title: `No drug model for ${name}`,
        reason:
          "It is shown on the timeline, but it cannot be simulated and its interactions are not assessed.",
      });
    } else if (l.route && model.blocked_routes[l.route]) {
      out.push({
        severity: "warning",
        id: `${l.key}:route-blocked`,
        title: `${name}: this route is blocked`,
        reason: model.blocked_routes[l.route]!,
      });
    } else if (l.route && !model.routes.includes(l.route)) {
      const r = routes.get(l.route);
      out.push({
        severity: "warning",
        id: `${l.key}:route-unmodelled`,
        title: `${name}: ${r?.name ?? l.route} is not modelled`,
        reason:
          r?.detail ??
          "No absorption model for this route yet, so it cannot be simulated.",
      });
    }
    if (num(l.doses) > MAX_DOSES)
      out.push({
        severity: "critical",
        id: `${l.key}:too-many-doses`,
        title: `${name}: ${formatCount(num(l.doses))} doses is more than this can simulate`,
        reason: `The engine takes up to ${formatCount(MAX_DOSES)} doses in one regimen. Enter a shorter course.`,
      });
    const typedDose = l.dose.trim();
    if (typedDose !== "" && !(num(l.dose) > 0))
      out.push({
        severity: "warning",
        id: `${l.key}:dose-not-a-number`,
        title: `${name}: "${typedDose}" is not a dose`,
        reason: Number.isFinite(num(l.dose))
          ? "A dose must be more than zero. Nothing is corrected for you."
          : "A dose must be a number. Nothing is corrected for you.",
      });
    const missing = [
      typedDose === "" && "dose",
      !l.route && "route",
      doseTimes(l) === null && "schedule",
      l.route === "iv_infusion" &&
        !(num(l.infusionHours) > 0) &&
        "infusion time",
    ].filter(Boolean);
    if (missing.length)
      out.push({
        severity: "info",
        id: `${l.key}:not-entered`,
        title: `${name}: ${missing.join(", ")} not entered yet`,
        reason: "Nothing is filled in for you.",
      });
  }
  for (const [n, count] of seen) {
    if (count > 1)
      out.push({
        severity: "warning",
        id: `duplicate:${n}`,
        title: `${tallMan(lines.find((l) => l.name.toLowerCase() === n)!.name)} is listed ${count} times`,
        reason:
          "Check this is meant: doses of the same medicine add up in the body.",
      });
  }
  if (lines.length > 1)
    out.push({
      severity: "info",
      id: "pairs",
      title: "Drug pairs not assessed here",
      reason:
        "No curated interaction data is loaded yet. To simulate a pair with values you enter, use Simulate, Interactions (expert).",
    });
  if (lines.length) {
    out.push({
      severity: "info",
      id: "dose-limits",
      title: "No dose-limit checks yet",
      reason:
        "Maximum doses need label data that is not in the knowledge base yet, so no flag here does not mean a dose is within limits.",
    });
    out.push({
      severity: "info",
      id: "allergies",
      title: "Allergies not checked",
      reason:
        "No allergy list is loaded on this screen, so allergy cross-reactivity is not checked. The HLA check is further down.",
    });
  }
  const rank: Record<Severity, number> = { critical: 0, warning: 1, info: 2 };
  return out.sort((a, b) => rank[a.severity] - rank[b.severity]);
}

/** Why the regimen cannot go to the doctor screen yet, or null when it can. */
export function handoffProblem(
  lines: RegimenLine[],
  drugs: DrugInfo[],
  allRoutes: readonly RouteListing[] = [],
): string | null {
  if (lines.length === 0) return "Add a medicine first.";
  if (lines.length > 1)
    return "The doctor screen simulates one medicine. Several together: Simulate, Interactions (expert).";
  const l = lines[0]!;
  if (!drugs.some((d) => d.id === l.drugId))
    return `${tallMan(l.name)} has no drug model.`;
  // What can be handed over is what the drug itself has values for, never a list kept here:
  // this screen held its own and went on refusing oral for as long as the list said so,
  // after the oral route had opened (F-221).
  const model = drugs.find((d) => d.id === l.drugId);
  if (model && !model.routes.includes(l.route))
    return `${tallMan(l.name)} has no model for this route. It can be simulated by ${listed(
      model.routes.map((r) => registryRouteName(r, allRoutes)),
    )}.`;
  if (!(num(l.dose) > 0)) return "Enter the dose.";
  if (l.unit !== "mg")
    return "The doctor screen takes doses in mg. Switch the unit to mg (the value is converted).";
  if (doseTimes(l) === null) return "Complete the schedule.";
  if (l.route === "iv_infusion" && !(num(l.infusionHours) > 0))
    return "Enter how long each infusion runs.";
  if (num(l.start || "0") !== 0)
    return "The doctor screen counts from the first dose. Set the start to 0 h.";
  return null;
}

let nextKey = 1;

/**
 * The longest medicine name the timeline can letter.
 *
 * Not a clinical limit: the longest generic name in the WHO INN lists is well under 60
 * characters, and a lane label beyond that squeezes the plot (docs/FAULT_LIST.md F-169).
 */
const MAX_NAME_CHARS = 80; // literal-ok: a label length, not a clinical value

export function RegimenBuilder() {
  const [drugs, setDrugs] = useState<DrugInfo[]>([]);
  const [routes, setRoutes] = useState<RouteListing[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  // Kept across a nav away and back, in memory only (SPEC §12, nothing at rest). Navigating
  // to Simulate and pressing Back used to return to "No medicines yet", with the footer still
  // reading "Nothing unsaved" (docs/FAULT_LIST.md F-095).
  const [lines, setLines] = useKept<RegimenLine[]>("regimen.lines", []);
  const [other, setOther] = useKept("regimen.other", "");
  const [note, setNote] = useState<string | null>(null);
  // One entry per removal, newest last. It used to be a single closure over the list as it
  // stood, so after two removals Undo restored one medicine and dropped the other with no
  // trace (docs/FAULT_LIST.md F-096).
  const [removed, setRemoved] = useState<
    readonly { line: RegimenLine; at: number }[]
  >([]);
  const navigate = useNavigate();

  useEffect(() => {
    void listDrugs().then((o) =>
      o.ok ? setDrugs(o.data) : setLoadError(o.message),
    );
    void listRoutes().then((o) => o.ok && setRoutes(o.data));
  }, []);

  // The footer tells the truth about unsaved work, and the leave guard is armed with it.
  useUnsavedWork(lines.length > 0);

  const byRoute = useMemo(
    () => new Map(routes.map((r) => [r.id, r])),
    [routes],
  );
  const catalogue: DrugEntry[] = drugs.map((d) => ({
    id: d.id,
    generic: d.name,
    brands: [],
    drugClass: "",
    codes: [],
    forms: [],
    modelled: true,
  }));

  const add = (name: string, drugId: string | null) => {
    const key = nextKey++;
    setLines((ls) => [
      ...ls,
      {
        key,
        name,
        drugId,
        dose: "",
        unit: "mg",
        route: "",
        infusionHours: "",
        doses: "1",
        interval: "",
        start: "0",
      },
    ]);
    setNote(`${tallMan(name)} added. Enter its dose, route and schedule.`);
    window.setTimeout(() => document.getElementById(`dose-${key}`)?.focus(), 0);
  };
  const update = (key: number, patch: Partial<RegimenLine>) =>
    setLines((ls) => ls.map((l) => (l.key === key ? { ...l, ...patch } : l)));
  const remove = (l: RegimenLine) => {
    const at = lines.findIndex((x) => x.key === l.key);
    setLines((ls) => ls.filter((x) => x.key !== l.key));
    setRemoved((r) => [...r, { line: l, at }]);
    setNote(`${tallMan(l.name)} removed.`);
  };
  const undoRemove = () => {
    const last = removed.at(-1);
    if (!last) return;
    setRemoved((r) => r.slice(0, -1));
    setLines((ls) => {
      const next = [...ls];
      next.splice(Math.min(last.at, next.length), 0, last.line);
      return next;
    });
    setNote(`${tallMan(last.line.name)} put back.`);
  };
  const changeUnit = (l: RegimenLine, unit: DoseUnit) => {
    if (unit === l.unit) return;
    const x = num(l.dose);
    if (!Number.isFinite(x)) return update(l.key, { unit });
    const converted = convertDose(x, unit);
    update(l.key, { unit, dose: doseBoxText(converted) });
    setNote(
      `Converted ${exactDose(x)} ${l.unit} to ${exactDose(converted)} ${unit}, the same amount.`,
    );
  };

  const timeline: TimelineLine[] = lines.flatMap((l) => {
    const times = doseTimes(l);
    if (!times) return [];
    return [
      {
        key: l.key,
        name: tallMan(l.name),
        role: "other" as const,
        dose: num(l.dose) > 0 ? `${exactDose(num(l.dose))} ${l.unit}` : "",
        route: byRoute.get(l.route)?.name ?? "",
        waiting: [
          ...(num(l.dose) > 0 ? [] : ["Dose not entered"]),
          ...(byRoute.get(l.route) ? [] : ["Route not chosen"]),
        ],
        times,
        infusion_hours:
          l.route === "iv_infusion" && num(l.infusionHours) > 0
            ? num(l.infusionHours)
            : null,
      },
    ];
  });
  const shownLines = lines.filter((l) => doseTimes(l));
  const checks = preCheck(lines, byRoute, drugs);
  const problem = handoffProblem(lines, drugs, routes);

  const toSimulate = () => {
    const l = lines[0]!;
    const prefill: DoctorPrefill = {
      drug: l.drugId!,
      route: l.route as DoctorPrefill["route"],
      dose: l.dose,
      doses: l.doses,
      interval: l.interval,
      durationMinutes:
        l.infusionHours.trim() === ""
          ? ""
          : String(num(l.infusionHours) * MINUTES_PER_HOUR),
    };
    navigate("/simulate", { state: { prefill } });
  };

  return (
    <section
      aria-labelledby="builder-title"
      className="space-y-4"
      data-testid="regimen-builder"
    >
      <h2 id="builder-title" className="text-xl font-semibold">
        Medicines and doses
      </h2>
      {loadError && (
        <p
          role="status"
          className="vp-notice vp-tone-caution"
          data-urgency="Caution"
        >
          Could not load the drug list: {loadError}. Medicines without a model
          can still be added below; reload the page to try again.
        </p>
      )}
      <div className="grid gap-4 md:grid-cols-2">
        <DrugSearch
          drugs={catalogue}
          onPick={(d) => add(d.generic, d.id)}
          label="Find a drug with a model"
          loadFailed={loadError !== null}
        />
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            if (other.trim()) add(other.trim(), null);
            setOther("");
          }}
        >
          <label className="grid min-w-0 flex-1 gap-1">
            <span className="font-semibold">Other medicine (no model)</span>
            <input
              className="vp-input"
              value={other}
              // A name no longer than a medicine's: 1,200 characters of pasted text took
              // half the timeline's width and squashed the plot into a sliver
              // (docs/FAULT_LIST.md F-169).
              maxLength={MAX_NAME_CHARS}
              onChange={(e) => setOther(e.target.value)}
            />
            <span className="text-sm text-ink-2">
              Up to {formatCount(MAX_NAME_CHARS)} characters.
            </span>
          </label>
          <button type="submit" className="vp-btn">
            Add to timeline
          </button>
        </form>
      </div>
      <p
        role="status"
        className="min-h-6 text-sm text-ink-2"
        data-testid="builder-status"
      >
        {note}{" "}
        {removed.length > 0 && (
          <>
            <button
              type="button"
              className="text-accent underline underline-offset-2"
              onClick={undoRemove}
              data-testid="builder-undo"
            >
              Put back {tallMan(removed.at(-1)!.line.name)}
            </button>
            {removed.length > 1 && (
              <span className="text-ink-2">
                {" "}
                ({removed.length} removed, newest first)
              </span>
            )}
          </>
        )}
      </p>

      {lines.length === 0 ? (
        <EmptyState
          title="No medicines yet"
          body="Find a drug above to start. Each medicine gets its own dose, route and schedule, and every dose shows on one timeline."
        />
      ) : (
        <ul className="space-y-3" aria-label="Medicines in this regimen">
          {lines.map((l) => (
            <li key={l.key}>
              <DoseRow
                line={l}
                drug={drugs.find((d) => d.id === l.drugId) ?? null}
                routes={routes}
                onChange={(p) => update(l.key, p)}
                onUnit={(u) => changeUnit(l, u)}
                onRemove={() => remove(l)}
              />
            </li>
          ))}
        </ul>
      )}

      {timeline.length > 0 && (
        <DoseTimeline
          title={`Every dose, ${timeline.length === 1 ? "1 medicine" : `${timeline.length} medicines`}`}
          testId="builder-timeline"
          lines={timeline}
          onEditDose={(i) =>
            document.getElementById(`dose-${shownLines[i]!.key}`)?.focus()
          }
          // A course is stored as a first dose, an interval and a count, so moving one dose
          // moves them all. The control says so and the status line names the change, rather
          // than letting a drag silently re-time a whole course (F-097).
          onMoveDose={(i, d, t) => {
            const l = shownLines[i]!;
            const every = num(l.interval);
            const start = Math.max(
              0,
              t - d * (Number.isFinite(every) ? every : 0),
            );
            const to = Math.round(start * 4) / 4;
            const from = num(l.start || "0");
            update(l.key, { start: String(to) });
            if (to !== from)
              setNote(
                `${tallMan(l.name)}: the whole course moved, first dose ${from} h to ${to} h.`,
              );
          }}
        />
      )}

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          className="vp-btn vp-btn-primary"
          disabled={problem !== null}
          onClick={toSimulate}
          // The reason is tied to the button, so a screen reader hears why it cannot be
          // pressed instead of only that it cannot (docs/FAULT_LIST.md F-172).
          aria-describedby={problem ? "handoff-problem" : undefined}
        >
          Simulate this regimen
        </button>
        {problem && (
          <p
            id="handoff-problem"
            className="text-sm text-ink-2"
            data-testid="handoff-problem"
          >
            {problem}
          </p>
        )}
      </div>

      <ContextPanelContent
        title="Pre-check"
        warnings={(() => {
          // Notes are not warnings: they say what is not checked, and they live collapsed.
          const open = checks.filter((c) => c.severity !== "info");
          return open.length === 0
            ? null
            : {
                count: open.length,
                worst: open.some((c) => c.severity === "critical")
                  ? ("critical" as const)
                  : ("warning" as const),
              };
        })()}
      >
        <div
          className="space-y-3 text-sm"
          data-testid="precheck"
          aria-live="polite"
        >
          {lines.length === 0 ? (
            <p className="text-ink-2">
              Add a medicine to see what is checked and what is not.
            </p>
          ) : (
            <>
              {checks
                .filter((c) => c.severity !== "info")
                .map((c) => (
                  <SeverityAlert
                    key={c.id}
                    severity={c.severity}
                    title={c.title}
                    reason={c.reason}
                  />
                ))}
              {checks.some((c) => c.severity === "info") && (
                // Info stays collapsed (brief §6.1); the count is always visible.
                <details className="vp-fold" data-testid="precheck-info">
                  <summary>
                    {checks.filter((c) => c.severity === "info").length} notes
                    on what is not checked or not entered
                  </summary>
                  <div className="mt-2 space-y-2">
                    {checks
                      .filter((c) => c.severity === "info")
                      .map((c) => (
                        <SeverityAlert
                          key={c.id}
                          severity={c.severity}
                          title={c.title}
                          reason={c.reason}
                        />
                      ))}
                  </div>
                </details>
              )}
            </>
          )}
        </div>
      </ContextPanelContent>
    </section>
  );
}

/**
 * The served range for one box: the bounds the browser enforces and the lines printed under it.
 *
 * These five boxes were raw inputs with no stated range at all, on a screen whose every other
 * number says what it will take (docs/FAULT_LIST.md F-240). They stay raw rather than becoming
 * the shared Num field, because they sit in a five-column grid with their own labels and unit
 * selects; what they were missing is the range, not the component.
 */
function boxRange(hints: readonly RangeHint[] | undefined, unit?: DoseUnit) {
  const h = (hints ?? []).map((r) =>
    // The dose box carries its own unit select, and the server states the band in mg. Printed
    // as served it would have put "0.0001 to 50,000 mg" under a box holding micrograms, and
    // bounded a microgram value by milligram numbers: 50,000 mcg is 50 mg, well inside the
    // real limit, so the browser would have refused valid doses (docs/FAULT_LIST.md F-228,
    // F-240). A box prints its range in its own unit.
    unit === undefined || unit === r.unit
      ? r
      : {
          ...r,
          unit,
          low: r.low === undefined ? undefined : convertDose(r.low, unit),
          high: r.high === undefined ? undefined : convertDose(r.high, unit),
        },
  );
  const { min, max } = acceptedBounds(h);
  return {
    hints: h,
    min: min === undefined ? undefined : String(min),
    max: max === undefined ? undefined : String(max),
  };
}

function DoseRow({
  line: l,
  drug,
  routes,
  onChange,
  onUnit,
  onRemove,
}: {
  line: RegimenLine;
  drug: DrugInfo | null;
  routes: RouteListing[];
  onChange: (p: Partial<RegimenLine>) => void;
  onUnit: (u: DoseUnit) => void;
  onRemove: () => void;
}) {
  const id = (f: string) => `${f}-${l.key}`;
  const name = tallMan(l.name);
  const ranges = useRanges();
  const doseBox = boxRange(ranges.dose, l.unit);
  const dosesBox = boxRange(ranges.number_of_doses);
  const everyBox = boxRange(ranges.dose_interval);
  const startBox = boxRange(ranges.start_h);
  const infusionBox = boxRange(ranges.infusion_hours);
  const can = (r: string) => (drug ? drug.routes.includes(r) : false);
  const blocked = drug && l.route ? drug.blocked_routes[l.route] : undefined;
  return (
    <fieldset className="vp-panel space-y-3 p-4" data-testid="dose-row">
      <legend className="sr-only">{name}</legend>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold" aria-hidden="true">
          {name}
          {/* A line that cannot be simulated is marked as such, not in the same grey as
              one that can (docs/FAULT_LIST.md F-162). Colour carries meaning here, and the
              words say it too, so it never rests on colour alone. */}
          <span
            className={`ml-2 text-sm font-normal ${drug ? "text-ink-2" : "text-warning"}`}
          >
            {drug ? "Model available" : "No model yet: cannot simulate"}
          </span>
        </p>
        <button
          type="button"
          className="vp-btn shrink-0 whitespace-nowrap"
          onClick={onRemove}
          aria-label={`Remove, ${name}`}
        >
          <Trash2 aria-hidden="true" size={16} strokeWidth={1.5} />
          Remove
        </button>
      </div>
      <div className="grid gap-3 sm:grid-cols-3 xl:grid-cols-5 [&>label]:min-w-0">
        <label className="grid gap-1">
          <span>Dose</span>
          <span className="flex min-w-0 gap-2">
            <input
              id={id("dose")}
              className="vp-input w-0 min-w-0 flex-1"
              inputMode="decimal"
              aria-label={`Dose, ${name}`}
              min={doseBox.min}
              max={doseBox.max}
              value={l.dose}
              onChange={(e) => onChange({ dose: e.target.value })}
            />
            <RangeHints hints={doseBox.hints} />
            <select
              className="vp-input shrink-0"
              aria-label={`Dose unit, ${name}`}
              value={l.unit}
              onChange={(e) => onUnit(e.target.value as DoseUnit)}
            >
              <option value="mg">mg</option>
              <option value="mcg">mcg</option>
            </select>
          </span>
        </label>
        <label className="grid gap-1">
          <span>Route</span>
          <select
            className="vp-input w-full"
            aria-label={`Route, ${name}`}
            value={l.route}
            onChange={(e) => onChange({ route: e.target.value })}
          >
            <option value="">Choose a route</option>
            {drug && (
              <optgroup label="Can be simulated">
                {routes
                  .filter((r) => can(r.id))
                  .map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.name}
                    </option>
                  ))}
              </optgroup>
            )}
            <optgroup
              label={
                drug
                  ? "Cannot be simulated for this drug"
                  : "Routes (this medicine has no model)"
              }
            >
              {routes
                .filter((r) => !can(r.id))
                .map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.name}
                  </option>
                ))}
            </optgroup>
          </select>
        </label>
        <label className="grid gap-1">
          <span>Number of doses</span>
          <input
            className="vp-input w-full"
            inputMode="numeric"
            aria-label={`Number of doses, ${name}`}
            min={dosesBox.min}
            max={dosesBox.max}
            value={l.doses}
            onChange={(e) =>
              onChange(
                // Going back to a single dose clears the interval: it stayed in the box,
                // applying to nothing, and reappeared on the way back up
                // (docs/FAULT_LIST.md F-170).
                num(e.target.value) === 1
                  ? { doses: e.target.value, interval: "" }
                  : { doses: e.target.value },
              )
            }
          />
          <RangeHints hints={dosesBox.hints} />
        </label>
        <label className="grid gap-1">
          <span>
            Every <span className="text-ink-2">(h)</span>
          </span>
          <input
            className="vp-input w-full"
            inputMode="decimal"
            aria-label={`Every (h), ${name}`}
            min={everyBox.min}
            max={everyBox.max}
            disabled={num(l.doses) === 1}
            value={l.interval}
            onChange={(e) => onChange({ interval: e.target.value })}
          />
          <RangeHints hints={everyBox.hints} />
        </label>
        <label className="grid gap-1">
          <span>
            First dose at <span className="text-ink-2">(h)</span>
          </span>
          <input
            className="vp-input w-full"
            inputMode="decimal"
            aria-label={`First dose at (h), ${name}`}
            min={startBox.min}
            max={startBox.max}
            value={l.start}
            onChange={(e) => onChange({ start: e.target.value })}
          />
          <RangeHints hints={startBox.hints} />
        </label>
        {l.route === "iv_infusion" && (
          <label className="grid gap-1">
            <span>
              Infusion runs <span className="text-ink-2">(h)</span>
            </span>
            <input
              className="vp-input w-full"
              inputMode="decimal"
              aria-label={`Infusion runs (h), ${name}`}
              min={infusionBox.min}
              max={infusionBox.max}
              value={l.infusionHours}
              onChange={(e) => onChange({ infusionHours: e.target.value })}
            />
            <RangeHints hints={infusionBox.hints} />
          </label>
        )}
      </div>
      {blocked && <p className="text-sm text-warning">{blocked}</p>}
    </fieldset>
  );
}
