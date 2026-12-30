// Editable geometry of free (unlinked) shapes drawn on the canvas.
//
// A shape is "free" when its defining arguments are plain numbers: Line(start, end), Circle(radius) at
// a position, Rectangle(width, height), Polygon(*vertices), Dot at a position. Its handles edit those
// arguments directly, and whole-object moves/scales/rotations are baked into them so the shape stays
// editable through its defining parameters. Anything written as custom Python falls back to the
// generic transform fields (pos / scale / stretch / rotation).

import { chainCalls, splitWithSpans } from './keyframes';
import { evalNumber, evalVector, fmtNum, parseList, splitTop } from './pyparse';
import { standsAlone } from './construct';
import type { Pt, SceneObject } from './types';

export type Shape =
  | { kind: 'point'; center: Pt }
  | { kind: 'line'; start: Pt; end: Pt; z?: number } // z: the height all its points are at
  | { kind: 'circle'; center: Pt; r: number }
  | { kind: 'rect'; center: Pt; w: number; h: number; angle: number; square: boolean }
  | { kind: 'polygon'; vertices: Pt[]; z?: number }
  | { kind: 'path'; vertices: Pt[]; smooth: boolean; z?: number } // a VMobject drawn through points; closed when it ends where it starts
  | { kind: 'curve'; points: CurvePoint[]; z?: number }; // a path of lines and Béziers, or an arc between two points

/** A point a curve goes through, or (`of`: which point) one that pulls it as it leaves or reaches that point. */
export interface CurvePoint { pt: Pt; label: string; of?: number }

export const LINE_LIKE = new Set(['Line', 'DashedLine', 'Arrow', 'DoubleArrow']);
const r3 = (v: number) => Math.round(v * 1000) / 1000;
/** Where an object is put on the screen (its depth, in 3D, left out). */
export const xy = (p: SceneObject['pos'] | undefined): Pt | null => (p ? [p[0], p[1]] : null);
/** A position with a new x and y: what it had of depth (3D) stays. */
export const atXY = (p: SceneObject['pos'] | undefined, to: readonly [number, number, ...number[]]): SceneObject['pos'] => (p?.[2] ? [r3(to[0]), r3(to[1]), p[2]] : [r3(to[0]), r3(to[1])]);
const identity = (o: SceneObject) => (o.scale ?? 1) === 1 && (o.stretch ?? [1, 1]).every((v) => v === 1) && !o.rotation;
const pt2 = (src: string | undefined, fallback: Pt | null): Pt | null => {
  if (src === undefined || src.trim() === '') return fallback;
  const v = evalVector(src);
  return v && v.length >= 2 && !v[2] ? [v[0], v[1]] : null; // (one with depth is left as written: a handle would flatten it)
};
export const fmtPt = (p: Pt, z = 0) => `np.array([${fmtNum(p[0])}, ${fmtNum(p[1])}, ${fmtNum(z)}])`;

/** Points that are all at one height, and that height; null when they aren't (a handle would flatten them). */
function flat(srcs: (string | undefined)[], fallback: (Pt | null)[] = []): { pts: Pt[]; z?: number } | null {
  const vs = srcs.map((s, i) => (s === undefined || !s.trim() ? fallback[i] : evalVector(s)));
  if (!vs.every((v) => v && v.length >= 2)) return null;
  const z = vs.map((v) => (v as number[])[2] ?? 0);
  return z.every((h) => Math.abs(h - z[0]) < 1e-6) ? { pts: vs.map((v) => [v![0], v![1]] as Pt), ...(z[0] ? { z: z[0] } : {}) } : null;
}

const RESHAPE = /^(scale|stretch|rotate|flip|set_width|set_height|match_|apply_|become|scale_to_fit_\w+|stretch_to_fit_\w+|replace|surround)/;
const RESHAPES = /\.(scale|stretch|rotate|flip|set_|match_|apply_|become|replace|surround)/;

