import { useEffect, useState } from "react";

import type { SaveState } from "../shell/ShellContext";

interface Health {
  status: string;
}

/** Persistent footer (SPEC §11.1, §11.2, brief §5): decision-support notice, research use,
 * system state and whether there is unsaved work. */
export function SafetyFooter({
  save = { kind: "none" },
}: {
  save?: SaveState;
}) {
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
    <footer aria-label="Decision support notice" className="vp-footer">
      <strong data-testid="decision-support-notice">
        Decision support only. Not a prescription.
      </strong>
      <span className="text-ink-2">Research use</span>
      <span className="text-ink-2">KB snapshot: none</span>
      <span className="text-ink-2">Model: none</span>
      <span className="flex items-center gap-2 text-ink-2">
        <span
          aria-hidden="true"
          className={`inline-block h-2 w-2 rounded-full ${
            api === "up"
              ? "bg-accent"
              : api === "down"
                ? "bg-warning"
                : "bg-line-strong"
          }`}
        />
        API:{" "}
        <span
          data-testid="api-status"
          className={api === "down" ? "font-semibold text-warning" : ""}
        >
          {api === "checking"
            ? "checking"
            : api === "up"
              ? "connected"
              : "not reachable"}
        </span>
      </span>
      <span
        data-testid="save-status"
        className={`ml-auto ${save.kind === "dirty" ? "font-semibold text-warning" : "text-ink-2"}`}
      >
        {save.kind === "dirty"
          ? "Unsaved changes"
          : save.kind === "saved"
            ? `Saved ${save.at ?? ""}`.trim()
            : "Nothing unsaved"}
      </span>
    </footer>
  );
}
