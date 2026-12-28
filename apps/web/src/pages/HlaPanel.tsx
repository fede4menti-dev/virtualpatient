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
  const [byDrug, setByDrug] = useState<Record<string, string[]>>({});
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
      setByDrug(o.data.alleles_by_drug ?? {});
      setGeno(
        Object.fromEntries(
          o.data.alleles.map((a) => [a, "not_tested" as HlaResult]),
        ),
      );
    });
  }, []);

  // What the chosen drug's table reads, what this screen can take, and what it would ignore.
  const needed = drug === "" ? [] : (byDrug[drug] ?? alleles);
  const canEnter =
    needed.length > 0 && needed.every((a) => alleles.includes(a));
  const shown =
    drug === "" ? alleles : needed.filter((a) => alleles.includes(a));
  // When nothing about this drug can be entered, the note above says so and listing what
  // would be ignored on top of it is noise.
  const ignored =
    drug === "" || !canEnter ? [] : alleles.filter((a) => !needed.includes(a));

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
        {/* Only the alleles the chosen drug's own table reads. Before this, both
            carbamazepine alleles were offered for every drug, so nine combinations of radios
            gave abacavir the same answer (docs/FAULT_LIST.md F-103). */}
        {drug !== "" && needed.length > 0 && !canEnter && (
          <p
            role="status"
            className="vp-notice vp-tone-caution text-sm"
            data-testid="hla-needs-allele"
          >
            {drug} is assessed on {needed.join(" and ")}, which this screen
            cannot take yet: its guideline table has not been read, so nothing
            entered here would be used. Check the guideline directly.
          </p>
        )}
        {ignored.length > 0 && (
          <p
            role="status"
            className="text-sm text-ink-2"
            data-testid="hla-ignored"
          >
            {ignored.join(" and ")} {ignored.length === 1 ? "is" : "are"} not
            used for {drug}: its table is by{" "}
            {needed.length > 0 ? needed.join(" and ") : "another allele"} only.
            {ignored.some((a) => geno[a] && geno[a] !== "not_tested")
              ? " What is entered there will not be read."
              : ""}
          </p>
        )}
        {shown.map((a) => (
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
        <div>
          <p className="font-semibold" data-testid="hla-status">
            {STATUS_LABEL[data.status]}
            {data.genotype_row ? `: ${data.genotype_row}` : ""}
          </p>
          {/* The guideline's own row reads "negative" for an allele it was allowed to assume,
              so printed alone it asserted a result the patient does not have (F-104). The
              assumption is stated here, beside the claim, not paragraphs below it. */}
          {(data.assumed_negative ?? []).length > 0 && (
            <p className="text-sm text-warning" data-testid="hla-assumed">
              {(data.assumed_negative ?? []).join(" and ")} was not tested. This
              row assumes it is negative, which CPIC 2017 Table 2 footnote a
              allows when the other allele was tested. It is not a result for
              this patient.
            </p>
          )}
        </div>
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
