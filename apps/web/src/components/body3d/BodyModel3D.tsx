import {
  useCallback,
  useEffect,
  useId,
  useMemo,
  useRef,
  useState,
} from "react";
import * as THREE from "three";
import { LineMaterial } from "three/examples/jsm/lines/LineMaterial.js";
import { LineSegments2 } from "three/examples/jsm/lines/LineSegments2.js";
import { LineSegmentsGeometry } from "three/examples/jsm/lines/LineSegmentsGeometry.js";

import {
  BODY_HEIGHT,
  DISTRIBUTED_TISSUES,
  type Lobe,
  ORGAN_VOLUMES,
  sliceStack,
} from "./geometry";

/**
 * The body as a reconstructed scan volume: horizontal contours with the organ volumes inside.
 *
 * Three choices here are deliberate and are not style preferences.
 *
 * The camera is orthographic. A perspective camera makes the near leg larger than the far one,
 * which is how a photograph works and not how an anatomical figure is drawn; two organs of the
 * same size must look the same size wherever they sit.
 *
 * Nothing is lit. The organ volumes use a flat fill, because a shaded surface implies a light
 * in the room and a surface that reflects it, and the only thing a colour means here is the
 * level in that tissue. A gradient across an organ would read as a gradient of concentration,
 * which the model does not predict: each tissue is one well-stirred compartment.
 *
 * The scene draws only when something changes. There is no idle animation loop and nothing
 * turns on its own, so the panel costs nothing while it is being read.
 *
 * The view never carries a value alone: it shows which tissue and roughly how much, and the
 * list beside it gives every median and 90% range in words (REQ-003, REQ-080).
 */

/** A tissue the 3D view can show, and the colour to draw it. */
export type OrganPaint = {
  readonly tissue: string;
  /** A resolved CSS colour. */
  readonly color: string;
  readonly label: string;
};

export type BodyModel3DProps = {
  readonly organs: readonly OrganPaint[];
  readonly selected: string;
  readonly onSelect: (tissue: string) => void;
  /** Colour for the body's own contour lines, which stand for the skin. */
  readonly contourColor: string;
  readonly accentColor: string;
  readonly lineColor: string;
  /** Degrees about the body's vertical axis. 0 faces the viewer. */
  readonly turn: number;
  readonly onTurn: (deg: number) => void;
  /** Called when this browser has no WebGL, so the caller can show the flat body map. */
  readonly onUnavailable: () => void;
};

const DEG = Math.PI / 180;
/** Half-height of the orthographic view, in centimetres: the body plus a small margin. */
const VIEW = 96;
/** Contour and outline width, in CSS pixels. */
const CONTOUR_PX = 1.15;

/** One ellipsoid, as a mesh and its outline, positioned in centimetres. */
function ellipsoid(l: Lobe, detail: number): THREE.SphereGeometry {
  const g = new THREE.SphereGeometry(1, detail, Math.max(6, detail >> 1));
  g.scale(l.r[0], l.r[1], l.r[2]);
  g.translate(l.c[0], l.c[1], l.c[2]);
  return g;
}

/** Merge a tissue's parts into one geometry, so each tissue is a single pickable object. */
function organGeometry(
  parts: readonly Lobe[],
  detail: number,
): THREE.BufferGeometry {
  const geos = parts.map((p) => ellipsoid(p, detail));
  if (geos.length === 1) return geos[0]!;
  // Concatenating position and index by hand avoids pulling in the merge utility, which is a
  // separate entry point in three and would be the only thing imported from it.
  let vertexCount = 0;
  let indexCount = 0;
  for (const g of geos) {
    vertexCount += g.attributes.position!.count;
    indexCount += g.index!.count;
  }
  const pos = new Float32Array(vertexCount * 3);
  const idx = new Uint32Array(indexCount);
  let vo = 0;
  let io = 0;
  for (const g of geos) {
    const p = g.attributes.position!.array as ArrayLike<number>;
    pos.set(p as never, vo * 3);
    const gi = g.index!.array as ArrayLike<number>;
    for (let i = 0; i < gi.length; i++) idx[io + i] = gi[i]! + vo;
    vo += g.attributes.position!.count;
    io += gi.length;
    g.dispose();
  }
  const out = new THREE.BufferGeometry();
  out.setAttribute("position", new THREE.BufferAttribute(pos, 3));
  out.setIndex(new THREE.BufferAttribute(idx, 1));
  out.computeBoundingSphere();
  return out;
}

