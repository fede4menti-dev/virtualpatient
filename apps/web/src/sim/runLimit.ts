/**
 * A ceiling on how long one run may take before the page gives up.
 *
 * A hung request left the screen on "Simulating…" for as long as the tab stayed open, with
 * nothing to show and nothing to press (docs/FAULT_LIST.md F-111). A run that passes the
 * ceiling is abandoned and said so, which is a different thing from a run the user stopped.
 */

/** Longest a single run may take. The engine's own work is seconds, not minutes. */
export const RUN_TIMEOUT_MS = 120_000;

/** What the page says when a run passed the ceiling. */
export function runTimeoutMessage(ms: number): string {
  return `No answer after ${ms / 1000} seconds, so the run was abandoned. Nothing was changed. Check that the server is still running and try again.`;
}

export interface Deadline {
  /** True once the ceiling passed and the run was abandoned. */
  timedOut: () => boolean;
  /** Call when the run finished, however it finished. */
  clear: () => void;
}

/**
 * How long this page allows a run, in ms.
 *
 * The browser tests set `window.__vpRunTimeoutMs` so the ceiling can be reached in a test
 * without waiting two minutes for it. Nothing in the app writes it.
 */
export function runTimeoutMs(): number {
  const override = (window as unknown as { __vpRunTimeoutMs?: unknown })
    .__vpRunTimeoutMs;
  return typeof override === "number" && override > 0
    ? override
    : RUN_TIMEOUT_MS;
}

/** Abort `ctl` once the ceiling passes. */
export function runDeadline(
  ctl: AbortController,
  ms: number = runTimeoutMs(),
): Deadline {
  let fired = false;
  const id = setTimeout(() => {
    fired = true;
    ctl.abort();
  }, ms);
  return {
    timedOut: () => fired,
    clear: () => clearTimeout(id),
  };
}
