import { useCallback, useEffect, useRef, useState } from "react";

/**
 * A table too wide for the screen, with an honest hint that there is more to the right.
 *
 * A bare overflow-x-auto gave no sign at all: on a phone the Validation table's pass/fail
 * column, which is the acceptance criterion, simply was not there (docs/FAULT_LIST.md F-054).
 * The hint appears only while something is in fact cut off, and goes once it is scrolled to.
 */
export function TableScroller({
  children,
  label,
}: {
  children: React.ReactNode;
  /** What is cut off, for the hint: "two more columns" reads better than "more". */
  label: string;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState(false);
  const measure = useCallback(() => {
    const el = box.current;
    if (!el) return;
    setMore(el.scrollWidth - el.clientWidth - el.scrollLeft > 4);
  }, []);
  useEffect(() => {
    measure();
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [measure, children]);
  return (
    <div className="relative">
      <div ref={box} className="overflow-x-auto" onScroll={measure}>
        {children}
      </div>
      {more && (
        <p
          className="mt-1 text-xs text-ink-2"
          data-testid="scroll-hint"
          role="note"
        >
          Scroll sideways in the table to read {label}.
        </p>
      )}
    </div>
  );
}
