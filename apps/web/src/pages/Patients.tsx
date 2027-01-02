import { CircleCheck, CircleDashed, CircleMinus } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router";
import { useBannerPatient } from "../shell/ShellContext";
import { useRanges } from "../shell/useRanges";
import { serverMessage } from "../sim/demoApi";
import { forSex, type RangeMap } from "../sim/rangesApi";
import { ConfidenceBadge, type Grade } from "../ui/ConfidenceBadge";
import { Num, rangeProblem, rangeText, type RangeHint } from "../ui/Field";
import { Reason } from "../ui/Reason";
import { Cyp2d6Panel } from "../components/Cyp2d6Panel";
import { SavedPatients } from "../components/SavedPatients";

/**
 * Patient Builder preview (SPEC §11.3 item 2): body measurements and labs on the left, derived
 * physiology on the right, recalculated as you type. Nothing is stored. Every derived value
 * shows its grade, its domain verdict and a "how calculated" panel down to the evidence record.
 */

interface Quantity {
  value: number;
  unit: string;
}

interface RecordUsed {
  key: string;
  check: string;
  source_locator: string;
  citation_doi: string;
}

interface DerivedItem {
  key: string;
  label: string;
  status: "ok" | "blocked" | "missing";
  value: string | null;
  per: string | null;
  grade: string | null;
  grade_reasons: { code: string; message: string }[];
  domain: string | null;
  domain_reasons: string[];
  missing: string[];
  formula: string | null;
  citation: string | null;
  inputs: Record<string, string>;
  records: RecordUsed[];
}

interface DeriveResponse {
  items: DerivedItem[];
  bundle_id: string;
  bundle_hash: string;
  notice: string;
}

type Form = {
  sex: "" | "female" | "male";
  age: string;
  height: string;
  weight: string;
  creatinine: string;
  creatinineUnit: "umol/L" | "mg/dL";
  acuteCare: "" | "yes" | "no";
  qt: string;
  rr: string;
};

const EMPTY: Form = {
  sex: "",
  age: "",
  height: "",
  weight: "",
  creatinine: "",
  creatinineUnit: "umol/L",
  acuteCare: "",
  qt: "",
  rr: "",
};

/** Which box each range field belongs to, so a value is checked before it is sent. */
const RANGE_FIELD: Record<string, string> = {
  age: "age",
  qt: "qt_ms",
  rr: "rr_ms",
};

/**
 * Only fields the user filled in are sent. Nothing is defaulted or imputed, and nothing
 * outside what a measurement could be: age 1e9 used to come back as "body-surface area
 * 16666666.67 m2" with a grade C badge beside it (docs/FAULT_LIST.md F-074).
 */
/**
 * The range for one field, narrowed to this patient's sex.
 *
 * forSex keeps the server's band for that sex plus the unqualified "Accepted here" band. The
 * field name `${base}_female` that this screen used to ask for has never been served by
 * /api/v1/demo/ranges, so a woman's creatinine box showed no range and, worse, no upper bound
 * at all, while a man's showed the woman's reference range beside his own (F-227).
 */
function sexedHints(
  ranges: RangeMap,
  base: string,
  sex: "" | "female" | "male",
): readonly RangeHint[] {
  return forSex(ranges[base], sex === "" ? null : sex);
}

export function toDeriveRequest(
  f: Form,
  ranges: RangeMap = {},
): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  const num = (s: string) => (s.trim() === "" ? null : Number(s));
  const sexed = (base: string) => sexedHints(ranges, base, f.sex);
  const hintsFor = (k: string): readonly RangeHint[] => {
    if (k === "height" || k === "weight") return sexed(k);
    if (k === "creatinine")
      return f.creatinineUnit === "umol/L" ? sexed("serum_creatinine") : [];
    return ranges[RANGE_FIELD[k] ?? k] ?? [];
  };
  const put = (k: string, s: string, unit: string) => {
    const v = num(s);
    // Only a plausibility failure blocks: a patient outside a model's validity range or a
    // laboratory's usual range is ordinary clinical reality and must still be answered.
    const impossible = rangeProblem(s, hintsFor(k))?.kind === "plausible";
    if (v !== null && Number.isFinite(v) && v > 0 && !impossible)
      out[k] = { value: v, unit } satisfies Quantity;
  };
  if (f.sex) out.sex = f.sex;
  put("age", f.age, "year");
  put("height", f.height, "cm");
  put("weight", f.weight, "kg");
  put("creatinine", f.creatinine, f.creatinineUnit);
  if (f.acuteCare) out.acute_care = f.acuteCare === "yes";
  put("qt", f.qt, "ms");
  put("rr", f.rr, "ms");
  return out;
}

