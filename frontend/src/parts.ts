// Parts of an object (axes.x_axis, arrow.tip, words[0:5], table.get_rows()[0]): found by the backend in the object
// itself (mathengine/parts.py), configured with the methods called on them right after the object is made, as in
// code: `axes.x_axis.set_color(RED)`, an apply step of the timeline.

import { useEffect, useRef, useState } from 'react';
import { api } from './api';
import { pointSrc } from './keyframes';
import { evalNumber, evalVector, formatChain, parseChain, splitTop } from './pyparse';
import { getState, previewEdit, projectEpoch, recordTransform, setState, uid, updateDoc, useStore, type Center, type TransformDelta } from './store';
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

/** Where the part `expr` of `obj` is at the playhead, and what it is made of there. */
export function usePartNow(obj: SceneObject | undefined, expr?: string) {
  const time = useStore((s) => s.time);
  const playing = useStore((s) => s.playing);
  return useParts(obj && expr && !playing ? obj.name : '', expr, time);
}

/** The methods that move, size or turn a part as a drag on the canvas did, joined to the last one when it is the same. */
function transformed(chain: string, t: TransformDelta): string {
  const calls = parseChain(chain) ?? [];
  const last = calls[calls.length - 1];
  const r3 = (v: number) => Math.round(v * 1000) / 1000;
  const put = (name: string, args: string) => formatChain([...(last?.name === name ? calls.slice(0, -1) : calls), { name, args }]);
  if (t.move || t.lift) {
    const was = last?.name === 'shift' ? evalVector(last.args) : null;
    const by = [(was?.[0] ?? 0) + (t.move?.[0] ?? 0), (was?.[1] ?? 0) + (t.move?.[1] ?? 0), (was?.[2] ?? 0) + (t.lift ?? 0)].map(r3);
    if (last?.name === 'shift' && !was) return `${chain}.shift(np.array([${by.join(', ')}]))`;
    return put('shift', by[2] ? `np.array([${by.join(', ')}])` : pointSrc([by[0], by[1]], ''));
  }
  const old = last ? evalNumber(splitTop(last.args)[0] ?? '') : null;
  const plain = !!last && !/,|=/.test(last.args) && old !== null;
  if (t.scale !== undefined) return last?.name === 'scale' && plain ? put('scale', String(r3(old! * t.scale))) : `${chain}.scale(${r3(t.scale)})`;
  if (t.stretch) return `${chain}.stretch(${t.stretch[0] !== 1 ? `${r3(t.stretch[0])}, 0` : `${r3(t.stretch[1])}, 1`})`;
  if (t.rotate) return last?.name === 'rotate' && plain ? put('rotate', `${r3((old! * 180) / Math.PI + t.rotate)} * DEGREES`) : `${chain}.rotate(${r3(t.rotate)} * DEGREES)`;
  return chain;
}

/** Show a part being dragged. */
export function previewPart(id: string, expr: string, t: TransformDelta) {
  if (getState().record) return;
  previewEdit((d) => editPart(d, id, expr, (s) => void (s.chain = transformed(s.chain ?? '', t))));
}

/** A part was dragged: change where it is from the start, or in record mode animate it to there. */
export function commitPart(id: string, expr: string, t: TransformDelta, center: Center | null) {
  setState({ previewDoc: null });
  if (getState().record) return recordTransform(expr, t, center);
  updateDoc((d) => editPart(d, id, expr, (s) => void (s.chain = transformed(s.chain ?? '', t))));
}

/**
 * What an object (or the part `expr` of it) is made of and how it looks as created. While a change is being measured,
 * the last answer stays; `null` before the first one, or when the scene can't make it. `at`: as it is at that time.
 */
export function useParts(name: string, expr = name, at?: number): (PartsResult & { ok: true }) | null {
  const doc = useStore((s) => s.doc);
  const [got, setGot] = useState<{ key: string; data: PartsResult } | null>(null);
  const request = useRef(0);
  const key = name ? `${name}|${expr}|${at === undefined ? '' : 'now'}` : ''; // (no name: nothing to look at)
  useEffect(() => {
    if (!key) return;
    const n = ++request.current;
    const opened = projectEpoch();
    const t = setTimeout(() => {
      api.parts(doc, name, expr, at).then((data) => {
        if (n === request.current && projectEpoch() === opened && (data.ok || getState().doc === doc)) setGot((g) => (data.ok || g?.key !== key ? { key, data } : g));
      }).catch(() => undefined); // (the preview says when the backend doesn't answer)
    }, got?.key === key ? 350 : 60);
    return () => clearTimeout(t);
  }, [doc, key, at]); // eslint-disable-line react-hooks/exhaustive-deps
  return got?.key === key && got.data.ok ? got.data : null;
}
