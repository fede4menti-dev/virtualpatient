/**
 * Browser storage that never throws.
 *
 * A browser set to block site data (Safari "Prevent cross-site tracking" on an embedded
 * page, Chrome's "Block all cookies", or a private window with storage disabled) makes
 * `localStorage` throw on access rather than return null. An unguarded read at start-up
 * therefore left the clinician with a blank white page and no way to recover (F-030).
 *
 * Every read also has to survive a value that is not what this version expects: storage is
 * shared with older builds of the app and with anything else on the same origin.
 */

function area(): Storage | null {
  try {
    const s = window.localStorage;
    const probe = "vp-probe";
    s.setItem(probe, probe);
    s.removeItem(probe);
    return s;
  } catch {
    return null;
  }
}

let cached: Storage | null | undefined;

function store(): Storage | null {
  if (cached === undefined) cached = area();
  return cached;
}

/** True when this browser lets the app remember anything between visits. */
export function storageAvailable(): boolean {
  return store() !== null;
}

/** The stored text for ``key``, or null when storage is blocked or the key is unset. */
export function readText(key: string): string | null {
  try {
    return store()?.getItem(key) ?? null;
  } catch {
    return null;
  }
}

/** Store text. Silently does nothing when storage is blocked: nothing clinical lives here. */
export function writeText(key: string, value: string): void {
  try {
    store()?.setItem(key, value);
  } catch {
    /* a full or blocked store is not worth interrupting the clinician for */
  }
}

/** A stored JSON value, or ``fallback`` when it is missing, blocked or not the right shape. */
export function readJson<T>(
  key: string,
  fallback: T,
  accepts: (v: unknown) => v is T,
): T {
  const raw = readText(key);
  if (raw === null) return fallback;
  try {
    const parsed: unknown = JSON.parse(raw);
    return accepts(parsed) ? parsed : fallback;
  } catch {
    return fallback;
  }
}

export function writeJson(key: string, value: unknown): void {
  try {
    writeText(key, JSON.stringify(value));
  } catch {
    /* a value that cannot be serialised is simply not remembered */
  }
}