type Panel =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "error"; message: string }
  | { kind: "ready"; data: DeriveResponse };

type SectionState = "complete" | "partial" | "empty";

/** Progress per form section (brief §8 item 2): counts what is entered, never what is "normal". */
export function sectionStatus(f: Form) {
  const st = (vals: string[]): { state: SectionState; missing: number } => {
    const missing = vals.filter((v) => v.trim() === "").length;
    return {
      state:
        missing === 0
          ? "complete"
          : missing === vals.length
            ? "empty"
            : "partial",
      missing,
    };
  };
  return [
    {
      id: "sec-body",
      label: "Body",
      optional: false,
      ...st([f.sex, f.age, f.height, f.weight]),
    },
    {
      id: "sec-kidney",
      label: "Kidney",
      optional: false,
      ...st([f.creatinine, f.acuteCare]),
    },
    { id: "sec-ecg", label: "ECG", optional: true, ...st([f.qt, f.rr]) },
  ];
}

const STATE_META: Record<
  SectionState,
  { icon: typeof CircleCheck; word: string }
> = {
  complete: { icon: CircleCheck, word: "complete" },
  partial: { icon: CircleMinus, word: "missing" },
  empty: { icon: CircleDashed, word: "not entered" },
};

export function Patients() {
  const ranges = useRanges();
  const [f, setF] = useState<Form>(EMPTY);
  const [panel, setPanel] = useState<Panel>({ kind: "idle" });
  const [unitNote, setUnitNote] = useState<string | null>(null);
  const [cleared, setCleared] = useState<Form | null>(null);
  const egfr =
    panel.kind === "ready"
      ? panel.data.items.find((i) => i.key === "egfr" && i.status === "ok")
      : undefined;
  const age = Number(f.age);
  useBannerPatient(
    f.sex && f.age.trim() !== "" && Number.isFinite(age)
      ? {
          id: "Unsaved patient",
          ageYears: age,
          sex: f.sex === "female" ? "F" : "M",
          weightKg:
            f.weight.trim() !== "" && Number(f.weight) > 0
              ? Number(f.weight)
              : null,
          egfr: egfr?.value
            ? {
                value: Number(egfr.value),
                unit: "mL/min/1.73m^2",
                method: egfr.citation ?? "",
              }
            : null,
          allergies: [],
        }
      : null,
  );

  useEffect(() => {
    const ctl = new AbortController();
    const t = setTimeout(() => {
      setPanel((p) => (p.kind === "ready" ? p : { kind: "loading" }));
      fetch("/api/v1/demo/derive", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(toDeriveRequest(f, ranges)),
        signal: ctl.signal,
      })
        .then(async (r) => {
          if (r.status === 404)
            throw new Error(
              "the demo server is not running (start it with: uv run vp-api-demo)",
            );
          if (!r.ok) throw new Error(await serverMessage(r));
          setPanel({ kind: "ready", data: (await r.json()) as DeriveResponse });
        })
        .catch((e: unknown) => {
          if (ctl.signal.aborted) return;
          setPanel({
            kind: "error",
            message:
              e instanceof TypeError || !(e instanceof Error)
                ? "The server is not responding. Check that it is running, then try again."
                : e.message,
          });
        });
    }, 250);
    return () => {
      clearTimeout(t);
      ctl.abort();
    };
  }, [f, ranges]);

  const set = (k: keyof Form) => (e: { target: { value: string } }) =>
    setF((o) => ({ ...o, [k]: e.target.value }));

  return (
    <section aria-labelledby="page-title" className="space-y-4">
      <h1 id="page-title" className="text-2xl font-semibold tracking-tight">
        Patient builder (preview)
      </h1>
      <div
        role="note"
        className="vp-notice vp-tone-caution"
        data-urgency="Caution"
      >
        <strong>The builder saves nothing.</strong> Do not enter names or
        identifiers. Values are typed in for a preview of the derived
        physiology; equation coefficients are unverified drafts, so every value
        is at best grade C.
      </div>

      <nav
        aria-label="Sections"
        className="vp-progress-strip"
        data-testid="section-progress"
      >
        {/* A jump link is a touch target: 24 px tall and 24 px apart, which WCAG 2.2 AA
            asks for and axe caught here (docs/FAULT_LIST.md F-189). */}
        <ol className="flex flex-wrap items-center gap-x-6 gap-y-3 text-sm">
          {sectionStatus(f).map((sec) => {
            const { icon: Icon, word } = STATE_META[sec.state];
            return (
              <li key={sec.id}>
                <a
                  href={`#${sec.id}`}
                  className="inline-flex min-h-6 items-center gap-1 py-1 underline-offset-2 hover:underline"
                  data-state={sec.state}
                >
                  <Icon aria-hidden="true" size={16} strokeWidth={1.5} />
                  <span className="font-semibold">{sec.label}</span>
                  <span className="text-ink-2">
                    {sec.state === "partial" ? `${sec.missing} ${word}` : word}
                    {sec.optional ? ", optional" : ""}
                  </span>
                </a>
              </li>
            );
          })}
          <li>
            <a
              href="#sec-genetics"
              className="inline-flex min-h-6 items-center gap-1 py-1 underline-offset-2 hover:underline"
            >
              <span className="font-semibold">Genetics</span>
              <span className="text-ink-2">CYP2D6, optional</span>
            </a>
          </li>
        </ol>
        <p className="text-sm text-ink-2" data-testid="not-built">
          Not in the builder yet: conditions, allergies, current medicines,
          pregnancy and lactation, lifestyle.
        </p>
        {/* People look for the file import here, because this is the screen about the
            patient, and it lives on the doctor screen instead (F-202). Say where it is
            rather than move it: the import fills in a run, not this preview. */}
        <p className="text-sm text-ink-2" data-testid="where-import-is">
          To read a lab report PDF, a FHIR R4 record or a CSV of labs instead of
          typing, use{" "}
          <Link
            to="/simulate"
            className="vp-hit underline underline-offset-2 hover:no-underline"
          >
            Simulate
          </Link>
          , which fills the patient in from the file and shows where on the page
          it found each value. This preview does not read files.
        </p>
      </nav>

      <div className="grid gap-6 lg:grid-cols-[minmax(0,22rem)_1fr]">
        <form
          className="space-y-4"
          aria-labelledby="measurements-title"
          onSubmit={(e) => e.preventDefault()}
        >
          {/* The two columns are peers, so they carry headings of the same size: a fieldset
              legend beside a column title read as a label beside a section (F-080). */}
          <h2 id="measurements-title" className="text-xl font-semibold">
            Measurements you enter
          </h2>
          <fieldset className="space-y-2" id="sec-body">
            <legend className="font-semibold">Demographics and body</legend>
            <fieldset>
              <legend className="text-sm">Sex at birth</legend>
              <div className="flex gap-4">
                {(["female", "male"] as const).map((s) => (
                  // vp-hit: the label is the target, never under 24px high (F-204).
                  <label key={s} className="vp-hit flex items-center gap-2">
                    <input
                      type="radio"
                      name="sex"
                      checked={f.sex === s}
                      onChange={() => setF((o) => ({ ...o, sex: s }))}
                    />
                    {s === "female" ? "Female" : "Male"}
                  </label>
                ))}
              </div>
            </fieldset>
            <Field
              label="Age"
              unit="years"
              value={f.age}
              onChange={set("age")}
              hints={ranges.age}
            />
            <Field
              label="Height"
              unit="cm"
              value={f.height}
              onChange={set("height")}
              hints={sexedHints(ranges, "height", f.sex)}
            />
            <Field
              label="Weight"
              unit="kg"
              value={f.weight}
              onChange={set("weight")}
              hints={sexedHints(ranges, "weight", f.sex)}
            />
          </fieldset>
          <fieldset className="space-y-2" id="sec-kidney">
            <legend className="font-semibold">Kidney function</legend>
            <div className="flex items-end gap-2">
              <div className="flex-1">
                <Field
                  label="Serum creatinine"
                  unit={f.creatinineUnit === "umol/L" ? "µmol/L" : "mg/dL"}
                  value={f.creatinine}
                  onChange={set("creatinine")}
                  hints={
                    // The sourced range is in µmol/L; it says nothing about a mg/dL entry,
                    // so none is shown rather than a converted one (SPEC §14).
                    f.creatinineUnit === "umol/L"
                      ? sexedHints(ranges, "serum_creatinine", f.sex)
                      : []
                  }
                />
              </div>
              <label className="block">
                <span className="block text-sm">Unit</span>
                <select
                  value={f.creatinineUnit}
                  onChange={(e) => {
                    const unit = e.target.value as Form["creatinineUnit"];
                    const shown = (u: Form["creatinineUnit"]) =>
                      u === "umol/L" ? "µmol/L" : "mg/dL";
                    // Never reinterpret a number in a new unit (brief §6.4). No conversion factor is
                    // sourced in the knowledge base, so the value is cleared and the old one named.
                    if (f.creatinine.trim() !== "")
                      setUnitNote(
                        `Unit changed to ${shown(unit)}. The value ${f.creatinine} ${shown(f.creatinineUnit)} was cleared: enter it again in ${shown(unit)}.`,
                      );
                    setF((o) => ({
                      ...o,
                      creatinineUnit: unit,
                      creatinine: "",
                    }));
                  }}
                  className="mt-1 vp-input"
                >
                  <option value="umol/L">µmol/L</option>
                  <option value="mg/dL">mg/dL</option>
                </select>
              </label>
            </div>
            {unitNote && (
              <p
                role="status"
                className="text-sm text-warning"
                data-testid="unit-note"
              >
                {unitNote}
              </p>
            )}
            <fieldset>
              <legend className="text-sm">
                In acute care (creatinine may not be stable)?
              </legend>
              <div className="flex gap-4">
                {(["no", "yes"] as const).map((v) => (
                  <label key={v} className="vp-hit flex items-center gap-2">
                    <input
                      type="radio"
                      name="acute"
                      checked={f.acuteCare === v}
                      onChange={() => setF((o) => ({ ...o, acuteCare: v }))}
                    />
                    {v === "yes" ? "Yes" : "No"}
                  </label>
                ))}
              </div>
            </fieldset>
          </fieldset>
          <fieldset className="space-y-2" id="sec-ecg">
            <legend className="font-semibold">ECG (optional)</legend>
            <Field
              label="QT interval"
              unit="ms"
              value={f.qt}
              onChange={set("qt")}
              hints={ranges.qt_ms}
            />
            <Field
              label="RR interval"
              unit="ms"
              value={f.rr}
              onChange={set("rr")}
              hints={ranges.rr_ms}
            />
          </fieldset>
          <div className="flex flex-wrap items-center gap-3">
            <button
              type="button"
              onClick={() => {
                setCleared(f);
                setF(EMPTY);
                setUnitNote(null);
              }}
              className="vp-btn"
            >
              Clear
            </button>
            {cleared && (
              <p role="status" className="text-sm" data-testid="cleared-note">
                Form cleared.{" "}
                <button
                  type="button"
                  className="text-accent underline underline-offset-2"
                  onClick={() => {
                    setF(cleared);
                    setCleared(null);
                  }}
                >
                  Undo
                </button>
              </p>
            )}
          </div>
        </form>

        <div
          aria-labelledby="derived-title"
          role="region"
          tabIndex={0}
          className="vp-sticky-panel space-y-3"
        >
          <h2 id="derived-title" className="text-xl font-semibold">
            Derived physiology
          </h2>
          {panel.kind === "loading" && <p role="status">Calculating...</p>}
          {panel.kind === "error" && (
            <p
              role="alert"
              className="vp-notice vp-tone-danger"
              data-urgency="Action needed"
            >
              Derived values unavailable: {panel.message}
            </p>
          )}
          {panel.kind === "ready" && (
            <>
              <ul className="space-y-3" data-testid="derived-list">
                {panel.data.items.map((it) => (
                  <DerivedCard
                    key={it.key}
                    item={it}
                    band={(ranges[it.key] ?? []).find(
                      (h) => h.kind === "reference",
                    )}
                  />
                ))}
              </ul>
              <p className="text-sm text-ink-2">
                Evidence bundle {panel.data.bundle_id} #
                {panel.data.bundle_hash.slice(0, 8)}. {panel.data.notice}
              </p>
            </>
          )}
        </div>
      </div>
      <div id="sec-genetics">
        <Cyp2d6Panel />
      </div>

      <SavedPatients />
    </section>
  );
}

