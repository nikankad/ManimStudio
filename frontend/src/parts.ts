// Parts of an object (axes.x_axis, arrow.tip, words[0:5], table.get_rows()[0]): found by the backend in the object
// itself (mathengine/parts.py), configured with the methods called on them right after the object is made, as in
// code: `axes.x_axis.set_color(RED)`, an apply step of the timeline.

import { useEffect, useRef, useState } from 'react';
import { api } from './api';
import { getState, projectEpoch, uid, useStore } from './store';
import { rootName, setupRange } from './timeline';
import type { PartsResult, SceneDoc, SceneObject, Step } from './types';

const same = (a: string, b: string) => a.replace(/\s+/g, '') === b.replace(/\s+/g, '');

/** The step that configures the part `expr` of `obj` before anything plays. */
export function partStep(d: SceneDoc, obj: SceneObject, expr: string): Step | undefined {
  const { from, to } = setupRange(d, obj);
  return d.timeline.slice(from, to).filter((s) => s.kind === 'apply' && !s.disabled && same(s.target ?? '', expr)).pop();
}

/** Change how the part `expr` is configured; the step is added when it has none, and goes with its last method. */
export function editPart(d: SceneDoc, objId: string, expr: string, fn: (s: Step) => void) {
  const obj = d.objects.find((o) => o.id === objId);
  if (!obj) return;
  let step = partStep(d, obj, expr);
  if (!step) {
    const { from, to } = setupRange(d, obj);
    let at = from; // after what already configures the object
    for (let i = from; i < to; i++) if (d.timeline[i].kind === 'apply' && rootName(d.timeline[i].target ?? '') === obj.name) at = i + 1;
    step = { id: uid('s'), kind: 'apply', target: expr, chain: '' };
    d.timeline.splice(at, 0, step);
  }
  fn(step);
  if (!step.chain?.trim()) d.timeline = d.timeline.filter((s) => s !== step);
}

/**
 * What an object (or the part `expr` of it) is made of and how it looks as created. While a change is being measured,
 * the last answer stays; `null` before the first one, or when the scene can't make it.
 */
export function useParts(name: string, expr = name): (PartsResult & { ok: true }) | null {
  const doc = useStore((s) => s.doc);
  const [got, setGot] = useState<{ key: string; data: PartsResult } | null>(null);
  const request = useRef(0);
  const key = name ? `${name}|${expr}` : ''; // (no name: nothing to look at)
  useEffect(() => {
    if (!key) return;
    const n = ++request.current;
    const opened = projectEpoch();
    const t = setTimeout(() => {
      api.parts(doc, name, expr).then((data) => {
        if (n === request.current && projectEpoch() === opened && (data.ok || getState().doc === doc)) setGot((g) => (data.ok || g?.key !== key ? { key, data } : g));
      }).catch(() => undefined); // (the preview says when the backend doesn't answer)
    }, got?.key === key ? 350 : 60);
    return () => clearTimeout(t);
  }, [doc, key]); // eslint-disable-line react-hooks/exhaustive-deps
  return got?.key === key && got.data.ok ? got.data : null;
}
