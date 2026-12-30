// What a turned 3D camera does to points: manim's own projection (ThreeDCamera.project_points), and back again for a
// point known to be on a level plane, so things can be drawn and dragged where they are seen.

import type { Pt, View3D } from './types';

type P3 = [number, number, number];

/** Where the point `p` of the scene is on the canvas. */
export function seen(v: View3D, [cx, cy]: Pt, p: P3): Pt {
  const q: P3 = [p[0] - cx, p[1] - cy, p[2]];
  const far = v.focal - (v.depth[0] * q[0] + v.depth[1] * q[1] + v.depth[2] * q[2]);
  const f = far <= 0 ? 1e6 : v.focal / far;
  const at = (i: 0 | 1) => (v.axes[0][i] * q[0] + v.axes[1][i] * q[1] + v.axes[2][i] * q[2]) * f;
  return [at(0) + cx, at(1) + cy];
}

/** The point at height `z` seen at `s` on the canvas; null when that level is (nearly) edge-on. */
export function onLevel(v: View3D, [cx, cy]: Pt, s: Pt, z = 0): Pt | null {
  const [[a, c], [b, d], [e, g]] = v.axes;
  const det = a * d - b * c;
  if (Math.abs(det) < 0.08 * v.zoom * v.zoom) return null;
  let f = 1, x = 0, y = 0;
  for (let i = 0; i < 12; i++) { // (how far it is changes how big it is drawn)
    const u = (s[0] - cx) / f - e * z, w = (s[1] - cy) / f - g * z;
    x = (u * d - w * b) / det;
    y = (a * w - c * u) / det;
    const far = v.focal - (v.depth[0] * x + v.depth[1] * y + v.depth[2] * z);
    f = far <= 0 ? 1 : v.focal / far;
  }
  return [x + cx, y + cy];
}

/** How far up (z) a move of `by` on the canvas takes something. */
export function raised(v: View3D, by: Pt): number {
  const [ux, uy] = v.axes[2];
  const len = ux * ux + uy * uy;
  return len < 1e-4 ? 0 : (by[0] * ux + by[1] * uy) / len;
}
