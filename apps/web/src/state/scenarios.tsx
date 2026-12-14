import {
  createContext,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

import type { ClinicianRequest, ClinicianResponse } from "../sim/clinicianApi";

/** One simulated scenario: the request as sent and the server's answer. */
export interface Scenario {
  req: ClinicianRequest;
  data: ClinicianResponse;
}

interface Scenarios {
  /** The run kept for comparison ("scenario A"). */
  a: Scenario | null;
  /** The latest finished run on the Simulate page ("scenario B" when it differs from A). */
  latest: Scenario | null;
  keepA: (s: Scenario | null) => void;
  setLatest: (s: Scenario | null) => void;
}

const Ctx = createContext<Scenarios | null>(null);

/**
 * What-if scenarios shared by Simulate and Compare (SPEC §11.3 item 6). Held in memory for this
 * browser tab only: a reload clears them, and the Compare page says so. Saving a run keeps it
 * on the server instead.
 */
export function ScenarioProvider({ children }: { children: ReactNode }) {
  const [a, keepA] = useState<Scenario | null>(null);
  const [latest, setLatest] = useState<Scenario | null>(null);
  const value = useMemo(() => ({ a, latest, keepA, setLatest }), [a, latest]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useScenarios(): Scenarios {
  const s = useContext(Ctx);
  if (!s) throw new Error("useScenarios outside ScenarioProvider");
  return s;
}

/** A and B are different runs (a run compared with itself shows nothing). */
export const isPair = (a: Scenario | null, b: Scenario | null): b is Scenario =>
  a !== null &&
  b !== null &&
  a.data.snapshot.snapshot_id !== b.data.snapshot.snapshot_id;