/** The contour stack as one line geometry. Built once: it never depends on the data. */
function contourPositions(): Float32Array {
  const slices = sliceStack();
  let n = 0;
  for (const s of slices) n += s.segments.length / 2;
  const pos = new Float32Array(n * 3);
  let o = 0;
  for (const s of slices) {
    for (let i = 0; i < s.segments.length; i += 2) {
      const u = s.segments[i]!;
      const v = s.segments[i + 1]!;
      // A horizontal cut lies at its own height, across x and z; a vertical one lies at its
      // own depth, across x and y.
      pos[o++] = u;
      pos[o++] = s.axis === "y" ? s.at : v;
      pos[o++] = s.axis === "y" ? v : s.at;
    }
  }
  return pos;
}

/**
 * An outline round a solid, drawn as a slightly larger copy of it seen from the inside.
 *
 * `EdgesGeometry` was the obvious choice and was wrong: an ellipsoid has no sharp edges, so
 * what it found was the tessellation, and every organ came out banded like a barrel (F-208).
 * A back-face hull has no such artefact and gives the same crisp outline from every angle.
 */
function hullOutline(
  geo: THREE.BufferGeometry,
  color: THREE.ColorRepresentation,
): THREE.Mesh {
  const mesh = new THREE.Mesh(
    geo,
    new THREE.MeshBasicMaterial({
      color,
      side: THREE.BackSide,
      transparent: true,
      opacity: 0.85,
      depthWrite: false,
    }),
  );
  const k = 1.02;
  geo.computeBoundingSphere();
  const c = geo.boundingSphere!.center;
  mesh.scale.setScalar(k);
  mesh.position.set(c.x * (1 - k), c.y * (1 - k), c.z * (1 - k));
  return mesh;
}

/**
 * A line that is actually as wide as it is asked to be.
 *
 * A plain WebGL line is one device pixel whatever `linewidth` says, so on a retina screen the
 * contours came out half a CSS pixel wide and the body disappeared behind its own organs
 * (F-206). These build each segment as a screen-space quad instead.
 */
function fatLine(
  positions: ArrayLike<number>,
  widthPx: number,
  opacity: number,
): LineSegments2 {
  const geo = new LineSegmentsGeometry();
  geo.setPositions(
    positions instanceof Float32Array
      ? positions
      : Float32Array.from(positions),
  );
  const mat = new LineMaterial({
    linewidth: widthPx,
    transparent: true,
    opacity,
    // The width is given in CSS pixels, which only works if the material is told the size of
    // the canvas; `resize` keeps this in step.
    resolution: new THREE.Vector2(1, 1),
  });
  return new LineSegments2(geo, mat);
}

type Built = {
  readonly scene: THREE.Scene;
  readonly camera: THREE.OrthographicCamera;
  /** The body, which turns; the camera stays put so the lighting-free look is stable. */
  readonly pivot: THREE.Group;
  readonly contours: LineSegments2;
  /** The same wireframe in the neutral line colour, under the skin-coloured one. */
  readonly frame: LineSegments2;
  readonly organs: Map<string, { mesh: THREE.Mesh; edges: THREE.Mesh }>;
  /** Every material whose line width is measured in pixels, so resize can update them. */
  readonly lineMaterials: LineMaterial[];
};