/** Where an object's own methods put it, starting from `from`; null when that depends on something else. */
function placedAt(o: SceneObject, from: Pt | null): Pt | null {
  let at = from;
  for (const c of chainCalls(o.chain) ?? []) {
    if (c.name === 'shift') {
      const parts = splitTop(c.args).map((x) => pt2(x, null));
      at = at && parts.every(Boolean) ? parts.reduce<Pt>((p, v) => [p[0] + v![0], p[1] + v![1]], at) : null;
    } else if (c.name === 'move_to') at = splitTop(c.args).length > 1 ? null : pt2(c.args, null);
    else if (c.name === 'center') at = [0, 0];
    else if (/^(next_to|to_edge|to_corner|align_|set_[xyz]$|set_coord|move_|arrange|shift_)/.test(c.name)) at = null;
  }
  return at;
}

/** Defining geometry of a free shape, or null when it isn't one (linked, custom Python, transformed…). */
export function freeShape(o: SceneObject): Shape | null {
  if (o.link && !standsAlone(o)) return null;
  const c = o.ctor.trim();
  const a = o.args;
  if (c !== 'VMobject' && RESHAPES.test(o.chain) && (chainCalls(o.chain) ?? []).some((m) => RESHAPE.test(m.name))) return null; // (its arguments aren't its size as drawn)
  if (c === 'Dot' || c === 'SmallDot') {
    const center = xy(o.pos) ?? placedAt(o, pt2(a.point, [0, 0]));
    return center ? { kind: 'point', center: [...center] as Pt } : null;
  }
  if (LINE_LIKE.has(c)) {
    if (o.pos || !identity(o)) return null;
    const star = a['*'] === undefined ? [] : splitTop(a['*']); // Line(a, b), or Line(a, end=b)
    const s = star[0] ?? a.start, e = star[1] ?? a.end;
    const at = flat([s, e], [[-1, 0], [1, 0]]);
    return at && { kind: 'line', start: at.pts[0], end: at.pts[1], z: at.z };
  }
  if (c === 'Circle') {
    if ((o.stretch ?? [1, 1]).some((v) => v !== 1) || a.arc_center) return null;
    const r = a.radius === undefined ? 1 : evalNumber(a.radius);
    const center = xy(o.pos) ?? placedAt(o, [0, 0]);
    return r === null || !center ? null : { kind: 'circle', center, r: r * (o.scale ?? 1) };
  }
  if (c === 'Rectangle' || c === 'Square') {
    if ((o.scale ?? 1) !== 1 || (o.stretch ?? [1, 1]).some((v) => v !== 1)) return null;
    const square = c === 'Square';
    const w = square ? (a.side_length === undefined ? 2 : evalNumber(a.side_length)) : a.width === undefined ? 4 : evalNumber(a.width);
    const h = square ? w : a.height === undefined ? 2 : evalNumber(a.height);
    const center = xy(o.pos) ?? placedAt(o, [0, 0]);
    return w === null || h === null || !center ? null : { kind: 'rect', center, w, h, angle: o.rotation ?? 0, square };
  }
  if (c === 'Polygon') {
    if (o.pos || !identity(o) || !a['*']) return null;
    const vs = flat(splitTop(a['*']));
    return vs && vs.pts.length >= 3 ? { kind: 'polygon', vertices: vs.pts, z: vs.z } : null;
  }
  if (CURVE_ARGS[c]) {
    if (o.pos || !identity(o)) return null;
    return curveOf(argSlots(o, CURVE_ARGS[c]));
  }
  if (c === 'VMobject') {
    if (o.pos || !identity(o)) return null;
    const drawn = pathSlots(o);
    if (drawn) return curveOf(drawn);
    const call = pathCall(o);
    const vs = call && flat(call.points);
    return vs && vs.pts.length >= 2 ? { kind: 'path', vertices: vs.pts, smooth: /set_points_smoothly/.test(o.chain), z: vs.z } : null;
  }
  return null;
}

type Slot = { src: string; label: string; of?: number; put: (o: SceneObject, text: string) => void };
type CurveArg = { name: string; label: string; of?: number };

/** Curves given by their points as arguments. */
const ENDS = (a: string, b: string): CurveArg[] => [{ name: a, label: 'Start' }, { name: b, label: 'End' }];
const CURVE_ARGS: Record<string, CurveArg[]> = {
  CubicBezier: [{ name: 'start_anchor', label: 'Start' }, { name: 'start_handle', label: 'Start handle', of: 0 }, { name: 'end_handle', label: 'End handle', of: 3 }, { name: 'end_anchor', label: 'End' }],
  ArcBetweenPoints: ENDS('start', 'end'),
  CurvedArrow: ENDS('start_point', 'end_point'),
  CurvedDoubleArrow: ENDS('start_point', 'end_point'),
};

