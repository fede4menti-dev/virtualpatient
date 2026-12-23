import { Calculator, FileInput, Keyboard, Users } from "lucide-react";
import type { ReactNode } from "react";

export type Provenance =
  | { kind: "typed" }
  | { kind: "imported"; from: string }
  | { kind: "derived"; how: string }
  | { kind: "imputed"; note: string };

const META = {
  typed: { icon: Keyboard, word: "Typed" },
  imported: { icon: FileInput, word: "Imported" },
  derived: { icon: Calculator, word: "Derived" },
  imputed: { icon: Users, word: "Imputed" },
} as const;

/**
 * A form field that says where its value came from (brief §4, §6.4): typed, imported (with its
 * place in the file), derived, or imputed from a population default (hatched and labelled, SPEC
 * §11.3). Imported and imputed values look different from typed ones.
 */
export function ProvenanceField({
  label,
  htmlFor,
  provenance,
  hint,
  error,
  children,
}: {
  label: ReactNode;
  htmlFor: string;
  provenance: Provenance;
  hint?: ReactNode;
  error?: string | null;
  children: ReactNode;
}) {
  const { icon: Icon, word } = META[provenance.kind];
  const detail =
    provenance.kind === "imported"
      ? provenance.from
      : provenance.kind === "derived"
        ? provenance.how
        : provenance.kind === "imputed"
          ? provenance.note
          : null;
  const look =
    provenance.kind === "imputed"
      ? "vp-hatched border-dashed"
      : provenance.kind === "imported"
        ? "border-info-line bg-info-bg"
        : provenance.kind === "derived"
          ? "border-line bg-surface-2"
          : "border-transparent";
  return (
    <div
      className="space-y-1"
      data-provenance={provenance.kind}
      data-testid="provenance-field"
    >
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <label htmlFor={htmlFor} className="font-medium">
          {label}
        </label>
        {provenance.kind !== "typed" && (
          <span className="flex items-center gap-1 text-xs text-ink-2">
            <Icon aria-hidden="true" size={14} strokeWidth={1.5} />
            {word}
            {detail ? `: ${detail}` : ""}
          </span>
        )}
      </div>
      <div className={`rounded-sm border p-1 ${look}`}>{children}</div>
      {hint && !error && <p className="text-xs text-ink-2">{hint}</p>}
      {error && (
        <p className="text-xs text-critical" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
