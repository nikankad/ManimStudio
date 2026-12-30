// Putting objects in order: lined up, spread out, in a row or a grid, next to each other, in a group, or combined into
// one shape. What manim has a method for is written with it (`VGroup(a, b).arrange(DOWN)`, `b.next_to(a, UP)`,
// `Union(a, b)`), so it stays true when the objects change; lining up what is already placed moves it there.

import { arrangerOf, membersOf, ownsPosition, renameRefs, sortByDependencies, wouldCycle } from './construct';
import { chainCalls } from './keyframes';
import { evalNumber, parseArgs } from './pyparse';
import { readLook } from './look';
import { addShape, getState, moveObjects, selectObjects, toast, updateDoc, type Center } from './store';
import { newAnim, renameInTimeline, stepTargets } from './timeline';
import type { ObjInfo, SceneDoc, SceneObject } from './types';

type Box = [number, number, number, number];
type Placed = { o: SceneObject; box: Box; at: Center };

const infoOf = (id: string): ObjInfo | undefined => getState().frame?.objects.find((o) => o.id === id);
const objects = (ids: string[]) => ids.map((id) => getState().doc.objects.find((o) => o.id === id)).filter((o): o is SceneObject => !!o);
const r3 = (v: number) => Math.round(v * 1000) / 1000;

/** The selected objects with where they are now; ones with nothing to see are left out. */
function placed(ids: string[]): Placed[] {
  return objects(ids).flatMap((o) => {
    const i = infoOf(o.id);
    if (!i?.box) return [];
    return [{ o, box: i.box as Box, at: [...(i.center ?? [(i.box[0] + i.box[2]) / 2, (i.box[1] + i.box[3]) / 2]), i.z ?? 0] as Center }];
  });
}

function move(moves: { p: Placed; by: [number, number] }[]) {
  const { doc, record } = getState();
  const held = record ? undefined : moves.find(({ p, by }) => Math.hypot(...by) > 1e-3 && arrangerOf(p.o, doc));
  if (held) return toast(`${held.p.o.name} is arranged by ${arrangerOf(held.p.o, doc)!.name}: change the group, or ungroup it first`);
  const fixed = moveObjects(moves.map(({ p, by }) => ({ id: p.o.id, by, from: p.at })));
  if (fixed.length) toast(`${fixed.join(', ')} stay${fixed.length > 1 ? '' : 's'}: placed by what ${fixed.length > 1 ? 'they are' : 'it is'} connected to`);
}

export type Edge = 'left' | 'center' | 'right' | 'top' | 'middle' | 'bottom';

/** Line objects up with the first one selected (one object: with the frame). */
export function align(ids: string[], edge: Edge) {
  const all = placed(ids);
  if (!all.length) return toast('Nothing to line up is on screen here');
  const cam = getState().frame?.camera ?? { center: [0, 0], width: 14.222, height: 8 };
  const frame: Box = [cam.center[0] - cam.width / 2 + 0.5, cam.center[1] - cam.height / 2 + 0.5, cam.center[0] + cam.width / 2 - 0.5, cam.center[1] + cam.height / 2 - 0.5]; // (manim keeps 0.5 from the edges)
  // a fixed one can't come to the others: they go to it
  const to = all.length === 1 ? frame : (all.find((p) => ownsPosition(p.o)) ?? all[0]).box;
  const x = (b: Box) => (edge === 'left' ? b[0] : edge === 'right' ? b[2] : (b[0] + b[2]) / 2);
  const y = (b: Box) => (edge === 'bottom' ? b[1] : edge === 'top' ? b[3] : (b[1] + b[3]) / 2);
  const across = edge === 'left' || edge === 'center' || edge === 'right';
  move(all.map((p) => ({ p, by: across ? [x(to) - x(p.box), 0] : [0, y(to) - y(p.box)] })));
}

