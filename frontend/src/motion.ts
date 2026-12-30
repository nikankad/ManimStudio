// Motion that keeps going: what an object does on every frame, as an updater. Each kind is one line of manim with a few
// values to set (`b.add_updater(lambda m, dt: m.rotate(45 * DEGREES * dt))`); one written by hand that says the same is
// recognised, and any other stays code.

import { addAnimation, asOneEdit, uid, updateDoc, placeStepAt, getState, selectClips, frameSnap, setState, addShape } from './store';
import { findAnim, type Rule } from './timeline';
import type { SceneDoc } from './types';
import { type Fn, writeDef } from './functions';
import { type Call, formatChain, parseChain, renameIdentifiers } from './pyparse';

export type FieldKind = 'number' | 'point' | 'object' | 'tracker' | 'side';
export interface MotionField { id: string; label: string; kind: FieldKind; start: string; unit?: string; step?: number }
export interface Motion {
  id: string;
  label: string;
  hint: string;
  fields: MotionField[];
  code: (v: Record<string, string>) => string;
  read: RegExp; // the fields, in order, of the code it makes (spaces aside)
}

const NUM = '(-?[\\d.]+)', NAME = '((?:self\\.)?[A-Za-z_]\\w*)', SRC = '(.+?)';
const says = (body: string, dt = false) => new RegExp(`^lambda(\\w+)${dt ? ',(\\w+)' : ''}:${body}$`);

export const MOTIONS: Motion[] = [
  {
    id: 'spin', label: 'Spin', hint: 'Turns about its centre, all the time',
    fields: [{ id: 'speed', label: 'Speed', kind: 'number', start: '45', unit: '°/s', step: 1 }],
    code: (v) => `lambda m, dt: m.rotate(${v.speed} * DEGREES * dt)`, read: says(`\\1\\.rotate\\(${NUM}\\*DEGREES\\*\\2\\)`, true),
  },
  {
    id: 'orbit', label: 'Orbit', hint: 'Goes round a point or another object',
    fields: [{ id: 'speed', label: 'Speed', kind: 'number', start: '45', unit: '°/s', step: 1 }, { id: 'about', label: 'Around', kind: 'point', start: 'ORIGIN' }],
    code: (v) => `lambda m, dt: m.rotate(${v.speed} * DEGREES * dt, about_point=${v.about})`, read: says(`\\1\\.rotate\\(${NUM}\\*DEGREES\\*\\2,about_point=${SRC}\\)`, true),
  },
  {
    id: 'drift', label: 'Drift', hint: 'Moves at a steady speed',
    fields: [{ id: 'x', label: 'Right', kind: 'number', start: '0.5', unit: '/s', step: 0.05 }, { id: 'y', label: 'Up', kind: 'number', start: '0', unit: '/s', step: 0.05 }],
    code: (v) => `lambda m, dt: m.shift((${v.x} * RIGHT + ${v.y} * UP) * dt)`, read: says(`\\1\\.shift\\(\\(${NUM}\\*RIGHT\\+${NUM}\\*UP\\)\\*\\2\\)`, true),
  },
  {
    id: 'grow', label: 'Grow', hint: 'Gets bigger (or smaller, below 0) all the time',
    fields: [{ id: 'rate', label: 'By', kind: 'number', start: '0.1', unit: '×/s', step: 0.01 }],
    code: (v) => `lambda m, dt: m.scale(1 + ${v.rate} * dt)`, read: says(`\\1\\.scale\\(1\\+${NUM}\\*\\2\\)`, true),
  },
  {
    id: 'beside', label: 'Stay beside', hint: 'Keeps next to another object wherever it goes',
    fields: [{ id: 'to', label: 'Object', kind: 'object', start: '' }, { id: 'side', label: 'Side', kind: 'side', start: 'UP' }],
    code: (v) => `lambda m: m.next_to(${v.to}, ${v.side})`, read: says(`\\1\\.next_to\\(${NAME},(UP|DOWN|LEFT|RIGHT|UL|UR|DL|DR)\\)`),
  },
  {
    id: 'on', label: 'Stay on', hint: 'Keeps its centre on another object’s',
    fields: [{ id: 'to', label: 'Object', kind: 'object', start: '' }],
    code: (v) => `lambda m: m.move_to(${v.to})`, read: says(`\\1\\.move_to\\(${NAME}\\)`),
  },
  {
    id: 'x', label: 'x from a value', hint: 'Its x is a parameter’s value',
    fields: [{ id: 't', label: 'Parameter', kind: 'tracker', start: '' }],
    code: (v) => `lambda m: m.set_x(${v.t}.get_value())`, read: says(`\\1\\.set_x\\(${NAME}\\.get_value\\(\\)\\)`),
  },
  {
    id: 'y', label: 'y from a value', hint: 'Its y is a parameter’s value',
    fields: [{ id: 't', label: 'Parameter', kind: 'tracker', start: '' }],
    code: (v) => `lambda m: m.set_y(${v.t}.get_value())`, read: says(`\\1\\.set_y\\(${NAME}\\.get_value\\(\\)\\)`),
  },
  {
    id: 'width', label: 'Width from a value', hint: 'As wide as a parameter’s value',
    fields: [{ id: 't', label: 'Parameter', kind: 'tracker', start: '' }],
    code: (v) => `lambda m: m.scale_to_fit_width(${v.t}.get_value())`, read: says(`\\1\\.scale_to_fit_width\\(${NAME}\\.get_value\\(\\)\\)`),
  },
  {
    id: 'opacity', label: 'Opacity from a value', hint: 'As opaque as a parameter’s value, 0 to 1',
    fields: [{ id: 't', label: 'Parameter', kind: 'tracker', start: '' }],
    code: (v) => `lambda m: m.set_opacity(${v.t}.get_value())`, read: says(`\\1\\.set_opacity\\(${NAME}\\.get_value\\(\\)\\)`),
  },
];

