import {
  type KeyboardEvent,
  Suspense,
  lazy,
  useEffect,
  useId,
  useMemo,
  useState,
} from "react";

import { type ClinicianResponse, showUnit } from "../sim/clinicianApi";
import { BandChart } from "./BandChart";
import { CONTOUR_TISSUE, DISTRIBUTED_TISSUES } from "./body3d/geometry";
import { useTokenColors } from "./body3d/useTokenColors";
import { formatNumber, formatSpan } from "../ui/format";

/**
 * The 3D view loads only when it is opened. It brings a WebGL renderer with it, which is far
 * larger than the rest of this page, and a reader who stays on the flat diagram should not
 * pay for it.
 */
const BodyModel3D = lazy(() => import("./body3d/BodyModel3D"));

/** The colours the 3D view needs, resolved from the page's own tokens. */
const TOKEN_NAMES = [
  "--vp-seq-1",
  "--vp-seq-2",
  "--vp-seq-3",
  "--vp-seq-4",
  "--vp-seq-5",
  "--vp-organ-line",
  "--vp-accent",
  "--vp-ink-2",
] as const;

/** Where the body faces, in degrees about its own vertical axis. */
const FACINGS = [
  { deg: 0, label: "Front" },
  { deg: 90, label: "Left side" },
  { deg: 180, label: "Back" },
  { deg: 270, label: "Right side" },
] as const;

/** 0 to 359, whichever way the body has been dragged. */
const wrap = (deg: number) => ((deg % 360) + 360) % 360;

/**
 * Body map (SPEC §11.3 item 5): each organ shaded by its median level at the chosen time, on a
 * schematic body (not an anatomical drawing). Shade is never the only cue: the list beside it
 * gives every organ's median and 90% range in words, and choosing an organ draws its curve.
 */

type Shape =
  | { kind: "ellipse"; cx: number; cy: number; rx: number; ry: number }
  | { kind: "rect"; x: number; y: number; w: number; h: number; r: number };

const e = (cx: number, cy: number, rx: number, ry: number): Shape => ({
  kind: "ellipse",
  cx,
  cy,
  rx,
  ry,
});
const r = (x: number, y: number, w: number, h: number, rr: number): Shape => ({
  kind: "rect",
  x,
  y,
  w,
  h,
  r: rr,
});

/** The body outline. Skin is shown as this outline's band. */
const SILHOUETTE: Shape[] = [
  e(100, 40, 27, 27),
  r(90, 62, 20, 18, 4),
  r(56, 76, 88, 172, 26),
  r(30, 84, 22, 160, 11),
  r(148, 84, 22, 160, 11),
  r(62, 226, 34, 186, 15),
  r(104, 226, 34, 186, 15),
];

/** Patient's right is the viewer's left, as on a chest film. Order = drawing order. */
const ORGANS: { tissue: string; name: string; shapes: Shape[] }[] = [
  { tissue: "brain", name: "Brain", shapes: [e(100, 37, 18, 14)] },
  {
    tissue: "lung",
    name: "Lungs",
    shapes: [e(83, 112, 14, 25), e(117, 112, 14, 25)],
  },
  { tissue: "heart", name: "Heart", shapes: [e(103, 128, 10, 11)] },
  { tissue: "liver", name: "Liver", shapes: [e(84, 160, 22, 12)] },
  {
    tissue: "kidney",
    name: "Kidneys",
    shapes: [e(72, 186, 7, 11), e(128, 186, 7, 11)],
  },
  {
    tissue: "gut",
    name: "Gut, pancreas, spleen",
    shapes: [r(82, 178, 36, 46, 12)],
  },
  { tissue: "gonads", name: "Gonads", shapes: [e(100, 240, 9, 6)] },
  {
    tissue: "muscle",
    name: "Muscle",
    shapes: [r(34, 98, 14, 62, 7), r(152, 98, 14, 62, 7)],
  },
  {
    tissue: "adipose",
    name: "Fat (adipose)",
    shapes: [e(71, 262, 7, 20), e(129, 262, 7, 20)],
  },
  {
    tissue: "bone",
    name: "Bone",
    shapes: [r(83, 250, 8, 96, 4), r(109, 250, 8, 96, 4)],
  },
];
const SKIN = { tissue: "skin", name: "Skin (body outline)" };
const NAMES: Record<string, string> = Object.fromEntries(
  [...ORGANS, SKIN].map((o) => [o.tissue, o.name]),
);
const ORDER = [
  "brain",
  "lung",
  "heart",
  "liver",
  "kidney",
  "gut",
  "gonads",
  "muscle",
  "adipose",
  "bone",
  "skin",
];

