/**
 * The shape of the body shown in the 3D view, and the maths that turns it into contour lines.
 *
 * The body is drawn the way a scan is reconstructed: a stack of horizontal cross-sections. That
 * is a deliberate choice, not decoration. A shaded mannequin would imply the model knows a
 * person's build, and it does not: the PBPK reference individual is one 30-year-old European
 * male, 176 cm and 73 kg (Hanke et al. 2018, doi:10.1002/psp4.12343, Methods), and every organ
 * here is a volume from that reference, not a likeness of the patient on the screen. Contours
 * say "reconstruction" where a rendered body would say "photograph".
 *
 * Nothing in this file reads a level or a colour. It produces line segments and volume
 * placements in centimetres; the component colours them.
 */

/** One quadric lobe of the body, in centimetres, origin at the floor between the feet. */
export type Lobe = {
  /** Patient's left is +x, the patient's front is +z, up is +y. */
  readonly c: readonly [number, number, number];
  readonly r: readonly [number, number, number];
};

const lobe = (
  cx: number,
  cy: number,
  cz: number,
  rx: number,
  ry: number,
  rz: number,
): Lobe => ({ c: [cx, cy, cz], r: [rx, ry, rz] });

/**
 * The reference individual's build, as lobes that blend into one body.
 *
 * The proportions are the usual anthropometric fractions of stature for an adult male of
 * 176 cm (head about 1/8 of height, shoulder breadth about 1/4, elbow at the waist, fingertips
 * at mid-thigh). They set where the organs sit relative to each other on the screen. They are
 * not a measurement of any patient and no number in the app is computed from them.
 */
export const BODY_LOBES: readonly Lobe[] = [
  lobe(0, 164.5, 0.5, 7.6, 11.5, 9.5), // head: crown 176, chin 153
  lobe(0, 149, 0, 5.8, 5, 6), // neck
  lobe(0, 139, 0, 17.5, 8, 9), // shoulders: acromion 144
  lobe(0, 128, 0, 14.5, 12, 10.5), // chest
  lobe(0, 110, 0, 13, 10, 9.5), // waist
  lobe(0, 95, 0, 15, 9, 10.5), // hips
  lobe(-20.5, 126, 0, 5, 19, 5), // upper arm, patient's right: shoulder 145, elbow 107
  lobe(20.5, 126, 0, 5, 19, 5), // upper arm, left
  lobe(-20.5, 93, 0, 4.2, 17, 4.2), // forearm, right: elbow 110, wrist 76
  lobe(20.5, 93, 0, 4.2, 17, 4.2), // forearm, left
  lobe(-21, 68, 0, 4.4, 10, 2.4), // hand, right: fingertips at mid-thigh
  lobe(21, 68, 0, 4.4, 10, 2.4), // hand, left
  lobe(-8, 68, 0, 7.5, 20, 8.2), // thigh, right: hip 88, knee 49
  lobe(8, 68, 0, 7.5, 20, 8.2), // thigh, left
  lobe(-9.5, 30, 0, 5.6, 22, 6.3), // calf, right: knee 52, ankle 8
  lobe(9.5, 30, 0, 5.6, 22, 6.3), // calf, left
  lobe(-9.5, 4.5, 5, 4.4, 5, 11.5), // foot, right
  lobe(9.5, 4.5, 5, 4.4, 5, 11.5), // foot, left
];

/** How hard the lobes blend where they meet. Lower blends more. */
const BLEND = 7;

/**
 * How far inside the body a point is: positive inside, zero on the surface.
 *
 * Each lobe contributes `1 - |(p - c) / r|²`, and the lobes are combined with a smooth maximum
 * so that neighbouring lobes grow into one another instead of reading as a stack of eggs. The
 * maximum is taken out of the exponent first, so a point far from every lobe cannot overflow.
 */
export function inside(
  x: number,
  y: number,
  z: number,
  lobes: readonly Lobe[] = BODY_LOBES,
): number {
  let top = -Infinity;
  const g: number[] = [];
  for (const l of lobes) {
    const dx = (x - l.c[0]) / l.r[0];
    const dy = (y - l.c[1]) / l.r[1];
    const dz = (z - l.c[2]) / l.r[2];
    const v = 1 - dx * dx - dy * dy - dz * dz;
    g.push(v);
    if (v > top) top = v;
  }
  let sum = 0;
  for (const v of g) sum += Math.exp(BLEND * (v - top));
  return top + Math.log(sum) / BLEND;
}

/** Where the contour crosses the edge between two grid corners, by linear interpolation. */
function cut(a: number, b: number, va: number, vb: number): number {
  const d = va - vb;
  // Marching squares only calls this across a sign change, so `d` cannot be zero; the guard is
  // for a field that returned the same value twice through rounding.
  return d === 0 ? (a + b) / 2 : a + ((b - a) * va) / d;
}

