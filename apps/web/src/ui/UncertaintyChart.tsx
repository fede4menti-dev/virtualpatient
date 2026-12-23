import { BandChart, type BandChartProps } from "../components/BandChart";
import { ChartSyncProvider } from "./chartSync";

/**
 * The concentration-time chart of the brief (§7.1): median line, 5th to 95th percentile band
 * (optional lighter 2.5th to 97.5th), target window, labelled thresholds, dose markers, log
 * toggle, a crosshair shared with every chart in the same ``ChartSyncProvider``, measured
 * levels as points, PNG/SVG/CSV download and a table view. It is the app's BandChart.
 */
export const UncertaintyChart = BandChart;
export type UncertaintyChartProps = BandChartProps;

/**
 * Small multiples (brief §7.1): one chart per compartment instead of many curves in one plot.
 * All panels share one concentration scale when ``sameScale`` is set (the default), so their
 * heights can be compared, and one crosshair.
 */
export function SmallMultiples({
  charts,
  sameScale = true,
}: {
  charts: UncertaintyChartProps[];
  sameScale?: boolean;
}) {
  const top = sameScale
    ? Math.max(...charts.map((c) => Math.max(...(c.p975 ?? c.p95))))
    : undefined;
  return (
    <ChartSyncProvider>
      <div className="grid gap-6 lg:grid-cols-2" data-testid="small-multiples">
        {charts.map((c) => (
          <BandChart key={c.title} {...c} yTopAtLeast={top ?? c.yTopAtLeast} />
        ))}
      </div>
    </ChartSyncProvider>
  );
}
