import { useApiHealth } from "../hooks/useApiHealth";
import type { Provenance, SaveState } from "../shell/ShellContext";

/** Persistent footer (SPEC §11.1, §11.2, brief §5): decision-support notice, research use,
 * system state and whether there is unsaved work. */
export function SafetyFooter({
  save = { kind: "none" },
  provenance = null,
}: {
  save?: SaveState;
  provenance?: Provenance | null;
}) {
  const api = useApiHealth();

  return (
    <footer aria-label="Decision support notice" className="vp-footer">
      <strong data-testid="decision-support-notice">
        Decision support only. Not a prescription.
      </strong>
      <span className="text-ink-2">Research use</span>
      {/* The identifiers of whatever produced the result on screen. "none" is the honest
          reading while nothing has been run; it used to be printed after a run as well
          (docs/FAULT_LIST.md F-126). */}
      <span className="text-ink-2" data-testid="kb-snapshot">
        KB snapshot:{" "}
        {provenance ? (
          <span className="vp-mono" title={provenance.kb}>
            {provenance.kb.slice(0, 12)}
          </span>
        ) : (
          "none"
        )}
      </span>
      <span className="text-ink-2" data-testid="model-version">
        Model:{" "}
        {provenance ? (
          <span
            className="vp-mono"
            title={`${provenance.solver}, commit ${provenance.commit}`}
          >
            {provenance.commit.slice(0, 7)}
          </span>
        ) : (
          "none"
        )}
      </span>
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