/** The axis a cross-section is cut across. */
export type Axis = "y" | "z";

/** A cross-section of the body, as flat line segments in the plane it was cut on. */
export type Slice = {
  readonly axis: Axis;
  /** Where the plane sits on its axis, in centimetres. */
  readonly at: number;
  /** u1, v1, u2, v2, ... in centimetres: two points per segment, in the plane's own axes. */
  readonly segments: Float32Array;
};

export type SliceOptions = {
  /** How many horizontal cross-sections, and how many vertical ones. */
  readonly count?: number;
  readonly uprights?: number;
  readonly top?: number;
  /** Cells across the sampling grid, in x, in z and in y. */
  readonly nx?: number;
  readonly nz?: number;
  readonly ny?: number;
  readonly halfWidth?: number;
  readonly halfDepth?: number;
  readonly height?: number;
  readonly lobes?: readonly Lobe[];
};

/**
 * The contour of one cross-section, by marching squares over the body's inside/outside field.
 *
 * Segments are emitted unordered and are drawn as segments, so there is no need to join them
 * into loops: a line list renders the same picture in one draw call.
 *
 * Both axes are needed. Seen from the front a horizontal cross-section is a flat dash, so a
 * stack of them alone is a ladder of stripes and not a body (F-207); the vertical cuts carry
 * the outline at that angle. Turn the body a quarter and the two trade places.
 */
export function sliceAt(
  axis: Axis,
  at: number,
  opts: SliceOptions = {},
): Slice {
  const {
    nx = 56,
    nz = 30,
    ny = 80,
    halfWidth = 32,
    halfDepth = 18,
    height = BODY_HEIGHT,
    lobes = BODY_LOBES,
  } = opts;
  const out: number[] = [];
  // u runs across the body in both cuts; v is depth for a horizontal cut and height for a
  // vertical one.
  const nu = nx;
  const nv = axis === "y" ? nz : ny;
  const us = (i: number) => -halfWidth + (2 * halfWidth * i) / nu;
  const vs =
    axis === "y"
      ? (k: number) => -halfDepth + (2 * halfDepth * k) / nv
      : (k: number) => (height * k) / nv;
  const field =
    axis === "y"
      ? (u: number, v: number) => inside(u, at, v, lobes)
      : (u: number, v: number) => inside(u, v, at, lobes);

  // One row of field values is reused as the next row's top edge, so the field is evaluated
  // once per grid point rather than four times.
  let row = Array.from({ length: nu + 1 }, (_, i) => field(us(i), vs(0)));
  for (let k = 0; k < nv; k++) {
    const next = Array.from({ length: nu + 1 }, (_, i) =>
      field(us(i), vs(k + 1)),
    );
    for (let i = 0; i < nu; i++) {
      const x0 = us(i);
      const x1 = us(i + 1);
      const z0 = vs(k);
      const z1 = vs(k + 1);
      // Corners anticlockwise from the near-left, as the usual marching-squares numbering.
      const v00 = row[i]!;
      const v10 = row[i + 1]!;
      const v11 = next[i + 1]!;
      const v01 = next[i]!;
      const code =
        (v00 > 0 ? 1 : 0) |
        (v10 > 0 ? 2 : 0) |
        (v11 > 0 ? 4 : 0) |
        (v01 > 0 ? 8 : 0);
      if (code === 0 || code === 15) continue;
      // The midpoint of each edge that the contour crosses.
      const bottom = () => [cut(x0, x1, v00, v10), z0] as const;
      const right = () => [x1, cut(z0, z1, v10, v11)] as const;
      const topEdge = () => [cut(x0, x1, v01, v11), z1] as const;
      const left = () => [x0, cut(z0, z1, v00, v01)] as const;
      const push = (
        a: readonly [number, number],
        b: readonly [number, number],
      ) => out.push(a[0], a[1], b[0], b[1]);
      switch (code) {
        case 1:
        case 14:
          push(left(), bottom());
          break;
        case 2:
        case 13:
          push(bottom(), right());
          break;
        case 3:
        case 12:
          push(left(), right());
          break;
        case 4:
        case 11:
          push(right(), topEdge());
          break;
        case 6:
        case 9:
          push(bottom(), topEdge());
          break;
        case 7:
        case 8:
          push(left(), topEdge());
          break;
        // The two saddles: the field is smooth and the cells are small, so either pairing
        // draws the same picture. Pair them the same way every time so the view is stable.
        case 5:
          push(left(), bottom());
          push(right(), topEdge());
          break;
        case 10:
          push(bottom(), right());
          push(left(), topEdge());
          break;
      }
    }
    row = next;
  }
  return { axis, at, segments: new Float32Array(out) };
}

