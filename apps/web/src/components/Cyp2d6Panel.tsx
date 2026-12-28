import { serverMessage } from "../sim/demoApi";
import { useEffect, useState } from "react";

/**
 * Pharmacogenomics preview for the Patient Builder (SPEC §4.1, §11.3 item 2, Genomics tab):
 * type a CYP2D6 diplotype, see the activity score, phenotype, the sum behind it and the
 * evidence records. An allele with no record gives no phenotype; an unknown copy number (xN)
 * lists every phenotype it could give instead of assuming two copies.
 */

interface PgxRecord {
  key: string;
  check: string;
  source_locator: string;
  citation_doi: string;
  note: string | null;
}

interface PgxResponse {
  status: "ok" | "unknown_allele" | "invalid";
  message: string | null;
  diplotype: string | null;
  activity_score: string | null;
  score_is_exact: boolean | null;
  phenotype: string | null;
  possible: string[];
  working: string | null;
  grade: string | null;
  grade_reasons: { code: string; message: string }[];
  citation: string;
  records: PgxRecord[];
  bundle_id: string;
  bundle_hash: string;
}

type State =
  | { kind: "idle" }
  | { kind: "loading" }
  | { kind: "ready"; data: PgxResponse }
  | { kind: "error"; message: string };

const sentence = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function Cyp2d6Panel() {
  const [text, setText] = useState("");
  const [state, setState] = useState<State>({ kind: "idle" });

  useEffect(() => {
    const diplotype = text.trim();
    if (diplotype === "") {
      setState({ kind: "idle" });
      return;
    }
    const ctl = new AbortController();
    const t = setTimeout(() => {
      setState({ kind: "loading" });
      fetch("/api/v1/demo/pgx/cyp2d6", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ diplotype }),
        signal: ctl.signal,
      })
        .then(async (r) => {
          if (r.status === 404)
            throw new Error(
              "the demo server is not running (start it with: uv run vp-api-demo)",
            );
          // A bare "HTTP 422" told the reader nothing about their own typing (F-071).
          if (!r.ok) throw new Error(await serverMessage(r));
          setState({ kind: "ready", data: (await r.json()) as PgxResponse });
        })
        .catch((e: unknown) => {
          if (ctl.signal.aborted) return;
          setState({
            kind: "error",
            message: e instanceof Error ? e.message : String(e),
          });
        });
    }, 250);
    return () => {
      clearTimeout(t);
      ctl.abort();
    };
  }, [text]);

  return (
    <section
      aria-labelledby="pgx-title"
      className="grid gap-6 lg:grid-cols-[minmax(0,22rem)_1fr]"
    >
      <div className="space-y-2">
        <h2 id="pgx-title" className="text-xl font-semibold">
          Pharmacogenomics
        </h2>
        <label className="block">
          <span className="block text-sm">
            CYP2D6 diplotype{" "}
            <span className="text-ink-2">
              (star alleles, e.g. *1/*10 or *2/*2xN)
            </span>
          </span>
          <input
            type="text"
            value={text}
            onChange={(e) => setText(e.target.value)}
            autoComplete="off"
            spellCheck={false}
            className={`mt-1 w-full vp-input font-mono ${
              text.trim() === "" ? "vp-hatched" : ""
            }`}
          />
        </label>
        <p className="text-xs text-ink-2">
          Alleles on record: *1, *2, *3, *4, *5, *6, *9, *10, *41. Others are
          refused until their values are sourced.
        </p>
      </div>
      <div aria-live="polite" data-testid="pgx-result">
        {state.kind === "idle" && (
          <p className="vp-hatched vp-panel p-4 text-sm">
            Not given: no phenotype is assumed. Unknown CYP2D6 status widens
            every prediction for drugs it metabolises.
          </p>
        )}
        {state.kind === "loading" && <p role="status">Translating...</p>}
        {state.kind === "error" && (
          <p
            role="alert"
            className="vp-notice vp-tone-danger"
            data-urgency="Action needed"
          >
            CYP2D6 translation unavailable: {state.message}
          </p>
        )}
        {state.kind === "ready" && <Result data={state.data} />}
      </div>
    </section>
  );
}

function Result({ data }: { data: PgxResponse }) {
  if (data.status !== "ok") {
    return (
      <div
        data-testid="pgx-refused"
        className="vp-notice vp-tone-caution vp-hatched"
        data-urgency="Check"
      >
        <p className="font-semibold">
          {data.status === "unknown_allele"
            ? "No phenotype assigned"
            : "Not a diplotype I can read"}
        </p>
        <p className="text-sm">{data.message}</p>
      </div>
    );
  }
  return (
    <div className="space-y-2 vp-panel p-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-xl" data-testid="pgx-phenotype">
          {data.phenotype ? sentence(data.phenotype) : "Indeterminate"}
        </p>
        <span className="vp-grade">Grade {data.grade}</span>
      </div>
      <p className="text-sm">
        {data.diplotype}: activity score{" "}
        <strong data-testid="pgx-score">{data.activity_score}</strong>
        {!data.score_is_exact &&
          " (copy number unknown, so this is the lowest possible score)"}
      </p>
      {data.phenotype === null && (
        <p className="text-sm" data-testid="pgx-possible">
          Could be: {data.possible.join(", ")}. Confirm the copy number to
          decide.
        </p>
      )}
      <details className="vp-fold">
        <summary className="text-sm">How calculated</summary>
        <div className="mt-2 space-y-2 text-sm">
          <p className="font-mono" data-testid="pgx-working">
            {data.working}
          </p>
          <p>
            Phenotype bands: PM AS = 0; IM 0 &lt; AS &lt; 1.25; NM 1.25 to 2.25;
            UM above 2.25.
          </p>
          <p>Source: {data.citation}</p>
          <ul className="list-disc pl-4">
            {data.grade_reasons.map((r) => (
              <li key={r.code}>{r.message}</li>
            ))}
          </ul>
          <table className="text-left text-xs">
            <thead>
              <tr>
                <th className="pr-3">Record</th>
                <th>Where in the source</th>
              </tr>
            </thead>
            <tbody>
              {data.records.map((r) => (
                <tr key={r.key}>
                  <td className="pr-3 align-top font-mono">{r.key}</td>
                  <td>
                    {r.source_locator}
                    {r.note ? ` (${r.note})` : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <p className="text-xs text-ink-2">
            Evidence bundle {data.bundle_id} #{data.bundle_hash.slice(0, 8)}.
          </p>
        </div>
      </details>
    </div>
  );
}