function argSlots(o: SceneObject, args: CurveArg[]): Slot[] | null {
  const star = o.args['*'] === undefined ? [] : splitTop(o.args['*']);
  const out = args.map(({ name, label, of }, i): Slot | null => {
    if (i < star.length) return { src: star[i], label, of, put: (x, text) => { const parts = splitTop(x.args['*']); parts[i] = text; x.args['*'] = parts.join(', '); } };
    return o.args[name] === undefined ? null : { src: o.args[name], label, of, put: (x, text) => void (x.args[name] = text) };
  });
  return out.every(Boolean) ? (out as Slot[]) : null;
}

/** What each method that adds to a path is given: where it goes to (0), or what pulls it, from the last point (-1) or to the next (1). */
const PATH_CALLS: Record<string, number[][]> = {
  start_new_path: [[0]], add_line_to: [[0]], add_cubic_bezier_curve_to: [[-1, 1, 0]], add_quadratic_bezier_curve_to: [[1, 0]],
  add_smooth_curve_to: [[0], [1, 0]], close_path: [[]],
};

/** The points of a path built call by call: `.start_new_path(a).add_line_to(b)…`; null when it is made another way. */
function pathSlots(o: SceneObject): Slot[] | null {
  const calls = chainCalls(o.chain) ?? [];
  const draws = calls.filter((c) => CHANGES.test(c.name));
  if (draws.length < 2 || draws[0].name !== 'start_new_path') return null;
  const out: Slot[] = [];
  let anchor = -1, anchors = 0;
  for (const c of draws) {
    const parts = c.args.trim() ? splitWithSpans(c.args) : [];
    const roles = PATH_CALLS[c.name]?.find((r) => r.length === parts.length);
    if (!roles || parts.some((p) => /^\w+\s*=(?!=)/.test(p.text.trim()))) return null;
    const first = out.length, next = first + roles.indexOf(0), last = anchor;
    const which = calls.indexOf(c);
    roles.forEach((role, i) => {
      if (role === 0) { anchor = first + i; anchors++; }
      out.push({
        src: parts[i].text, label: role === 0 ? `Point ${anchors}` : role < 0 ? `Handle leaving ${anchors}` : `Handle reaching ${anchors + 1}`, of: role === 0 ? undefined : role < 0 ? last : next,
        put: (x, text) => {
          const call = chainCalls(x.chain)![which];
          const span = splitWithSpans(call.args)[i];
          const lead = span.text.length - span.text.trimStart().length;
          const at = call.argStart + span.start + lead;
          const was = x.chain;
          x.chain = was.slice(0, at) + text + was.slice(at + span.text.trim().length);
          if (x.chain_layout?.join('') === was) { // (each line of calls stays a line)
            let from = 0;
            x.chain_layout = x.chain_layout.map((piece) => { const s = from; from += piece.length; return at >= s && at < from ? piece.slice(0, at - s) + text + piece.slice(at - s + span.text.trim().length) : piece; });
          } else delete x.chain_layout;
        },
      });
    });
  }
  return out;
}

function curveOf(slots: Slot[] | null): Shape | null {
  const at = slots?.length ? flat(slots.map((s) => s.src)) : null;
  return at && { kind: 'curve', points: slots!.map((s, i) => ({ pt: at.pts[i], label: s.label, ...(s.of !== undefined ? { of: s.of } : {}) })), z: at.z };
}

const CHANGES = /^(set_points|add_(?!updater|background)|start_new_path|close_path|append|shift|move_to|scale|rotate|stretch|flip|next_to|to_|align|arrange|apply_|become|match_)/;