/** Equal gaps between objects, the outer two staying where they are. */
export function distribute(ids: string[], axis: 0 | 1) {
  const all = placed(ids).sort((a, b) => a.box[axis] + a.box[axis + 2] - b.box[axis] - b.box[axis + 2]);
  if (all.length < 3) return toast('Spreading out needs three objects or more on screen');
  const size = (p: Placed) => p.box[axis + 2] - p.box[axis];
  const room = all[all.length - 1].box[axis + 2] - all[0].box[axis];
  const gap = (room - all.reduce((t, p) => t + size(p), 0)) / (all.length - 1);
  let at = all[0].box[axis];
  move(all.map((p) => {
    const by = at - p.box[axis];
    at += size(p) + gap;
    return { p, by: axis === 0 ? [by, 0] : [0, by] };
  }));
}

// ---------------------------------------------------------------------------- groups

const vector = (o: SceneObject) => getState().catalog?.mobjects.find((m) => m.name === o.ctor)?.vector !== false;

/** Objects as one: `VGroup(a, b)` (`Group` when one is a picture), made right after them. Returns its id. */
export function group(ids: string[], chain = '', pos: SceneObject['pos'] = null): string {
  const objs = objects(ids);
  return addShape({ ctor: objs.every(vector) ? 'VGroup' : 'Group', name: 'group', args: { '*': objs.map((o) => o.name).join(', ') }, chain, pos, from: ids, intro: null });
}

/** A group's members on their own again: where they are now, and everything the group did is done to `VGroup(a, b)`. */
export function ungroup(id: string) {
  const { doc } = getState();
  const g = doc.objects.find((o) => o.id === id);
  const members = g && membersOf(g, doc);
  if (!g || !members) return toast('This group is written as code: its members have no names of their own');
  const shaped = !!(g.pos || g.chain.trim() || g.scale || g.stretch || g.rotation);
  updateDoc((d) => {
    const o = d.objects.find((x) => x.id === id)!;
    if (shaped) for (const m of members) {
      const at = infoOf(m.id)?.center, own = d.objects.find((x) => x.id === m.id)!;
      if (at && !ownsPosition(own)) {
        own.pos = [r3(at[0]), r3(at[1])];
        if (g.scale) own.scale = r3((own.scale ?? 1) * g.scale);
      }
    }
    const names = new Map([[o.name, `${o.ctor}(${o.args['*']})`]]);
    d.objects = d.objects.filter((x) => x !== o);
    for (const x of d.objects) {
      const list = x.args['*'];
      if (list && membersNamed(list, o.name)) x.args['*'] = list.split(',').map((s) => (s.trim() === o.name ? o.args['*'] : s.trim())).join(', '); // a group in a group
      renameRefs(x, names);
    }
    renameInTimeline(d, names);
  });
  selectObjects(members.map((m) => m.id));
}
const membersNamed = (list: string, name: string) => /^[\w\s,]+$/.test(list) && list.split(',').some((s) => s.trim() === name);

export type Layout = 'row' | 'column' | 'grid';

/** In a row, a column or a grid, about where they are now: `VGroup(a, b).arrange(RIGHT, buff=0.5)`. */
export function arrange(ids: string[], how: Layout) {
  const { doc } = getState();
  const one = ids.length === 1 ? doc.objects.find((o) => o.id === ids[0]) : undefined;
  const count = one ? membersOf(one, doc)?.length ?? infoOf(one.id)?.parts?.length ?? 4 : ids.length;
  const call = how === 'row' ? '.arrange(RIGHT, buff=0.5)' : how === 'column' ? '.arrange(DOWN, buff=0.5)' : `.arrange_in_grid(cols=${Math.ceil(Math.sqrt(count))}, buff=0.5)`;
  if (one) {
    updateDoc((d) => {
      const o = d.objects.find((x) => x.id === one.id)!;
      const was = (chainCalls(o.chain) ?? []).filter((c) => c.name === 'arrange' || c.name === 'arrange_in_grid').pop();
      const at = infoOf(o.id)?.center;
      if (!o.pos && at && Math.hypot(at[0], at[1]) > 0.01) o.pos = [r3(at[0]), r3(at[1])];
      o.chain = was ? o.chain.slice(0, was.at) + call + o.chain.slice(was.end) : o.chain + call;
      o.chain_layout = [o.chain]; // on the line that makes it
    });
    return;
  }
  const all = placed(ids);
  const held = objects(ids).filter(ownsPosition);
  if (held.length) return toast(`${held.map((o) => o.name).join(', ')}: placed by what they are connected to, so they can’t be arranged`);
  const box = all.reduce<Box | null>((b, p) => (b ? [Math.min(b[0], p.box[0]), Math.min(b[1], p.box[1]), Math.max(b[2], p.box[2]), Math.max(b[3], p.box[3])] : p.box), null);
  const c: [number, number] = box ? [Math.round((box[0] + box[2]) * 10) / 20, Math.round((box[1] + box[3]) * 10) / 20] : [0, 0];
  group(ids, call, c[0] || c[1] ? c : null);
}