/**
 * The whole wireframe: the horizontal stack feet upwards, and a few vertical cuts front to
 * back, so the body has an outline whichever way it is turned.
 */
export function sliceStack(opts: SliceOptions = {}): Slice[] {
  const { count = 46, uprights = 7, top = BODY_HEIGHT, halfDepth = 18 } = opts;
  const out: Slice[] = [];
  for (let i = 0; i < count; i++) {
    // The ends of the stack are skipped: at the very top and bottom the cross-section is a
    // dot or nothing at all, which reads as grit rather than as a body.
    const s = sliceAt("y", (top * (i + 0.5)) / count, opts);
    if (s.segments.length > 0) out.push(s);
  }
  for (let i = 0; i < uprights; i++) {
    // Spread over the depth of the torso rather than the whole sampling box, so the cuts land
    // inside the body instead of in the air in front of it.
    const z = -halfDepth * 0.62 + (2 * halfDepth * 0.62 * i) / (uprights - 1);
    const s = sliceAt("z", z, opts);
    if (s.segments.length > 0) out.push(s);
  }
  return out;
}

/** One organ volume, as the ellipsoids that stand for it. */
export type OrganVolume = {
  readonly tissue: string;
  readonly parts: readonly Lobe[];
};

/**
 * Where each tissue is drawn.
 *
 * The seven localised organs are single volumes at their anatomical positions. The four tissues
 * that are spread through the body cannot be one blob and are drawn as the proxies the flat
 * body map already uses, so the two views agree: bone as the long bones, muscle as the limb
 * bellies, fat as a layer over the hips and thighs, and skin as the body's own contour lines,
 * which the component colours rather than drawing here.
 *
 * Positions are anatomical, not measured: they place a name on the screen. Every number the app
 * reports comes from the list beside the body, never from this geometry.
 */
export const ORGAN_VOLUMES: readonly OrganVolume[] = [
  { tissue: "brain", parts: [lobe(0, 170, 0.5, 6, 7, 6.5)] },
  {
    tissue: "lung",
    parts: [
      lobe(-7.5, 133, -1, 5.5, 11, 6.5),
      lobe(7.5, 133, -1, 5.5, 11, 6.5),
    ],
  },
  { tissue: "heart", parts: [lobe(2.5, 128, 2.5, 5, 6, 4.5)] },
  { tissue: "liver", parts: [lobe(-5, 112, 0.5, 9.5, 7.5, 7.5)] },
  {
    tissue: "kidney",
    parts: [lobe(-6.5, 102, -5, 2.8, 5, 2.4), lobe(6.5, 102, -5, 2.8, 5, 2.4)],
  },
  { tissue: "gut", parts: [lobe(0, 99, 2, 10, 9, 6.5)] },
  { tissue: "gonads", parts: [lobe(0, 87, 2, 3.2, 2.4, 2.4)] },
  {
    tissue: "muscle",
    parts: [
      lobe(-20, 128, 0, 4, 13, 4),
      lobe(20, 128, 0, 4, 13, 4),
      lobe(-8, 72, 0, 6, 17, 6.5),
      lobe(8, 72, 0, 6, 17, 6.5),
    ],
  },
  {
    tissue: "adipose",
    parts: [
      lobe(-13, 88, 0, 3, 9, 7),
      lobe(13, 88, 0, 3, 9, 7),
      lobe(-8, 62, 0, 7.4, 10, 7.8),
      lobe(8, 62, 0, 7.4, 10, 7.8),
    ],
  },
  {
    tissue: "bone",
    parts: [
      lobe(-5, 72, 0, 2, 21, 2),
      lobe(5, 72, 0, 2, 21, 2),
      lobe(-8.5, 28, 0, 1.8, 21, 1.8),
      lobe(8.5, 28, 0, 1.8, 21, 1.8),
      lobe(-20, 128, 0, 1.8, 15, 1.8),
      lobe(20, 128, 0, 1.8, 15, 1.8),
      lobe(0, 124, -6, 2.5, 24, 2.5),
    ],
  },
];

/** The tissue drawn as the body's own contour lines rather than as a volume. */
export const CONTOUR_TISSUE = "skin";

/**
 * Tissues that are spread through the body and have no one place.
 *
 * These are drawn only while the reader has them picked, and the caption says they are a
 * stand-in. The model treats each as one well-stirred compartment, so there is no blob of fat
 * or of muscle for it to be at: a permanent shape in a fixed spot would state a location the
 * model does not have. The seven organs above are drawn where they are.
 */
export const DISTRIBUTED_TISSUES: readonly string[] = [
  "muscle",
  "adipose",
  "bone",
];

/** Height of the reference individual, in centimetres. */
export const BODY_HEIGHT = 176;
