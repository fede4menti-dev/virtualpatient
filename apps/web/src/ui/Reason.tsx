/**
 * A reason a clinician reads, with the engine's own code kept out of the sentence.
 *
 * The engine names every rule it applies, which a report and a bug report both need. On
 * screen it belongs after the sentence and in quiet type: a warning that opened with
 * "RANGE_NOT_STATED_IN_SOURCE:" made the reader step over a machine word to reach the thing
 * they had to act on (docs/FAULT_LIST.md F-078).
 */

/** Splits "the sentence [SOME_CODE]" into its sentence and its code. */
export function splitReason(text: string): {
  said: string;
  code: string | null;
} {
  const m = /^(.*?)\s*\[([A-Z][A-Z0-9_]*)\]\s*$/.exec(text);
  return m ? { said: m[1]!, code: m[2]! } : { said: text, code: null };
}

export function Reason({ text }: { text: string }) {
  const { said, code } = splitReason(text);
  return (
    <>
      {said}
      {code && (
        <>
          {" "}
          <span className="text-xs text-ink-2" data-testid="reason-code">
            {code}
          </span>
        </>
      )}
    </>
  );
}