const BINS = 5;
const PLAY_STEP_MS = 120;

/** Hours as written: 1 h, 0.25 h, 24 h. */
const hours = (t: number) => String(+t.toPrecision(3));
const fmt = (x: number) => formatNumber(x);

/** Log-spaced bin edges over the medians outside the first hour after a dose. */
export function binEdges(values: number[]): number[] | null {
  const pos = values.filter((v) => v > 0);
  if (pos.length === 0) return null;
  const lo = Math.log10(Math.min(...pos));
  const hi = Math.log10(Math.max(...pos));
  if (hi - lo < 1e-6) return null;
  return Array.from(
    { length: BINS + 1 },
    (_, i) => 10 ** (lo + ((hi - lo) * i) / BINS),
  );
}

/** 1 (lowest) to 5. Values beyond the scale go in the end bins, whose legend says so. */
export function binOf(v: number, edges: number[] | null): number {
  if (!edges || v <= 0) return 1;
  for (let i = 1; i < BINS; i++) if (v < edges[i]!) return i;
  return BINS;
}

function ShapeEl({
  s,
  ...rest
}: { s: Shape } & React.SVGProps<SVGEllipseElement & SVGRectElement>) {
  return s.kind === "ellipse" ? (
    <ellipse cx={s.cx} cy={s.cy} rx={s.rx} ry={s.ry} {...rest} />
  ) : (
    <rect x={s.x} y={s.y} width={s.w} height={s.h} rx={s.r} {...rest} />
  );
}