/** A drawn path with the handles that make it that curve: `.start_new_path(a).add_cubic_bezier_curve_to(h, h, b)…`. */
export function withHandles(vertices: Pt[], smooth: boolean, z = 0): string {
  const fmt = (v: Pt) => fmtPt(v, z);
  const start = `.start_new_path(${fmt(vertices[0])})`;
  if (!smooth) return start + vertices.slice(1).map((v) => `.add_line_to(${fmt(v)})`).join('');
  const n = vertices.length - 1, k = vertices, closed = isClosed(vertices);
  // the handles leaving each point, as manim places them (smooth through every point): solved by going over them again and again
  const out: Pt[] = k.slice(0, n).map((p) => [...p] as Pt);
  for (let pass = 0; pass < 80; pass++) for (let i = 0; i < n; i++) for (const c of [0, 1] as const) {
    if (closed) out[i][c] = (4 * k[i][c] + 2 * k[i + 1][c] - out[(i + n - 1) % n][c] - out[(i + 1) % n][c]) / 4;
    else if (n === 1) out[0][c] = (2 * k[0][c] + k[1][c]) / 3;
    else if (i === 0) out[0][c] = (k[0][c] + 2 * k[1][c] - out[1][c]) / 2;
    else if (i === n - 1) out[i][c] = (8 * k[i][c] + k[n][c] - 2 * out[i - 1][c]) / 7;
    else out[i][c] = (4 * k[i][c] + 2 * k[i + 1][c] - out[i - 1][c] - out[i + 1][c]) / 4;
  }
  return start + out.map((h, i) => {
    const next = i + 1 < n ? out[i + 1] : closed ? out[0] : null;
    const into: Pt = next ? [2 * k[i + 1][0] - next[0], 2 * k[i + 1][1] - next[1]] : [(k[n][0] + h[0]) / 2, (k[n][1] + h[1]) / 2];
    return `.add_cubic_bezier_curve_to(${[h, into, k[i + 1]].map(fmt).join(', ')})`;
  }).join('');
}

/** The one call that gives a VMobject its points, `.set_points_smoothly([…])`; null when others change them. */
function pathCall(o: SceneObject) {
  const calls = chainCalls(o.chain) ?? [];
  const draws = calls.filter((c) => CHANGES.test(c.name));
  if (draws.length !== 1 || !/^set_points_(smoothly|as_corners)$/.test(draws[0].name)) return null;
  const points = parseList(draws[0].args);
  return points ? { call: draws[0], points } : null;
}

export const pathCode = (vertices: Pt[], smooth: boolean, z = 0) => `.${smooth ? 'set_points_smoothly' : 'set_points_as_corners'}([${vertices.map((v) => fmtPt(v, z)).join(', ')}])`;
export const isClosed = (vs: Pt[]) => vs.length > 2 && dist(vs[0], vs[vs.length - 1]) < 1e-6;

/** The points that matter of a line drawn by hand: those it can't lose without straying more than `tol`. */
export function simplify(points: Pt[], tol: number): Pt[] {
  if (points.length < 3) return points;
  const a = points[0], b = points[points.length - 1];
  let at = 0, far = 0;
  for (let i = 1; i < points.length - 1; i++) {
    const d = dist(points[i], nearestOnSegment(points[i], a, b).pt);
    if (d > far) { far = d; at = i; }
  }
  return far <= tol ? [a, b] : [...simplify(points.slice(0, at + 1), tol).slice(0, -1), ...simplify(points.slice(at), tol)];
}

/** Write a shape back into the object's defining arguments. */
export function writeShape(o: SceneObject, s: Shape): void {
  const a = o.args;
  switch (s.kind) {
    case 'point':
      delete a.point;
      o.pos = atXY(o.pos, s.center);
      return;
    case 'line':
      if (a['*'] !== undefined && !splitTop(a['*'])[0].startsWith('*')) { // by position, as it was
        const two = splitTop(a['*']).length > 1;
        a['*'] = [s.start, ...(two ? [s.end] : [])].map((p) => fmtPt(p, s.z)).join(', ');
        if (!two) a.end = fmtPt(s.end, s.z);
        return;
      }
      delete a['*'];
      a.start = fmtPt(s.start, s.z);
      a.end = fmtPt(s.end, s.z);
      return;
    case 'circle':
      a.radius = fmtNum(Math.max(0.01, s.r));
      o.scale = undefined;
      o.pos = atXY(o.pos, s.center);
      return;
    case 'rect':
      if (s.square) a.side_length = fmtNum(Math.max(0.01, s.w));
      else {
        a.width = fmtNum(Math.max(0.01, s.w));
        a.height = fmtNum(Math.max(0.01, s.h));
      }
      o.pos = atXY(o.pos, s.center);
      o.rotation = s.angle ? r3(s.angle) : undefined;
      return;
    case 'polygon':
      a['*'] = s.vertices.map((v) => fmtPt(v, s.z)).join(', ');
      return;
    case 'curve': {
      const slots = CURVE_ARGS[o.ctor.trim()] ? argSlots(o, CURVE_ARGS[o.ctor.trim()]) : pathSlots(o);
      const was = curveOf(slots);
      if (was?.kind === 'curve') was.points.forEach((p, i) => { if (dist(p.pt, s.points[i].pt) > 1e-6) slots![i].put(o, fmtPt(s.points[i].pt, s.z)); });
      return;
    }
    case 'path': {
      const { call } = pathCall(o)!;
      o.chain = o.chain.slice(0, call.at) + pathCode(s.vertices, s.smooth, s.z) + o.chain.slice(call.end);
      o.chain_layout = [o.chain]; // on the line that makes it
    }
  }
}

