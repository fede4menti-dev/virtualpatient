import * as Popover from "@radix-ui/react-popover";
import { BadgeCheck, CircleDashed, CircleHelp, CircleX } from "lucide-react";
import { useState, type ReactNode } from "react";

export type Verification =
  | "verified"
  | "unverified"
  | "disputed"
  | "deprecated"
  | "draft";

export interface Source {
  citation: string;
  doi?: string;
  pmid?: string;
  /** Table, figure or page in the source. */
  locator?: string;
}

export interface Derivation {
  /** What this value is. */
  title: string;
  /** The equation, as text (for example "CL_H = Q_H · fu_b · CL_int / (Q_H + fu_b · CL_int)"). */
  formula?: string;
  inputs?: { name: string; value: string }[];
  sources?: Source[];
  status?: Verification;
  note?: string;
}

const STATUS: Record<Verification, { icon: typeof BadgeCheck; text: string }> =
  {
    verified: { icon: BadgeCheck, text: "Verified by two people" },
    unverified: { icon: CircleDashed, text: "Not verified yet" },
    draft: { icon: CircleDashed, text: "Draft record, not verified" },
    disputed: { icon: CircleHelp, text: "Disputed" },
    deprecated: { icon: CircleX, text: "Deprecated" },
  };

/** The body of a derivation: formula, inputs, sources with links, verification status. */
export function DerivationBody({ d }: { d: Derivation }) {
  const st = d.status ? STATUS[d.status] : null;
  return (
    <div className="space-y-3 text-sm" data-testid="derivation">
      <p className="font-semibold">{d.title}</p>
      {d.formula && (
        <p className="rounded-sm bg-surface-2 px-2 py-1 font-mono text-xs">
          {d.formula}
        </p>
      )}
      {d.inputs && d.inputs.length > 0 && (
        <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
          {d.inputs.map((i) => (
            <div key={i.name} className="contents">
              <dt className="text-ink-2">{i.name}</dt>
              <dd>{i.value}</dd>
            </div>
          ))}
        </dl>
      )}
      {d.sources && d.sources.length > 0 && (
        <ul className="space-y-1">
          {d.sources.map((s) => (
            <li key={s.citation}>
              {s.citation}
              {s.locator && <span className="text-ink-2">, {s.locator}</span>}
              {s.doi && (
                <>
                  {" · "}
                  <a
                    className="text-accent underline underline-offset-2"
                    href={`https://doi.org/${s.doi}`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    doi:{s.doi}
                  </a>
                </>
              )}
              {s.pmid && (
                <>
                  {" · "}
                  <a
                    className="text-accent underline underline-offset-2"
                    href={`https://pubmed.ncbi.nlm.nih.gov/${s.pmid}/`}
                    target="_blank"
                    rel="noreferrer"
                  >
                    PMID {s.pmid}
                  </a>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
      {st && (
        <p className="flex items-center gap-1 text-ink-2">
          <st.icon aria-hidden="true" size={14} strokeWidth={1.5} />
          {st.text}
        </p>
      )}
      {d.note && <p className="text-ink-2">{d.note}</p>}
    </div>
  );
}

/**
 * Click, Enter or hover a value to see where it comes from (brief §4 EvidencePopover, SPEC §11.1
 * "clicking any number opens its derivation"). The trigger keeps the value's own text.
 */
export function EvidencePopover({
  derivation,
  children,
}: {
  derivation: Derivation;
  children: ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [pinned, setPinned] = useState(false);
  return (
    <Popover.Root
      open={open}
      onOpenChange={(o) => {
        setOpen(o);
        setPinned(o);
      }}
    >
      <Popover.Trigger
        className="cursor-help rounded-sm underline decoration-line-strong decoration-dotted underline-offset-4"
        onPointerEnter={() => setOpen(true)}
        onPointerLeave={() => {
          if (!pinned) setOpen(false);
        }}
        aria-label={undefined}
        data-testid="evidence-trigger"
      >
        {children}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Content
          side="bottom"
          align="start"
          sideOffset={4}
          collisionPadding={8}
          className="z-50 w-96 max-w-[calc(100vw-1rem)] rounded-md border border-line bg-surface p-4 text-ink shadow-popover"
          onPointerEnter={() => setOpen(true)}
          onPointerLeave={() => {
            if (!pinned) setOpen(false);
          }}
        >
          <DerivationBody d={derivation} />
        </Popover.Content>
      </Popover.Portal>
    </Popover.Root>
  );
}