/** A member of a row, a column or a grid being dragged: where all of them were when it began. */
export interface Arranged { group: string; by: string; id: string; members: { id: string; name: string; box: Box }[]; scale: number }

export function arrangedIn(id: string): Arranged | undefined {
  const { doc } = getState();
  const o = doc.objects.find((x) => x.id === id);
  const g = o && arrangerOf(o, doc);
  const members = g && membersOf(g, doc);
  const boxes = members?.map((m) => ({ id: m.id, name: m.name, box: infoOf(m.id)?.box as Box }));
  return g && boxes?.every((m) => m.box) ? { group: g.id, by: g.name, id, members: boxes, scale: g.scale ?? 1 } : undefined;
}

const DIRECTIONS: Record<string, [0 | 1, 1 | -1]> = { RIGHT: [0, 1], LEFT: [0, -1], DOWN: [1, -1], UP: [1, 1] };

/**
 * Drag a member of `VGroup(a, b, c).arrange(RIGHT, buff=0.5)`: past another it takes its place in the list; along the
 * row without passing one, the gap changes. In a grid it changes places with the one it is dropped on. Says whether
 * anything changed.
 */
export function rearrange(d: SceneDoc, a: Arranged, by: [number, number]): boolean {
  const g = d.objects.find((o) => o.id === a.group);
  const call = g && (chainCalls(g.chain) ?? []).filter((c) => c.name === 'arrange' || c.name === 'arrange_in_grid').pop();
  const at = a.members.findIndex((m) => m.id === a.id);
  if (!g || !call || at < 0) return false;
  const middle = (b: Box, i: 0 | 1) => (b[i] + b[i + 2]) / 2;
  const box = a.members[at].box;
  const now: Box = [box[0] + by[0], box[1] + by[1], box[2] + by[0], box[3] + by[1]];
  const order = (names: string[]) => {
    if (names.every((n, i) => n === a.members[i].name)) return false;
    g.args['*'] = names.join(', ');
    return true;
  };
  const names = a.members.map((m) => m.name);
  if (call.name === 'arrange_in_grid') {
    const c = [middle(now, 0), middle(now, 1)];
    const over = a.members.findIndex((m, i) => i !== at && c[0] > m.box[0] && c[0] < m.box[2] && c[1] > m.box[1] && c[1] < m.box[3]);
    if (over < 0) return false;
    [names[at], names[over]] = [names[over], names[at]];
    return order(names);
  }
  const { pos, kw } = parseArgs(call.args);
  const args = { pos, kw: Object.fromEntries(kw) as Record<string, string | undefined> };
  const buffWas = evalNumber(args.pos[1] ?? args.kw.buff ?? '0.25');
  const [axis, sign] = DIRECTIONS[(args.pos[0] ?? args.kw.direction ?? 'RIGHT').trim()] ?? [0, 0];
  if (!sign) return false; // (arranged along a slant)
  const place = (b: Box) => middle(b, axis) * sign;
  const rest = a.members.filter((_, i) => i !== at);
  const to = rest.filter((m) => place(m.box) < place(now)).length;
  if (to !== at) return order([...rest.slice(0, to), a.members[at], ...rest.slice(to)].map((m) => m.name));
  // the gap to the one before it (the first: to the one after)
  const other = a.members[at ? at - 1 : 1]?.box;
  if (!other) return false;
  const low = (b: Box) => (sign > 0 ? b[axis] : -b[axis + 2]), high = (b: Box) => (sign > 0 ? b[axis + 2] : -b[axis]);
  const gap = Math.max(0, Math.round(((at ? low(now) - high(other) : low(other) - high(now)) / a.scale) * 20) / 20);
  const src = String(gap);
  if (args.pos.length > 1) args.pos[1] = src;
  else args.kw.buff = src;
  if (buffWas === gap) return false;
  const text = [...args.pos, ...Object.entries(args.kw).map(([k, v]) => `${k}=${v}`)].join(', ');
  const was = g.chain;
  g.chain = was.slice(0, call.argStart) + text + was.slice(call.argEnd);
  if (g.chain_layout) g.chain_layout = [g.chain];
  return true;
}

