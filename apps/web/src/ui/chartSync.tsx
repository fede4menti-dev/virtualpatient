import {
  createContext,
  useContext,
  useMemo,
  useState,
  type ReactNode,
} from "react";

/**
 * One shared crosshair time for every chart (and the body-map scrubber) inside the provider
 * (brief §7.1): hovering one chart moves the crosshair on all of them, at the same time point.
 */
export interface ChartSync {
  time: number | null;
  setTime: (t: number | null) => void;
}

const Ctx = createContext<ChartSync | null>(null);

export function ChartSyncProvider({ children }: { children: ReactNode }) {
  const [time, setTime] = useState<number | null>(null);
  const value = useMemo(() => ({ time, setTime }), [time]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

/** The shared crosshair, or null outside a provider (the chart then keeps its own). */
export function useChartSync(): ChartSync | null {
  return useContext(Ctx);
}
