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
      className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-neutral-300 bg-neutral-100 px-4 py-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
    >
      <strong data-testid="decision-support-notice">Decision support only. Not a prescription.</strong>
      <span>KB snapshot: none</span>
      <span>Model: none</span>
      <span>
        API:{" "}
        <span data-testid="api-status" className={api === "down" ? "text-caution dark:text-caution-dark" : ""}>
          {api === "checking" ? "checking" : api === "up" ? "connected" : "not reachable"}
        </span>
      </span>
    </footer>
  );
}
