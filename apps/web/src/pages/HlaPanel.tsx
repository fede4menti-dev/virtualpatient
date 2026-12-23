import { useEffect, useState, type FormEvent } from "react";
import {
  assessHla,
  listHla,
  type HlaResponse,
  type HlaResult,
} from "../sim/hlaApi";
import { inputStamp, StaleBanner } from "../ui/StaleResult";

/**
 * HLA hypersensitivity pre-check (SPEC §8.5, REQ-045). Shows the CPIC guideline row for the
 * patient's HLA results, word for word, with its source. Risk stratification only: it never
 * predicts whether this patient will react.
 */

type Run =
  | { kind: "idle" }
  | { kind: "running" }
  | { kind: "error"; message: string }
  | { kind: "done"; data: HlaResponse };

type Listing =
  | { kind: "loading" }
  | { kind: "unavailable"; message: string }
  | { kind: "ready" };

const RESULTS: { value: HlaResult; label: string }[] = [
  { value: "not_tested", label: "Not tested" },
  { value: "positive", label: "Positive (carrier)" },
  { value: "negative", label: "Negative" },
];

const STATUS_LABEL: Record<HlaResponse["status"], string> = {
  rule_applied: "Guideline row found",
  genotype_needed: "No HLA result entered",
  pending_source: "Rule not loaded yet",
};

export function HlaPanel() {
  const [drugs, setDrugs] = useState<string[]>([]);
  const [alleles, setAlleles] = useState<string[]>([]);
  const [drug, setDrug] = useState("");
  const [geno, setGeno] = useState<Record<string, HlaResult>>({});
  const [run, setRun] = useState<Run>({ kind: "idle" });
  const [listing, setListing] = useState<Listing>({ kind: "loading" });
  // What the shown row was looked up for. A guideline row that contradicts the form on the
  // same screen is worse than no row at all, so it is marked the moment they differ.
  const [ranWith, setRanWith] = useState<string | null>(null);
  const stamp = inputStamp([
    drug,
    ...Object.entries(geno)
      .sort(([a], [b]) => a.localeCompare(b))
      .map(([a, r]) => `${a}=${r}`),
  ]);

  useEffect(() => {
    void listHla().then((o) => {
      if (!o.ok) {
        setListing({ kind: "unavailable", message: o.message });
        return;
      }
      setListing({ kind: "ready" });
      setDrugs(o.data.drugs);
      setAlleles(o.data.alleles);
      setGeno(
        Object.fromEntries(
          o.data.alleles.map((a) => [a, "not_tested" as HlaResult]),
        ),
      );
    });
  }, []);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (drug === "") {
      setRun({ kind: "error", message: "Choose a drug." });
      return;
    }
    setRun({ kind: "running" });
    setRanWith(stamp);
    const o = await assessHla(drug, geno);
    setRun(
      o.ok
        ? { kind: "done", data: o.data }
        : { kind: "error", message: o.message },
    );
  };

  return (
    <section aria-labelledby="hla-h" className="mt-8 space-y-4">
      <h2 id="hla-h" className="text-xl font-semibold">
        HLA hypersensitivity check
      </h2>
      <p className="text-sm" data-testid="hla-intro">
        Shows the CPIC guideline wording for the patient's HLA results. It sorts
        risk by genotype; it does not predict whether this patient will react.
        Guideline text copied by one person, not yet checked by a second: grade
        D.
      </p>
      {listing.kind === "unavailable" && (
        <p className="text-sm" data-testid="hla-unavailable">
          HLA check unavailable: {listing.message}
        </p>
      )}
      <form onSubmit={submit} className="space-y-3">
        <label className="block max-w-xs">
          <span className="block text-sm">Drug</span>
          <select
            value={drug}
            onChange={(e) => setDrug(e.target.value)}
            className="mt-1 w-full vp-input"
          >
            <option value="">Choose...</option>
            {drugs.map((d) => (
              <option key={d} value={d}>
                {d}
              </option>
            ))}
          </select>
        </label>
        {alleles.map((a) => (
          <fieldset
            key={a}
            className="flex flex-wrap items-center gap-x-4 gap-y-1"
          >
            <legend className="mb-1 text-sm font-medium">{a}</legend>
            {RESULTS.map((r) => (
              <label
                key={r.value}
                className="flex min-h-target items-center gap-1 text-sm"
              >
                <input
                  type="radio"
                  name={a}
                  value={r.value}
                  checked={geno[a] === r.value}
                  onChange={() => setGeno((g) => ({ ...g, [a]: r.value }))}
                  className="h-4 w-4"
                />
                {r.label}
              </label>
            ))}
          </fieldset>
        ))}
        <button type="submit" className="vp-btn vp-btn-primary">
          Check HLA risk
        </button>
      </form>
      <div aria-live="polite">
        {run.kind === "running" && <p role="status">Checking...</p>}
        {run.kind === "error" && (
          <p
            role="alert"
            className="vp-notice vp-tone-danger"
            data-urgency="Action needed"
          >
            {run.message}
          </p>
        )}
        <StaleBanner ranWith={ranWith} now={stamp} what="This guideline row" />
        {run.kind === "done" && (
          <HlaResult
            data={run.data}
            stale={ranWith !== null && ranWith !== stamp}
          />
        )}
      </div>
    </section>
  );
}

function HlaResult({ data, stale }: { data: HlaResponse; stale: boolean }) {
  return (
    <div
      className={`vp-panel space-y-3 p-4${stale ? " vp-stale" : ""}`}
      data-testid="hla-result"
      data-stale={stale ? "true" : undefined}
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="font-semibold" data-testid="hla-status">
          {STATUS_LABEL[data.status]}
          {data.genotype_row ? `: ${data.genotype_row}` : ""}
        </p>
        <span className="vp-grade">Confidence grade {data.grade}</span>
      </div>
      {data.implication && <p>{data.implication}</p>}
      {data.recommendations.length > 0 && (
        <div className="space-y-3" data-testid="hla-recs">
          {data.recommendations.map((r) => (
            <figure key={r.text} className="space-y-1">
              <blockquote className="vp-quote">
                <p>
                  <span className="vp-hang" aria-hidden="true">
                    “
                  </span>
                  {r.text}
                  <span aria-hidden="true">”</span>
                </p>
              </blockquote>
              <figcaption className="text-sm text-ink-2">
                CPIC recommendation, word for word. Classification:{" "}
                {r.classification}
              </figcaption>
            </figure>
          ))}
        </div>
      )}
      {data.reactions.length > 0 && (
        <p className="text-sm">
          Reactions named in the guideline: {data.reactions.join(", ")}
        </p>
      )}
      {data.hypersensitivity_type && (
        <p className="text-sm">{data.hypersensitivity_type}</p>
      )}
      {data.notes.map((n) => (
        <p key={n} className="text-sm">
          {n}
        </p>
      ))}
      <p className="text-sm">{data.grade_note}</p>
      <p className="text-sm">
        Source: {data.source} ({data.source_locator})
      </p>
    </div>
  );
}
