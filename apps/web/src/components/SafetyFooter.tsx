import { useEffect, useState } from "react";

interface Health {
  status: string;
}

/** Persistent footer (SPEC §11.1, §11.2): decision-support notice plus system state. */
export function SafetyFooter() {
  const [api, setApi] = useState<"checking" | "up" | "down">("checking");

  useEffect(() => {
    let cancelled = false;
    fetch("/health")
      .then(async (r) => (r.ok ? ((await r.json()) as Health) : null))
      .then((h) => !cancelled && setApi(h?.status === "ok" ? "up" : "down"))
      .catch(() => !cancelled && setApi("down"));
    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <footer
      aria-label="Decision support notice"
      className="flex flex-wrap items-center gap-x-6 gap-y-1 border-t border-[var(--vp-line)] bg-[var(--vp-surface)] px-4 py-2.5 text-sm md:px-6"
    >
      <strong data-testid="decision-support-notice">Decision support only. Not a prescription.</strong>
      <span className="text-[var(--vp-ink-2)]">KB snapshot: none</span>
      <span className="text-[var(--vp-ink-2)]">Model: none</span>
      <span className="flex items-center gap-1.5 text-[var(--vp-ink-2)]">
        <span
          aria-hidden="true"
          className={`inline-block h-2 w-2 rounded-full ${
            api === "up" ? "bg-[var(--vp-signal)]" : api === "down" ? "bg-caution dark:bg-caution-dark" : "bg-neutral-400"
          }`}
        />
        API:{" "}
        <span data-testid="api-status" className={api === "down" ? "font-semibold text-caution dark:text-caution-dark" : ""}>
          {api === "checking" ? "checking" : api === "up" ? "connected" : "not reachable"}
        </span>
      </span>
    </footer>
  );
}
