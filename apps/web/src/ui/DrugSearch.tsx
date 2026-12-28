import { Search } from "lucide-react";
import { useId, useMemo, useRef, useState, type KeyboardEvent } from "react";

import { tallMan } from "./format";

export interface DrugEntry {
  id: string;
  generic: string;
  brands: string[];
  drugClass: string;
  /** Codes such as an RxNorm or dm+d id, shown as written. */
  codes: string[];
  /** Formulations with strength, e.g. "Solution for injection 5 mg/mL". */
  forms: string[];
  /** A drug model exists in the library; others can be found but not simulated. */
  modelled: boolean;
}

const MAX_RESULTS = 12;

/**
 * What this list can actually be searched by, read off the list itself.
 *
 * The box invited a brand, a class or a code while every entry carried none of them, so three
 * of the four promised ways to search silently matched nothing (docs/FAULT_LIST.md F-108).
 */
export function searchableBy(drugs: readonly DrugEntry[]): string {
  const parts = ["Generic name"];
  if (drugs.some((d) => d.brands.length > 0)) parts.push("brand");
  if (drugs.some((d) => d.drugClass.trim() !== "")) parts.push("class");
  if (drugs.some((d) => d.codes.length > 0)) parts.push("code");
  return parts.length === 1 ? parts[0]! : `${parts.join(", ")}`;
}

/** Lower-case text the query is matched against: generic, brands, class and codes. */
function haystack(d: DrugEntry): string {
  return [d.generic, ...d.brands, d.drugClass, ...d.codes]
    .join(" ")
    .toLowerCase();
}

/**
 * Drug search (brief §4): a combobox matching generic name, brand, class or code. Each result
 * shows the name in Tall Man lettering (brief §6.3), the brands, the class and the forms with
 * strength, and says whether the drug has a model. Arrow keys move, Enter picks, Escape clears.
 */
export function DrugSearch({
  drugs,
  onPick,
  label = "Find a drug",
  loadFailed = false,
}: {
  drugs: DrugEntry[];
  onPick: (d: DrugEntry) => void;
  label?: string;
  /** The catalogue could not be fetched, so an empty result is not a spelling mistake. */
  loadFailed?: boolean;
}) {
  const [q, setQ] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const inputId = useId();
  const listId = useId();
  const input = useRef<HTMLInputElement>(null);
  const index = useMemo(
    () => drugs.map((d) => [d, haystack(d)] as const),
    [drugs],
  );
  const terms = q.trim().toLowerCase().split(/\s+/).filter(Boolean);
  const results = terms.length
    ? index
        .filter(([, h]) => terms.every((t) => h.includes(t)))
        .map(([d]) => d)
        .slice(0, MAX_RESULTS)
    : [];
  const show = open && terms.length > 0;

  const pick = (d: DrugEntry) => {
    onPick(d);
    setQ("");
    setOpen(false);
    setActive(0);
  };
  const onKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") {
      setOpen(true);
      setActive((a) => Math.min(results.length - 1, a + 1));
    } else if (e.key === "ArrowUp") setActive((a) => Math.max(0, a - 1));
    else if (e.key === "Enter" && show && results[active])
      pick(results[active]);
    else if (e.key === "Escape") {
      if (show) setOpen(false);
      else setQ("");
    } else return;
    e.preventDefault();
  };

  return (
    <div className="relative space-y-1" data-testid="drug-search">
      <label htmlFor={inputId} className="block font-semibold">
        {label}
      </label>
      <div className="relative">
        <Search
          aria-hidden="true"
          size={16}
          strokeWidth={1.5}
          className="pointer-events-none absolute top-1/2 left-2 -translate-y-1/2 text-ink-2"
        />
        <input
          ref={input}
          id={inputId}
          role="combobox"
          aria-expanded={show}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={
            show && results[active]
              ? `${listId}-${results[active].id}`
              : undefined
          }
          className="vp-input w-full pl-8"
          placeholder={searchableBy(drugs)}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setOpen(true);
            setActive(0);
          }}
          onKeyDown={onKey}
          onBlur={() => setOpen(false)}
          autoComplete="off"
          spellCheck={false}
        />
      </div>
      <p className="sr-only" aria-live="polite">
        {show
          ? `${results.length} ${results.length === 1 ? "result" : "results"}`
          : ""}
      </p>
      {show && (
        <ul
          id={listId}
          role="listbox"
          aria-label="Matching drugs"
          className="vp-popover absolute right-0 left-0 z-30 max-h-96 overflow-auto p-1"
        >
          {results.length === 0 ? (
            <li
              role="option"
              aria-selected={false}
              aria-disabled="true"
              className="px-3 py-2 text-ink-2"
            >
              {loadFailed
                ? "The drug list could not be loaded, so nothing can be found here. Reload the page to try again; a medicine with no model can still be added by name."
                : `No drug matches "${q}". This list can be searched by ${searchableBy(drugs).toLowerCase()}.`}
            </li>
          ) : (
            results.map((d, i) => (
              <li
                key={d.id}
                id={`${listId}-${d.id}`}
                role="option"
                aria-selected={i === active}
                className={`cursor-pointer rounded-sm px-3 py-2 ${i === active ? "bg-accent-soft" : ""}`}
                onMouseDown={(e) => e.preventDefault()}
                onMouseEnter={() => setActive(i)}
                onClick={() => pick(d)}
                data-testid="drug-option"
              >
                <span className="flex flex-wrap items-baseline justify-between gap-2">
                  <span className="font-semibold">{tallMan(d.generic)}</span>
                  <span
                    className={`text-sm ${d.modelled ? "text-ink" : "text-ink-2"}`}
                  >
                    {d.modelled
                      ? "Model available"
                      : "No model yet: cannot simulate"}
                  </span>
                </span>
                <span className="block text-sm text-ink-2">
                  {[
                    d.brands.length ? d.brands.map(tallMan).join(", ") : null,
                    d.drugClass,
                  ]
                    .filter(Boolean)
                    .join(". ")}
                </span>
                {d.forms.length > 0 && (
                  <span className="block text-sm">{d.forms.join("; ")}</span>
                )}
                {d.codes.length > 0 && (
                  <span className="block font-mono text-sm text-ink-2">
                    {d.codes.join("  ")}
                  </span>
                )}
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}