export interface Handle {
  id: string; // "start", "end", "r", "v0"…, "c0"… (rect corners)
  pt: Pt;
  title: string;
  from?: Pt; // the point it pulls the curve at
}

const rot = (p: Pt, deg: number): Pt => {
  const t = (deg * Math.PI) / 180;
  return [p[0] * Math.cos(t) - p[1] * Math.sin(t), p[0] * Math.sin(t) + p[1] * Math.cos(t)];
};
const add = (a: Pt, b: Pt): Pt => [a[0] + b[0], a[1] + b[1]];
const sub = (a: Pt, b: Pt): Pt => [a[0] - b[0], a[1] - b[1]];
const CORNERS: Pt[] = [[-1, 1], [1, 1], [1, -1], [-1, -1]];

export function handlesOf(s: Shape): Handle[] {
  switch (s.kind) {
    case 'point': return [];
    case 'line': return [{ id: 'start', pt: s.start, title: 'Start point' }, { id: 'end', pt: s.end, title: 'End point' }];
    case 'circle': return [{ id: 'r', pt: [s.center[0] + s.r, s.center[1]], title: `Radius ${fmtNum(s.r)}` }];
    case 'rect': return CORNERS.map(([sx, sy], i) => ({ id: `c${i}`, pt: add(s.center, rot([(sx * s.w) / 2, (sy * s.h) / 2], s.angle)), title: 'Corner (opposite corner stays)' }));
    case 'curve': return s.points.map((p, i) => ({ id: `v${i}`, pt: p.pt, title: p.label, ...(p.of !== undefined && s.points[p.of] ? { from: s.points[p.of].pt } : {}) }));
    case 'path': return (isClosed(s.vertices) ? s.vertices.slice(0, -1) : s.vertices).map((v, i) => ({ id: `v${i}`, pt: v, title: `Point ${i + 1} (Alt-click to remove)` }));
    case 'polygon': return s.vertices.map((v, i) => ({ id: `v${i}`, pt: v, title: `Vertex ${i + 1} (Alt-click to remove)` }));
  }
}

/** New shape after dragging handle `id` to `p`. */
export function dragHandle(s: Shape, id: string, p: Pt): Shape {
  switch (s.kind) {
    case 'line': return id === 'start' ? { ...s, start: p } : { ...s, end: p };
    case 'circle': return { ...s, r: Math.max(0.01, Math.hypot(p[0] - s.center[0], p[1] - s.center[1])) };
    case 'rect': {
      const i = Number(id.slice(1));
      const opp = add(s.center, rot([(CORNERS[(i + 2) % 4][0] * s.w) / 2, (CORNERS[(i + 2) % 4][1] * s.h) / 2], s.angle));
      const local = rot(sub(p, opp), -s.angle);
      let w = Math.abs(local[0]), h = Math.abs(local[1]);
      if (s.square) w = h = Math.max(w, h);
      const half = rot([Math.sign(local[0] || 1) * (w / 2), Math.sign(local[1] || 1) * (h / 2)], s.angle);
      return { ...s, w, h, center: add(opp, half) };
    }
    case 'polygon': return { ...s, vertices: s.vertices.map((v, k) => (`v${k}` === id ? p : v)) };
    case 'curve': { // (a point takes the handles at it along)
      const at = Number(id.slice(1)), by = sub(p, s.points[at].pt);
      return { ...s, points: s.points.map((q, k) => (k === at ? { ...q, pt: p } : q.of === at ? { ...q, pt: add(q.pt, by) } : q)) };
    }
    case 'path': {
      const last = s.vertices.length - 1;
      return { ...s, vertices: s.vertices.map((v, k) => (`v${k}` === id || (id === 'v0' && k === last && isClosed(s.vertices)) ? p : v)) };
    }
    default: return s;
  }
}

