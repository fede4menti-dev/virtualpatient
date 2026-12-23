import { useEffect, useRef, useState } from "react";

/**
 * Width of a chart's container in CSS pixels, kept up to date with a ResizeObserver. Charts
 * draw at this width (viewBox = real pixels) so their text is never scaled below its set
 * size on a phone (P13 no thin small text).
 */
export function useChartWidth<T extends HTMLElement>(
  fallback: number,
  min: number,
) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const update = () =>
      setWidth(Math.max(min, Math.round(el.getBoundingClientRect().width)));
    update();
    const ro = new ResizeObserver(update);
    ro.observe(el);
    return () => ro.disconnect();
  }, [min]);
  return [ref, width] as const;
}