function DerivedCard({
  item,
  band,
}: {
  item: DerivedItem;
  /** The published band this readout is ordinarily in, when one is sourced (F-093). */
  band?: RangeHint;
}) {
  const extrapolated = item.domain === "extrapolated_not_validated";
  return (
    <li
      data-testid={`derived-${item.key}`}
      className={`rounded-md border p-4 ${
        item.status === "ok"
          ? "border-line bg-surface"
          : "vp-hatched border-line-strong"
      }`}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <span className="font-semibold">{item.label}</span>
        {item.status === "ok" && item.grade && (
          <ConfidenceBadge
            grade={item.grade as Grade}
            size="sm"
            reasons={item.grade_reasons.map((r) => r.message)}
          />
        )}
        {item.status === "ok" && !item.grade && (
          <span className="text-sm">Exact (definition)</span>
        )}
      </div>
      {item.status === "ok" && (
        <p className="text-xl" data-testid={`value-${item.key}`}>
          {item.value}{" "}
          {item.per && <span className="text-base">{item.per}</span>}
        </p>
      )}
      {item.status === "ok" && band && (
        <p className="text-sm text-ink-2" data-testid={`band-${item.key}`}>
          {band.label}: {rangeText(band)}. A patient outside it is ordinary, and
          nothing is blocked by it. {band.source}
        </p>
      )}
      {item.status === "missing" && (
        <p>Needs: {item.missing.join(", ")}. Nothing is filled in for you.</p>
      )}
      {item.status === "blocked" && (
        <div role="alert" className="text-critical">
          <p className="font-semibold">
            Blocked: outside the equation's validated range. No value is shown.
          </p>
          <ul className="list-disc pl-4 text-sm">
            {item.domain_reasons.map((r) => (
              <li key={r}>
                <Reason text={r} />
              </li>
            ))}
          </ul>
        </div>
      )}
      {extrapolated && (
        <p className="text-sm text-warning">
          Extrapolated, not validated:{" "}
          {item.domain_reasons.map((r, i) => (
            <span key={r}>
              {i > 0 ? "; " : ""}
              <Reason text={r} />
            </span>
          ))}
        </p>
      )}
      {item.status === "ok" && item.formula && (
        <details className="vp-fold mt-1 text-sm">
          <summary>How calculated</summary>
          <dl className="mt-1 grid grid-cols-[max-content_1fr] gap-x-3 gap-y-1">
            <dt>Formula</dt>
            <dd className="font-mono">{item.formula}</dd>
            <dt>Source</dt>
            <dd>{item.citation}</dd>
            <dt>Inputs</dt>
            <dd>
              {Object.entries(item.inputs)
                .map(([k, v]) => `${k} ${v}`)
                .join(", ")}
            </dd>
            {item.grade_reasons.length > 0 && (
              <>
                <dt>Grade</dt>
                <dd>{item.grade_reasons.map((r) => r.message).join("; ")}</dd>
              </>
            )}
          </dl>
          {item.records.length > 0 && (
            <table className="mt-2">
              <caption className="text-left font-semibold">
                Evidence records used
              </caption>
              <thead>
                <tr>
                  <th scope="col" className="pr-3 text-left">
                    Record
                  </th>
                  <th scope="col" className="pr-3 text-left">
                    Checked
                  </th>
                  <th scope="col" className="text-left">
                    Where in the source
                  </th>
                </tr>
              </thead>
              <tbody>
                {item.records.map((r) => (
                  <tr key={r.key}>
                    <td className="pr-3 font-mono">{r.key}</td>
                    <td className="pr-3">
                      {r.check === "primary_text"
                        ? "in primary text"
                        : "via 2+ secondary sources"}
                    </td>
                    <td>
                      {r.source_locator} (doi {r.citation_doi})
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </details>
      )}
    </li>
  );
}

/**
 * One measurement box. The shared `Num` carries the sourced ranges, the app's own accepted
 * limits and the blocking message; this wrapper only keeps the page's own wording.
 *
 * Before this, every box here had `min="0"` and nothing else, so 1e9 was accepted and the
 * page printed "Body-surface area 16666666.67 m2" with a grade C badge (F-074).
 */
function Field(props: {
  label: string;
  unit: string;
  value: string;
  onChange: (e: { target: { value: string } }) => void;
  hints?: readonly RangeHint[];
}) {
  return (
    <Num
      label={props.label}
      unit={props.unit}
      value={props.value}
      onChange={props.onChange}
      hints={props.hints ?? []}
      required={false}
      // Every box on this screen is a measurement, so 0 and below are refused where they are
      // typed rather than dropped from the request (F-115).
      positive
    />
  );
}
