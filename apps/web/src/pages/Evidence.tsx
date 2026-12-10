import { useEffect, useState } from "react";

type State = { kind: "loading" } | { kind: "unavailable"; reason: string } | { kind: "ready"; count: number };

/**
 * Evidence Library (SPEC §11.3 item 8). The list endpoint arrives with P0-18; until then the
 * page says so instead of showing sample records.
 */
export function Evidence() {
  const [state, setState] = useState<State>({ kind: "loading" });

  useEffect(() => {
    let cancelled = false;
    fetch("/api/v1/evidence/records")
      .then(async (r) => {
        if (!r.ok) throw new Error(`HTTP ${r.status}`);
        const body = (await r.json()) as { items: unknown[] };
        if (!cancelled) setState({ kind: "ready", count: body.items.length });
      })
      .catch((e: unknown) => {
        if (!cancelled) setState({ kind: "unavailable", reason: e instanceof Error ? e.message : String(e) });
      });
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <section aria-labelledby="page-title" className="max-w-2xl space-y-3">
      <h1 id="page-title" className="text-2xl font-semibold">
        Evidence Library
      </h1>
      <p>Every number the engine uses must come from a sourced, verified record shown here.</p>
      <div role="status" className="rounded border border-neutral-300 p-3 dark:border-neutral-700">
        {state.kind === "loading" && "Loading records..."}
        {state.kind === "unavailable" && `Evidence service not available (${state.reason}).`}
        {state.kind === "ready" && `${state.count} records.`}
      </div>
    </section>
  );
}