/** What an updater does, when it is one of the above: which, and its values. */
export function readMotion(code: string): { motion: Motion; values: Record<string, string> } | null {
  const s = code.replace(/^\s*(lambda)\s+/, '$1').replace(/\s+/g, '');
  for (const motion of MOTIONS) {
    const m = s.match(motion.read);
    if (!m) continue;
    const got = m.slice(m.length - motion.fields.length); // (after the names of its parameters)
    return { motion, values: Object.fromEntries(motion.fields.map((f, i) => [f.id, got[i]])) };
  }
  return null;
}

/** One method an updater calls every frame, when it is one of the motions above. */
export function readCall(call: Call, fn: Fn): { motion: Motion; values: Record<string, string> } | null {
  const body = `${fn.params[0]}${formatChain([call])}`;
  return readMotion(`lambda ${fn.params[0]}: ${body}`) ?? readMotion(`lambda ${fn.params[0]}, ${fn.params[1] ?? 'dt'}: ${body}`);
}

/** The methods of a motion as an updater calls them, under the names of its own parameters. */
export function motionCalls(m: Motion, values: Record<string, string>, fn: Fn): { calls: Call[]; params: string[] } {
  const [, args, body] = m.code(values).match(/^lambda ([^:]*): m([\s\S]*)$/)!;
  const params = args.includes('dt') && fn.params.length < 2 ? [...fn.params, 'dt'] : fn.params;
  return { calls: parseChain(renameIdentifiers(body, new Map([['m', fn.params[0]], ['dt', params[1] ?? 'dt']]))) ?? [], params };
}

/** Change what an updater does: in its lambda, or in the function it names. */
export function setUpdater(r: Rule, fn: Fn, next: Parameters<Fn['write']>[0]) {
  const code = fn.write(next);
  if (fn.at === 'lambda') return setMotion(r, code);
  updateDoc((d) => writeDef(d, r.code.trim(), fn, code), `motion:${r.id}`);
}

/** Start a motion of `name` at the playhead. */
export function startMotion(name: string, code: string) {
  const step = { id: uid('s'), kind: 'apply' as const, target: name, chain: `.add_updater(${code})` };
  updateDoc((d) => void placeStepAt(d, step));
}

/** Everything that keeps `name` moving stops at the playhead. */
export function stopMotion(name: string) {
  const step = { id: uid('s'), kind: 'apply' as const, target: name, chain: '.clear_updaters()' };
  updateDoc((d) => void placeStepAt(d, step));
}

/** Where a rule's updater is written: an object's methods, or a statement's. */
const holder = (d: SceneDoc, r: Rule) => (r.object ? d.objects.find((o) => o.id === r.id) : d.timeline.find((s) => s.id === r.id));

export function setMotion(r: Rule, code: string) {
  updateDoc((d) => {
    const h = holder(d, r);
    if (!h?.chain) return;
    const at = h.chain.indexOf(r.code);
    if (at < 0) return;
    h.chain = h.chain.slice(0, at) + code + h.chain.slice(at + r.code.length);
    if ('chain_layout' in h) delete h.chain_layout;
  }, `motion:${r.id}`);
}

export function removeMotion(r: Rule) {
  updateDoc((d) => {
    const h = holder(d, r);
    if (!h?.chain) return;
    const at = h.chain.indexOf(r.code);
    const from = h.chain.lastIndexOf('.add_updater', at);
    const to = h.chain.indexOf(')', at + r.code.length) + 1;
    if (at < 0 || from < 0 || !to) return;
    h.chain = h.chain.slice(0, from) + h.chain.slice(to);
    if ('chain_layout' in h) delete h.chain_layout;
    if (!r.object && !h.chain.trim()) d.timeline = d.timeline.filter((s) => s.id !== r.id);
  });
}

export const selectMotion = (r: Rule) => (setState({ time: frameSnap(r.start), showVideo: false }), r.object ? undefined : selectClips([r.id]));

/** An object goes along a curve: `path = VMobject().set_points_smoothly([…])`, then `MoveAlongPath(dot, path)` at the playhead. */
export function alongPath(name: string, code: string) {
  asOneEdit(() => {
    const start = getState().time;
    const id = addShape({ ctor: 'VMobject', name: `${name}_path`, chain: code, intro: null }); // (nothing draws it: it is only a way to go)
    setState({ time: start });
    const path = getState().doc.objects.find((o) => o.id === id)!.name;
    const clip = addAnimation('MoveAlongPath', name);
    updateDoc((d) => void (findAnim(d, clip)!.anim.args = { path }));
  });
}

/** A line drawn behind an object as it moves, from the playhead on: `TracedPath(dot.get_center)`. */
export function leaveTrail(name: string, fades: boolean) {
  const o = getState().doc.objects.find((x) => x.name === name)!;
  addShape({
    ctor: 'TracedPath', name: `${name}_trail`, from: [o.id], late: true,
    args: { '*': `${name}.get_center`, stroke_color: 'YELLOW', stroke_width: '4', ...(fades ? { dissipating_time: '1' } : {}) },
  });
}
