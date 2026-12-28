import {
  createContext,
  useCallback,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

/**
 * Which boxes in a form are refusing their value, so the form's own button can say so.
 *
 * Every Num field already prints why it will not take a value, but the surrounding form knew
 * nothing about it: "Run interaction" stayed live with a refused dose count in the form, and
 * pressing it did nothing at all, with no word about which box to look at
 * (docs/FAULT_LIST.md F-191). A field registers its message here while it is refusing, and
 * the form reads the list.
 *
 * A form with no provider around it behaves as before: register() does nothing and the list
 * is empty, so no screen is forced to adopt this.
 */
type Issues = {
  register: (id: string, label: string | null) => void;
  issues: { id: string; label: string }[];
};

const Ctx = createContext<Issues>({ register: () => {}, issues: [] });

export function FieldIssues({ children }: { children: ReactNode }) {
  const [map, setMap] = useState<Record<string, string>>({});
  const register = useCallback((id: string, label: string | null) => {
    setMap((prev) => {
      if (label === null) {
        if (!(id in prev)) return prev;
        const next = { ...prev };
        delete next[id];
        return next;
      }
      if (prev[id] === label) return prev;
      return { ...prev, [id]: label };
    });
  }, []);
  const issues = useMemo(
    () => Object.entries(map).map(([id, label]) => ({ id, label })),
    [map],
  );
  const value = useMemo(() => ({ register, issues }), [register, issues]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** The boxes refusing their value right now, in no particular order. */
export function useFieldIssues(): { id: string; label: string }[] {
  return useContext(Ctx).issues;
}

/** Used by the field itself; not for screens. */
export function useRegisterIssue(): Issues["register"] {
  return useContext(Ctx).register;
}

/** One sentence naming the boxes to look at, or null when nothing is refused. */
export function issuesSentence(
  issues: { label: string }[],
  action: string,
): string | null {
  if (issues.length === 0) return null;
  const names = issues.map((i) => i.label);
  const list =
    names.length === 1
      ? names[0]
      : `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
  return `${action} is waiting on ${names.length === 1 ? "a box" : `${names.length} boxes`} that cannot be used as typed: ${list}. Each one says what it will take.`;
}