// ---------------------------------------------------------------------------- next to

export type Side = 'UP' | 'DOWN' | 'LEFT' | 'RIGHT';
const PLACES = new Set(['next_to', 'to_edge', 'to_corner', 'move_to', 'align_to', 'center', 'shift', 'set_x', 'set_y']);

/** `others`, each next to the one before, starting from `ids[0]`: `b = Circle().next_to(a, RIGHT)`. */
export function placeNext(ids: string[], side: Side) {
  const objs = objects(ids);
  const held = objs.slice(1).find(ownsPosition);
  if (held) return toast(`${held.name} is placed by what it is connected to`);
  let wrong = '';
  const edit = (d: SceneDoc) => {
    const index = (after?: string) => (after ? d.timeline.findIndex((s) => s.id === after) : -1);
    for (let i = 1; i < objs.length; i++) {
      const to = d.objects.find((o) => o.id === objs[i - 1].id)!, o = d.objects.find((x) => x.id === objs[i].id)!;
      const calls = chainCalls(o.chain);
      if (!calls) return void (wrong = `${o.name}’s methods are written as code`);
      o.chain = calls.filter((c) => !PLACES.has(c.name)).map((c) => o.chain.slice(c.at, c.end)).join('') + `.next_to(${to.name}, ${side})`;
      o.chain_layout = [o.chain]; // on the line that makes it
      o.pos = null;
      if (/^(Dot|SmallDot)$/.test(o.ctor)) delete o.args.point;
      if (wouldCycle(d, o.id, [to.id])) return void (wrong = `${to.name} is itself placed by ${o.name}`);
      if (index(to.after) > index(o.after)) {
        const used = d.timeline.slice(0, index(to.after) + 1).some((s) => stepTargets(s).includes(o.name));
        if (used) return void (wrong = `${o.name} is on screen before ${to.name} is made`);
        o.after = to.after;
      }
    }
    sortByDependencies(d);
  };
  edit(structuredClone(getState().doc));
  if (wrong) return toast(`That can’t be done: ${wrong}`);
  updateDoc(edit);
}

// ---------------------------------------------------------------------------- combining shapes

export type Combine = 'Union' | 'Difference' | 'Intersection' | 'Exclusion';
const CLOSED = new Set(['Circle', 'Square', 'Rectangle', 'RoundedRectangle', 'Triangle', 'Polygon', 'RegularPolygon', 'Star', 'Ellipse', 'Sector', 'Cutout',
  'Union', 'Difference', 'Intersection', 'Exclusion', 'VMobject', 'ArcPolygon', 'Dot', 'SurroundingRectangle', 'BackgroundRectangle', 'ScreenRectangle']);
export const combinable = (o: SceneObject) => CLOSED.has(o.ctor.trim());

/** One shape from several: it takes their place at the playhead, made from how they are by then. */
export function combine(ids: string[], how: Combine) {
  const objs = objects(ids);
  const color = readLook(objs[0], 'fill_color')?.src ?? readLook(objs[0], 'color')?.src;
  addShape({
    ctor: how, name: how.toLowerCase(), from: ids, late: true,
    args: { '*': objs.map((o) => o.name).join(', '), color: color && !/^[[(]/.test(color) ? color : 'BLUE', fill_opacity: readLook(objs[0], 'fill_opacity')?.src ?? '0.5' },
    intro: 'FadeIn', along: objs.filter((o) => infoOf(o.id)?.visible).map((o) => newAnim('FadeOut', o.name)),
  });
}