function build(): Built {
  const scene = new THREE.Scene();
  const pivot = new THREE.Group();
  // Turn about the body's own axis, with the origin at mid-height rather than at the feet.
  pivot.position.y = -BODY_HEIGHT / 2;
  const root = new THREE.Group();
  root.position.y = 0;
  pivot.add(root);
  scene.add(pivot);

  const lineMaterials: LineMaterial[] = [];

  const wire = contourPositions();
  const frame = fatLine(wire, CONTOUR_PX, 0.42);
  frame.renderOrder = 0;
  lineMaterials.push(frame.material);
  root.add(frame);
  const contours = fatLine(wire, CONTOUR_PX, 0.6);
  contours.renderOrder = 1;
  lineMaterials.push(contours.material);
  root.add(contours);

  const organs = new Map<string, { mesh: THREE.Mesh; edges: THREE.Mesh }>();
  for (const o of ORGAN_VOLUMES) {
    const geo = organGeometry(o.parts, 24);
    const mesh = new THREE.Mesh(
      geo,
      new THREE.MeshBasicMaterial({
        transparent: true,
        opacity: 0.84,
        // The contours behind an organ stay faintly visible through it, which is what makes
        // the body read as a volume the drug sits inside rather than as a cut-out.
        depthWrite: false,
      }),
    );
    mesh.renderOrder = 3;
    mesh.userData.tissue = o.tissue;
    const edges = hullOutline(geo, 0x000000);
    edges.renderOrder = 2;
    root.add(edges);
    root.add(mesh);
    organs.set(o.tissue, { mesh, edges });
  }

  const camera = new THREE.OrthographicCamera(
    -VIEW,
    VIEW,
    VIEW,
    -VIEW,
    1,
    1000,
  );
  camera.position.set(0, 0, 400);
  camera.lookAt(0, 0, 0);
  return { scene, camera, pivot, contours, frame, organs, lineMaterials };
}

