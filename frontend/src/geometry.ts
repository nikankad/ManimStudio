// Editable geometry of free (unlinked) shapes drawn on the canvas.
//
// A shape is "free" when its defining arguments are plain numbers: Line(start, end), Circle(radius) at
// a position, Rectangle(width, height), Polygon(*vertices), Dot at a position. Its handles edit those
// arguments directly, and whole-object moves/scales/rotations are baked into them so the shape stays
// editable through its defining parameters. Anything written as custom Python falls back to the
// generic transform fields (pos / scale / stretch / rotation).

import { chainCalls } from './keyframes';
import { evalNumber, evalVector, fmtNum, parseList, splitTop } from './pyparse';
import { standsAlone } from './construct';
import type { Pt, SceneObject } from './types';

export type Shape =
  | { kind: 'point'; center: Pt }
  | { kind: 'line'; start: Pt; end: Pt }
  | { kind: 'circle'; center: Pt; r: number }
  | { kind: 'rect'; center: Pt; w: number; h: number; angle: number; square: boolean }
  | { kind: 'polygon'; vertices: Pt[] }
  | { kind: 'path'; vertices: Pt[]; smooth: boolean }; // a VMobject drawn through points; closed when it ends where it starts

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
export const fmtPt = (p: Pt) => `np.array([${fmtNum(p[0])}, ${fmtNum(p[1])}, 0])`;

/** Defining geometry of a free shape, or null when it isn't one (linked, custom Python, transformed…). */
export function freeShape(o: SceneObject): Shape | null {
  if (o.link && !standsAlone(o)) return null;
  const c = o.ctor.trim();
  const a = o.args;
  if (c === 'Dot' || c === 'SmallDot') {
    const center = xy(o.pos) ?? pt2(a.point, [0, 0]);
    return center ? { kind: 'point', center: [...center] as Pt } : null;
  }
  if (LINE_LIKE.has(c)) {
    if (o.pos || !identity(o)) return null;
    let s = a.start, e = a.end;
    if (a['*'] !== undefined) [s, e] = splitTop(a['*']);
    const start = pt2(s, [-1, 0]), end = pt2(e, [1, 0]);
    return start && end ? { kind: 'line', start, end } : null;
  }
  if (c === 'Circle') {
    if ((o.stretch ?? [1, 1]).some((v) => v !== 1) || a.arc_center) return null;
    const r = a.radius === undefined ? 1 : evalNumber(a.radius);
    return r === null ? null : { kind: 'circle', center: xy(o.pos) ?? [0, 0], r: r * (o.scale ?? 1) };
  }
  if (c === 'Rectangle' || c === 'Square') {
    if ((o.scale ?? 1) !== 1 || (o.stretch ?? [1, 1]).some((v) => v !== 1)) return null;
    const square = c === 'Square';
    const w = square ? (a.side_length === undefined ? 2 : evalNumber(a.side_length)) : a.width === undefined ? 4 : evalNumber(a.width);
    const h = square ? w : a.height === undefined ? 2 : evalNumber(a.height);
    return w === null || h === null ? null : { kind: 'rect', center: xy(o.pos) ?? [0, 0], w, h, angle: o.rotation ?? 0, square };
  }
  if (c === 'Polygon') {
    if (o.pos || !identity(o) || !a['*']) return null;
    const vs = splitTop(a['*']).map((s) => pt2(s, null));
    return vs.length >= 3 && vs.every(Boolean) ? { kind: 'polygon', vertices: vs as Pt[] } : null;
  }
  if (c === 'VMobject') {
    if (o.pos || !identity(o)) return null;
    const vs = pathCall(o)?.points.map((s) => pt2(s, null));
    return vs && vs.length >= 2 && vs.every(Boolean) ? { kind: 'path', vertices: vs as Pt[], smooth: /set_points_smoothly/.test(o.chain) } : null;
  }
  return null;
}

/** The one call that gives a VMobject its points, `.set_points_smoothly([…])`; null when others change them. */
function pathCall(o: SceneObject) {
  const calls = chainCalls(o.chain) ?? [];
  const draws = calls.filter((c) => /^(set_points|add_|start_new_path|close_path|append|shift|move_to|scale|rotate|stretch|flip|next_to|to_|align|arrange|apply_|become|match_)/.test(c.name));
  if (draws.length !== 1 || !/^set_points_(smoothly|as_corners)$/.test(draws[0].name)) return null;
  const points = parseList(draws[0].args);
  return points ? { call: draws[0], points } : null;
}

export const pathCode = (vertices: Pt[], smooth: boolean) => `.${smooth ? 'set_points_smoothly' : 'set_points_as_corners'}([${vertices.map(fmtPt).join(', ')}])`;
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
      delete a['*'];
      a.start = fmtPt(s.start);
      a.end = fmtPt(s.end);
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
      a['*'] = s.vertices.map(fmtPt).join(', ');
      return;
    case 'path': {
      const { call } = pathCall(o)!;
      o.chain = o.chain.slice(0, call.at) + pathCode(s.vertices, s.smooth) + o.chain.slice(call.end);
      o.chain_layout = [o.chain]; // on the line that makes it
    }
  }
}

export interface Handle {
  id: string; // "start", "end", "r", "v0"…, "c0"… (rect corners)
  pt: Pt;
  title: string;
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
    case 'polygon': case 'path': {
      const xs = s.vertices.map((v) => v[0]), ys = s.vertices.map((v) => v[1]);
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
