/**
 * Whether the API is answering, now rather than at page load.
 *
 * The footer checked /health once when it mounted and kept the answer for the life of the
 * page, so it read "API: connected" in green while every request on the screen was failing
 * (docs/FAULT_LIST.md F-110). A badge that reports system state has to be re-read, or it is
 * worse than no badge at all.
 */

export type ApiHealth = "checking" | "up" | "down";

/** How often the footer re-reads /health while the page is open. */
export const HEALTH_INTERVAL_MS = 30_000;
/** A health check that has not answered by then counts as not answering. */
export const HEALTH_TIMEOUT_MS = 5_000;

type Listener = () => void;
const listeners = new Set<Listener>();

/**
 * Tell the health check that a request has just failed.
 *
 * Called by the API wrappers when a call could not be reached or the server answered 5xx, so
 * the badge is re-read at once instead of at the next interval.
 */
export function noteApiTrouble(): void {
  for (const l of listeners) l();
}

/** Listen for a failed request. Returns the unsubscribe function. */
export function onApiTrouble(l: Listener): () => void {
  listeners.add(l);
  return () => {
    listeners.delete(l);
  };
}

interface HealthBody {
  status: string;
  saves_patients?: boolean;
}

/**
 * Whether this deployment can save patients and runs.
 *
 * Asked once, from /health. The screen used to find out by requesting /api/v1/patients and
 * reading the 404, which the browser logs as a failed request on every page load: a working
 * app looked broken in the console (docs/FAULT_LIST.md F-160).
 *
 * "unknown" when /health itself could not be read, which is not the same as "no": a server
 * that cannot be reached must not be reported as one that has saving switched off, so the
 * caller goes on and asks, and says what it finds.
 */
export async function savesPatients(): Promise<"yes" | "no" | "unknown"> {
  try {
    const r = await fetch("/health");
    if (!r.ok) return "unknown";
    const body = (await r.json()) as HealthBody;
    if (typeof body.saves_patients !== "boolean") return "unknown";
    return body.saves_patients ? "yes" : "no";
  } catch {
    return "unknown";
  }
}

/** One check. Never throws: anything but a healthy answer is "down". */
export async function checkHealth(
  signal?: AbortSignal,
): Promise<"up" | "down"> {
  const timer = new AbortController();
  const stop = setTimeout(() => timer.abort(), HEALTH_TIMEOUT_MS);
  const onOuter = () => timer.abort();
  signal?.addEventListener("abort", onOuter);
  try {
    const r = await fetch("/health", { signal: timer.signal });
    if (!r.ok) return "down";
    const body = (await r.json()) as HealthBody;
    return body.status === "ok" ? "up" : "down";
  } catch {
    return "down";
  } finally {
    clearTimeout(stop);
    signal?.removeEventListener("abort", onOuter);
  }
}