export default function BodyModel3D({
  organs,
  selected,
  onSelect,
  contourColor,
  accentColor,
  lineColor,
  turn,
  onTurn,
  onUnavailable,
}: BodyModel3DProps) {
  const host = useRef<HTMLDivElement>(null);
  const built = useRef<Built | null>(null);
  const renderer = useRef<THREE.WebGLRenderer | null>(null);
  const frame = useRef(0);
  /** How many frames this scene has drawn. Only ever rises. */
  const frames = useRef(0);
  const [failed, setFailed] = useState(false);
  const [hover, setHover] = useState<string | null>(null);
  const [drawn, setDrawn] = useState("");
  const titleId = useId();

  const paints = useMemo(
    () => new Map(organs.map((o) => [o.tissue, o])),
    [organs],
  );

  /** Draw once. Every change calls this; nothing draws on a timer. */
  const draw = useCallback(() => {
    const r = renderer.current;
    const b = built.current;
    if (!r || !b) return;
    cancelAnimationFrame(frame.current);
    frame.current = requestAnimationFrame(() => {
      r.render(b.scene, b.camera);
      // Every line here is a screen-space quad, so the renderer counts the whole scene,
      // wireframe included, as triangles.
      frames.current += 1;
      setDrawn(
        `${r.info.render.triangles} triangles in ${r.info.render.calls} calls, frame ${frames.current}`,
      );
    });
  }, []);

  // Create the scene once. The geometry is the same whatever the data says.
  useEffect(() => {
    const el = host.current;
    if (!el) return;
    let r: THREE.WebGLRenderer;
    try {
      r = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    } catch {
      // No WebGL, or it is blocked. The caller shows the flat body map instead.
      setFailed(true);
      onUnavailable();
      return;
    }
    r.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    el.append(r.domElement);
    r.domElement.style.display = "block";
    r.domElement.style.width = "100%";
    r.domElement.style.height = "100%";
    renderer.current = r;
    built.current = build();

    const resize = () => {
      const w = el.clientWidth;
      const h = el.clientHeight;
      if (w === 0 || h === 0) return;
      r.setSize(w, h, false);
      for (const m of built.current!.lineMaterials) m.resolution.set(w, h);
      const cam = built.current!.camera;
      const aspect = w / h;
      cam.top = VIEW;
      cam.bottom = -VIEW;
      cam.left = -VIEW * aspect;
      cam.right = VIEW * aspect;
      cam.updateProjectionMatrix();
      draw();
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(el);

    return () => {
      ro.disconnect();
      cancelAnimationFrame(frame.current);
      const b = built.current;
      if (b) {
        b.contours.geometry.dispose();
        b.contours.material.dispose();
        b.frame.geometry.dispose();
        b.frame.material.dispose();
        for (const { mesh, edges } of b.organs.values()) {
          mesh.geometry.dispose();
          (mesh.material as THREE.Material).dispose();
          (edges.material as THREE.Material).dispose();
        }
      }
      r.dispose();
      r.domElement.remove();
      renderer.current = null;
      built.current = null;
    };
  }, [draw, onUnavailable]);

  // Colours: every one comes from the page's own tokens, so light and dark both work and the
  // 3D view and the flat map are never two different palettes.
  useEffect(() => {
    const b = built.current;
    if (!b) return;
    b.contours.material.color.set(contourColor);
    b.frame.material.color.set(lineColor);
    for (const [tissue, { mesh, edges }] of b.organs) {
      const paint = paints.get(tissue);
      const on =
        paint !== undefined &&
        (!DISTRIBUTED_TISSUES.includes(tissue) || tissue === selected);
      mesh.visible = on;
      edges.visible = on;
      if (!on || paint === undefined) continue;
      (mesh.material as THREE.MeshBasicMaterial).color.set(paint.color);
      const picked = tissue === selected;
      const lit = picked || tissue === hover;
      const em = edges.material as THREE.MeshBasicMaterial;
      em.color.set(picked ? accentColor : lineColor);
      em.opacity = lit ? 1 : 0.7;
      // The chosen organ's outline is thicker as well as accented, so the choice survives a
      // reader who cannot tell the two colours apart.
      edges.scale.setScalar(picked ? 1.06 : 1.02);
      const c = (edges.geometry as THREE.BufferGeometry).boundingSphere!.center;
      const k = edges.scale.x;
      edges.position.set(c.x * (1 - k), c.y * (1 - k), c.z * (1 - k));
      // The chosen organ is the only opaque one, so it reads through the contours in front of
      // it. Opacity is a second cue beside the outline colour, never the only one: the list
      // beside the body marks the same choice in words.
      (mesh.material as THREE.MeshBasicMaterial).opacity = picked ? 0.95 : 0.8;
    }
    draw();
  }, [paints, selected, hover, contourColor, accentColor, lineColor, draw]);

  useEffect(() => {
    const b = built.current;
    if (!b) return;
    b.pivot.rotation.y = turn * DEG;
    draw();
  }, [turn, draw]);

  /** Which tissue is under the pointer, or null. */
  const pick = useCallback(
    (ev: React.PointerEvent | React.MouseEvent): string | null => {
      const b = built.current;
      const el = host.current;
      if (!b || !el) return null;
      const rect = el.getBoundingClientRect();
      const ndc = new THREE.Vector2(
        ((ev.clientX - rect.left) / rect.width) * 2 - 1,
        -((ev.clientY - rect.top) / rect.height) * 2 + 1,
      );
      const ray = new THREE.Raycaster();
      ray.setFromCamera(ndc, b.camera);
      const meshes = [...b.organs.values()]
        .map((o) => o.mesh)
        .filter((m) => m.visible);
      const hit = ray.intersectObjects(meshes, false)[0];
      return hit ? ((hit.object.userData.tissue as string) ?? null) : null;
    },
    [],
  );

  const drag = useRef<{ x: number; from: number } | null>(null);

  if (failed) return null;

  const names = organs.map((o) => o.label).join(", ");

  return (
    <div
      ref={host}
      data-testid="body-3d"
      data-drawn={drawn}
      className="relative h-full w-full touch-none"
      role="img"
      aria-labelledby={titleId}
      onPointerDown={(ev) => {
        (ev.target as Element).setPointerCapture?.(ev.pointerId);
        drag.current = { x: ev.clientX, from: turn };
      }}
      onPointerMove={(ev) => {
        const d = drag.current;
        if (d) {
          // A third of a degree per pixel: a full turn takes most of the panel's width, so the
          // body cannot spin away under a small slip of the hand.
          onTurn(d.from + (ev.clientX - d.x) * 0.35);
          return;
        }
        const t = pick(ev);
        if (t !== hover) setHover(t);
      }}
      onPointerUp={(ev) => {
        const d = drag.current;
        drag.current = null;
        // A press that did not move is a click on an organ, not the end of a turn.
        if (d && Math.abs(ev.clientX - d.x) < 4) {
          const t = pick(ev);
          if (t) onSelect(t);
        }
      }}
      onPointerLeave={() => {
        drag.current = null;
        setHover(null);
      }}
    >
      <p id={titleId} className="sr-only">
        {`The body turned ${Math.round(((turn % 360) + 360) % 360)} degrees, with ${organs.length} tissues shaded by level: ${names}. Drag or use the left and right arrow keys to turn it. Every value is in the list beside this.`}
      </p>
    </div>
  );
}