/** A whole-object canvas edit (move, scale, stretch, rotate about `pivot`) baked into the shape; null if it can't be. */
export function bakeTransform(s: Shape, t: { move?: Pt; scale?: number; stretch?: Pt; rotate?: number }, pivot: Pt): Shape | null {
  const map = (p: Pt): Pt => {
    let q = sub(p, pivot);
    if (t.stretch) q = [q[0] * t.stretch[0], q[1] * t.stretch[1]];
    if (t.scale !== undefined) q = [q[0] * t.scale, q[1] * t.scale];
    if (t.rotate) q = rot(q, t.rotate);
    q = add(q, pivot);
    return t.move ? add(q, t.move) : q;
  };
  switch (s.kind) {
    case 'point': return t.move ? { ...s, center: map(s.center) } : null; // a dot's scale/rotation are style, not geometry
    case 'line': return { ...s, start: map(s.start), end: map(s.end) };
    case 'curve': return { ...s, points: s.points.map((q) => ({ ...q, pt: map(q.pt) })) };
    case 'polygon': case 'path': return { ...s, vertices: s.vertices.map(map) };
    case 'circle':
      if (t.stretch || t.rotate) return null;
      return { ...s, center: t.move ? add(s.center, t.move) : s.center, r: s.r * (t.scale ?? 1) };
    case 'rect':
      if (t.move) return { ...s, center: add(s.center, t.move) };
      if (t.scale !== undefined) return { ...s, w: s.w * t.scale, h: s.h * t.scale };
      if (t.stretch && !s.square) {
        // Stretch along the screen axes: exact for an unrotated rectangle.
        if (s.angle % 180 === 0) return { ...s, w: s.w * t.stretch[0], h: s.h * t.stretch[1] };
        if (s.angle % 90 === 0) return { ...s, w: s.w * t.stretch[1], h: s.h * t.stretch[0] };
        return null;
      }
      if (t.rotate) return { ...s, angle: ((s.angle + t.rotate) % 360 + 360) % 360 };
      return null;
  }
}

/** Shape → scene-space center, for labels and pivots. */
export function shapeCenter(s: Shape): Pt {
  switch (s.kind) {
    case 'point': case 'circle': case 'rect': return s.center;
    case 'line': return [(s.start[0] + s.end[0]) / 2, (s.start[1] + s.end[1]) / 2];
    case 'polygon': case 'path': case 'curve': {
      const vs = s.kind === 'curve' ? s.points.filter((q) => q.of === undefined).map((q) => q.pt) : s.vertices;
      const xs = vs.map((v) => v[0]), ys = vs.map((v) => v[1]);
      return [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2];
    }
  }
}

// ---------------------------------------------------------------- snapping helpers

export const dist = (a: Pt, b: Pt) => Math.hypot(a[0] - b[0], a[1] - b[1]);

/** Closest point to `p` on segment ab, and its parameter t in [0, 1]. */
export function nearestOnSegment(p: Pt, a: Pt, b: Pt): { pt: Pt; t: number } {
  const d = sub(b, a);
  const len2 = d[0] * d[0] + d[1] * d[1];
  const t = len2 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * d[0] + (p[1] - a[1]) * d[1]) / len2)) : 0;
  return { pt: [a[0] + d[0] * t, a[1] + d[1] * t], t };
}

/** Closest point on a polyline. */
export function nearestOnPath(p: Pt, path: Pt[]): { pt: Pt; d: number } | null {
  let best: { pt: Pt; d: number } | null = null;
  for (let i = 0; i + 1 < path.length; i++) {
    const { pt } = nearestOnSegment(p, path[i], path[i + 1]);
    const d = dist(p, pt);
    if (!best || d < best.d) best = { pt, d };
  }
  return best;
}