export function BodyMap({
  data,
  initialView = "scan",
}: {
  data: ClinicianResponse;
  /**
   * Which view to open on. The reconstructed scan is the default because it is the one
   * people read; the flat diagram is here for a caller that wants a picture with no WebGL in
   * it, such as a screenshot whose baseline has to mean the same thing on every machine.
   */
  initialView?: "scan" | "diagram";
}) {
  const { tissues, times } = data;
  const n = times.length;
  const ids = { title: useId(), time: useId(), legend: useId() };
  const levels = useMemo(() => {
    const by = new Map(tissues.levels.map((l) => [l.tissue, l]));
    const known = ORDER.filter((t) => by.has(t)).map((t) => by.get(t)!);
    const other = tissues.levels.filter((l) => !ORDER.includes(l.tissue));
    return [...known, ...other];
  }, [tissues]);
  const lastEarly = tissues.early.lastIndexOf(true);
  const [ti, setTi] = useState(
    lastEarly >= 0 && lastEarly + 1 < n ? lastEarly + 1 : 0,
  );
  const [scale, setScale] = useState<"now" | "run">("now");
  // Highest first by default: in anatomical order the largest level sat ninth of eleven, with
  // nothing on screen ranking them (F-088). Anatomical order is one click away.
  const [order, setOrder] = useState<"level" | "body">("level");
  // "now": organs compared with each other at this time (the scale moves with the slider).
  // "run": one scale for the whole run, outside the first hour after each dose.
  const runEdges = useMemo(
    () =>
      binEdges(
        levels.flatMap((l) => l.band.p50.filter((_, i) => !tissues.early[i])),
      ),
    [levels, tissues.early],
  );
  const edges =
    scale === "run" ? runEdges : binEdges(levels.map((l) => l.band.p50[ti]!));
  const ordered = useMemo(
    () =>
      order === "body"
        ? levels
        : [...levels].sort((a, b) => b.band.p50[ti]! - a.band.p50[ti]!),
    [levels, order, ti],
  );
  const [playing, setPlaying] = useState(false);
  const [selected, setSelected] = useState("liver");
  const [view, setView] = useState<"scan" | "diagram">(initialView);
  const [turn, setTurn] = useState(0);
  const [webgl, setWebgl] = useState(true);
  const token = useTokenColors(TOKEN_NAMES);

  useEffect(() => {
    if (!playing) return;
    const id = setInterval(() => {
      setTi((i) => {
        if (i >= n - 1) {
          setPlaying(false);
          return i;
        }
        return i + 1;
      });
    }, PLAY_STEP_MS);
    return () => clearInterval(id);
  }, [playing, n]);

  const unit = showUnit(levels[0]?.band.unit ?? "ug/L");
  const at = (t: string) => levels.find((l) => l.tissue === t);
  const fill = (t: string) => {
    const l = at(t);
    return l
      ? `var(--color-seq-${binOf(l.band.p50[ti]!, edges)})`
      : "var(--vp-body)";
  };
  const bin = (t: string) => {
    const l = at(t);
    return l ? binOf(l.band.p50[ti]!, edges) : null;
  };
  /** The same shade as the flat map, resolved to a colour WebGL can use. */
  const paint = (t: string) => {
    const b = bin(t);
    return b === null ? "" : (token[`--vp-seq-${b}`] ?? "");
  };
  const describe = (t: string) => {
    const l = at(t);
    if (!l) return `${NAMES[t] ?? t}: not simulated`;
    return `${NAMES[t] ?? t}: ${fmt(l.band.p50[ti]!)} ${unit}, 90% range ${formatSpan(l.band.p05[ti]!, l.band.p95[ti]!, l.band.unit)}`;
  };
  const choose = (t: string) => (ev: KeyboardEvent) => {
    if (ev.key === "Enter" || ev.key === " ") {
      ev.preventDefault();
      setSelected(t);
    }
  };
  // The 3D view is the default, and the flat diagram is one click away. Where the browser
  // has no WebGL the button is disabled and the diagram is all there is.
  // The tokens are read from the page after the first paint, and WebGL needs a colour rather
  // than a custom property, so the view waits for them instead of falling back to a colour
  // that is not in the design system.
  const inked =
    token["--vp-organ-line"] !== undefined &&
    token["--vp-accent"] !== undefined;
  const show3d = view === "scan" && webgl;
  const early = tissues.early[ti] === true;
  const ref = data.route === "iv_infusion" ? "A-0035" : "A-0028";
  const chosen = at(selected);

  return (
    <section
      aria-labelledby={ids.title}
      className="vp-panel space-y-4 p-4 md:p-4"
      data-testid="body-map"
    >
      <h3 id={ids.title} className="text-lg font-semibold">
        Levels in the organs
      </h3>
      <p className="text-sm text-ink-2">{tissues.note}</p>

      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          className="vp-btn"
          aria-pressed={playing}
          onClick={() => {
            if (!playing && ti >= n - 1) setTi(0);
            setPlaying((p) => !p);
          }}
        >
          {playing ? "Pause" : ti >= n - 1 ? "Play from the start" : "Play"}
        </button>
        <label htmlFor={ids.time} className="font-semibold">
          Time after the first dose
        </label>
        <input
          id={ids.time}
          type="range"
          min={0}
          max={n - 1}
          step={1}
          value={ti}
          onChange={(ev) => {
            setPlaying(false);
            setTi(Number(ev.target.value));
          }}
          aria-valuetext={`${hours(times[ti]!)} ${data.times_unit}`}
          className="min-w-40 flex-1"
        />
        <output
          htmlFor={ids.time}
          className="font-mono tabular-nums"
          aria-live={playing ? "off" : "polite"}
          data-testid="body-map-time"
        >
          {hours(times[ti]!)} {data.times_unit}
        </output>
      </div>
      {early && (
        <p
          className="vp-notice vp-tone-caution"
          data-urgency="Caution"
          data-testid="body-map-early"
        >
          Within an hour of a dose. The model mixes each dose instantly, so
          organ levels at this time are not representative ({ref}).
        </p>
      )}

      <fieldset className="flex flex-wrap items-center gap-x-4 gap-y-1">
        <legend className="float-left mr-4 font-semibold">
          Shade compares
        </legend>
        <label className="flex items-center gap-2">
          <input
            type="radio"
            name={`${ids.legend}-scale`}
            checked={scale === "now"}
            onChange={() => setScale("now")}
          />
          Organs at this time
        </label>
        <label className="flex items-center gap-2">
          <input
            type="radio"
            name={`${ids.legend}-scale`}
            checked={scale === "run"}
            onChange={() => setScale("run")}
          />
          The whole run
        </label>
      </fieldset>

      <div
        className={`grid gap-6 ${
          show3d
            ? "md:grid-cols-[minmax(0,22rem)_1fr]"
            : "md:grid-cols-[minmax(0,15rem)_1fr]"
        }`}
      >
        <figure
          className={`mx-auto w-full space-y-3 ${show3d ? "max-w-88" : "max-w-60"}`}
        >
          {show3d ? (
            <div className="relative aspect-1/2 w-full">
              <Suspense fallback={<ScanSkeleton />}>
                {!inked ? (
                  <ScanSkeleton />
                ) : (
                  <BodyModel3D
                    organs={ORGANS.filter((o) => at(o.tissue)).map((o) => ({
                      tissue: o.tissue,
                      label: describe(o.tissue),
                      color: paint(o.tissue),
                    }))}
                    selected={selected}
                    onSelect={setSelected}
                    contourColor={
                      paint(CONTOUR_TISSUE) || token["--vp-organ-line"]!
                    }
                    accentColor={token["--vp-accent"]!}
                    lineColor={token["--vp-organ-line"]!}
                    turn={turn}
                    onTurn={setTurn}
                    onUnavailable={() => setWebgl(false)}
                  />
                )}
              </Suspense>
            </div>
          ) : (
            <svg
              viewBox="0 0 200 420"
              role="group"
              aria-label="Schematic body, organs shaded by level"
              className="h-auto w-full"
            >
              <g aria-hidden="true">
                {SILHOUETTE.map((s, i) => (
                  <ShapeEl
                    key={`o${i}`}
                    s={s}
                    fill="none"
                    stroke="var(--vp-organ-line)"
                    // Thin: the skin's own level is drawn as the body's outline, and at nine
                    // pixels that outline was the loudest thing in the panel (F-087).
                    strokeWidth={5}
                  />
                ))}
                {SILHOUETTE.map((s, i) => (
                  <ShapeEl
                    key={`s${i}`}
                    s={s}
                    fill="none"
                    stroke={fill("skin")}
                    strokeWidth={selected === "skin" ? 4 : 3}
                  />
                ))}
                {SILHOUETTE.map((s, i) => (
                  <ShapeEl key={`f${i}`} s={s} fill="var(--vp-body)" />
                ))}
              </g>
              {ORGANS.filter((o) => at(o.tissue)).map((o) => (
                <g
                  key={o.tissue}
                  role="button"
                  tabIndex={0}
                  aria-pressed={selected === o.tissue}
                  aria-label={describe(o.tissue)}
                  onClick={() => setSelected(o.tissue)}
                  onKeyDown={choose(o.tissue)}
                  className="vp-organ cursor-pointer"
                  data-tissue={o.tissue}
                >
                  <title>{describe(o.tissue)}</title>
                  {o.shapes.map((s, i) => (
                    <ShapeEl
                      key={i}
                      s={s}
                      fill={fill(o.tissue)}
                      stroke={
                        selected === o.tissue
                          ? "var(--vp-accent)"
                          : "var(--vp-organ-line)"
                      }
                      strokeWidth={selected === o.tissue ? 3 : 1.25}
                      paintOrder="stroke"
                    />
                  ))}
                </g>
              ))}
            </svg>
          )}

          {show3d && (
            <fieldset
              className="flex flex-wrap items-center justify-center gap-x-4 gap-y-2"
              data-testid="body-facing"
            >
              <legend className="sr-only">Turn the body</legend>
              {FACINGS.map((f) => (
                <label
                  key={f.deg}
                  className="vp-hit flex items-center gap-2 px-1"
                >
                  <input
                    type="radio"
                    name={`${ids.legend}-facing`}
                    checked={Math.round(wrap(turn)) === f.deg}
                    onChange={() => setTurn(f.deg)}
                  />
                  {f.label}
                </label>
              ))}
            </fieldset>
          )}

          <div className="flex justify-center">
            <button
              type="button"
              className="vp-btn vp-btn-ghost vp-btn-sm"
              onClick={() => setView(view === "scan" ? "diagram" : "scan")}
              disabled={!webgl}
              data-testid="body-view"
            >
              {show3d ? "Show the flat diagram" : "Show the body in 3D"}
            </button>
          </div>
          {!webgl && (
            <p className="text-center text-sm text-ink-2">
              This browser has no 3D graphics, so the flat diagram is shown.
            </p>
          )}

          {show3d && DISTRIBUTED_TISSUES.includes(selected) && (
            <p className="text-sm text-ink-2" data-testid="body-3d-standin">
              {NAMES[selected] ?? selected} is spread through the body, so the
              shape drawn for it is a stand-in and not where it is. The level
              beside it is for the whole tissue.
            </p>
          )}

          <figcaption className="sr-only">
            {show3d
              ? "Contours of the reference individual, not the patient, with the organ volumes shaded by level. The list beside it gives every value."
              : "Schematic, not to scale. The list beside it gives every value."}
          </figcaption>
        </figure>

        <div className="space-y-3">
          <Legend edges={edges} unit={unit} id={ids.legend} scale={scale} />
          <div className="flex items-center justify-between gap-3">
            <p className="text-sm text-ink-2" id={`${ids.legend}-order`}>
              {order === "level"
                ? "Highest level first."
                : "Head to foot, as the body map is drawn."}
            </p>
            <button
              type="button"
              className="vp-btn vp-btn-ghost vp-btn-sm"
              onClick={() => setOrder(order === "level" ? "body" : "level")}
              data-testid="organ-order"
            >
              {order === "level" ? "Order head to foot" : "Order by level"}
            </button>
          </div>
          <ul
            className="divide-y divide-line"
            aria-describedby={ids.legend}
            data-testid="organ-list"
          >
            {ordered.map((l) => (
              <li key={l.tissue}>
                <button
                  type="button"
                  aria-pressed={selected === l.tissue}
                  onClick={() => setSelected(l.tissue)}
                  className={`flex min-h-11 w-full items-center gap-3 px-2 py-2 text-left ${
                    selected === l.tissue ? "bg-accent-soft" : ""
                  }`}
                  data-testid={`organ-${l.tissue}`}
                >
                  <span
                    aria-hidden="true"
                    className="size-4 shrink-0 rounded-sm border border-organ-line"
                    style={{ background: fill(l.tissue) }}
                  />
                  <span className="flex-1 font-semibold">
                    {NAMES[l.tissue] ?? l.tissue}
                  </span>
                  <span className="w-40 shrink-0 text-right tabular-nums">
                    {fmt(l.band.p50[ti]!)} {unit}
                    <span className="block text-sm text-ink-2">
                      90% range{" "}
                      {formatSpan(
                        l.band.p05[ti]!,
                        l.band.p95[ti]!,
                        l.band.unit,
                      )}
                    </span>
                  </span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      </div>

      {chosen && (
        <BandChart
          key={chosen.tissue}
          title={`${data.drug} level in ${(NAMES[chosen.tissue] ?? chosen.tissue).toLowerCase()} (median and 5th to 95th percentile)`}
          times={times}
          timeUnit={data.times_unit}
          p05={chosen.band.p05}
          p50={chosen.band.p50}
          p95={chosen.band.p95}
          unit={unit}
          quantity="Organ level"
          initialLog
        />
      )}
    </section>
  );
}

/** The panel the 3D view will fill, at its real size, so nothing jumps when it arrives. */
function ScanSkeleton() {
  return (
    <div
      className="flex h-full w-full items-center justify-center rounded-md bg-surface-2"
      data-testid="body-3d-loading"
    >
      <p className="text-sm text-ink-2">Loading the 3D body…</p>
    </div>
  );
}

function Legend({
  edges,
  unit,
  id,
  scale,
}: {
  edges: number[] | null;
  unit: string;
  id: string;
  scale: "now" | "run";
}) {
  if (!edges)
    return (
      <p id={id} className="text-sm text-ink-2">
        Every organ has the same level here, so the shading does not vary.
      </p>
    );
  const label = (i: number) =>
    i === 0
      ? `below ${fmt(edges[1]!)}`
      : i === BINS - 1
        ? `${fmt(edges[BINS - 1]!)} and above`
        : `${fmt(edges[i]!)} to ${fmt(edges[i + 1]!)}`;
  return (
    <div id={id} className="space-y-1">
      <p className="text-sm font-semibold">
        Shade = median level ({unit}), log steps,{" "}
        {scale === "now"
          ? "from the lowest to the highest organ at this time"
          : "over the whole run"}
      </p>
      <ol
        className="flex flex-wrap gap-x-4 gap-y-1 text-sm"
        data-testid="body-map-legend"
      >
        {Array.from({ length: BINS }, (_, i) => (
          <li key={i} className="flex items-center gap-2">
            <span
              aria-hidden="true"
              className="size-3.5 rounded-sm border border-organ-line"
              style={{ background: `var(--color-seq-${i + 1})` }}
            />
            {label(i)}
          </li>
        ))}
      </ol>
    </div>
  );
}
