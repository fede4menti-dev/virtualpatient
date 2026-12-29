import { useEffect, useState } from "react";

import { listDrugs, type DrugInfo } from "./clinicianApi";
import { popPkDrugs } from "./poppkApi";

/**
 * One drug model the app can run, whichever engine runs it.
 *
 * The app has two engines: the whole-body physiology model, whose drug values come from the
 * knowledge base or are typed in, and the published population models, whose parameters
 * come from one paper each. Both predict blood levels and neither is validated, so a reader
 * asking "what can this app model" must be shown both. Listing one told them the app had
 * half of what it has (docs/FAULT_LIST.md F-194).
 */
export interface ModelRow extends DrugInfo {
  /** Where this model's numbers come from, in the reader's words. */
  engine: string;
}

export const WHOLE_BODY =
  "Whole-body physiology and knowledge-base drug values";
export const PUBLISHED = "Published population model";

export type ModelLoad =
  | { kind: "loading" }
  | { kind: "ready"; drugs: ModelRow[] }
  | { kind: "error"; message: string };

/**
 * Every model this server can run, from both engines, asked for once per mount.
 *
 * A server that serves neither list is an error. A server that serves one is not: an older
 * build has no published models to offer, and the screen should still report what it has.
 */
export function useModels(): ModelLoad {
  const [load, setLoad] = useState<ModelLoad>({ kind: "loading" });
  useEffect(() => {
    let live = true;
    void Promise.all([listDrugs(), popPkDrugs()]).then(([whole, published]) => {
      if (!live) return;
      const rows: ModelRow[] = [];
      if (whole.ok)
        rows.push(...whole.data.map((d) => ({ ...d, engine: WHOLE_BODY })));
      if (published.ok)
        rows.push(
          ...published.data.drugs.map((d) => ({
            id: d.drug_id,
            name: d.name,
            routes: d.routes,
            blocked_routes: d.blocked_routes,
            engine: PUBLISHED,
          })),
        );
      setLoad(
        whole.ok || published.ok
          ? { kind: "ready", drugs: rows }
          : { kind: "error", message: whole.message },
      );
    });
    return () => {
      live = false;
    };
  }, []);
  return load;
}
