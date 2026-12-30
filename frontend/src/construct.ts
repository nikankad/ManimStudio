// Constructions on the editor side: classification, dependencies and copying.
// Mirrors mathengine/construct.py, which validates and compiles them.

import { renameIdentifiers, splitTop } from './pyparse';
import type { Link, SceneDoc, SceneObject } from './types';

export type GeoType =
  | 'point' | 'line' | 'circle' | 'polygon' | 'graph' | 'axes' | 'numberline' | 'equation' | 'text' | 'param'
  | 'angle' | 'area' | 'riemann' | 'annotation' | 'other';

const POINT = new Set(['Dot', 'SmallDot', 'AnnotationDot', 'LabeledDot', 'Dot3D']);
const LINE = new Set(['Line', 'DashedLine', 'Arrow', 'DoubleArrow', 'Vector', 'TangentLine']);
const POLYGON = new Set(['Polygon', 'Triangle', 'Square', 'Rectangle', 'RegularPolygon', 'RoundedRectangle', 'Polygram']);
const AXES = new Set(['Axes', 'NumberPlane', 'ComplexPlane']);
const EQUATION = new Set(['MathTex', 'Tex', 'SingleStringMathTex']);
const TEXT = new Set(['Text', 'MarkupText', 'DecimalNumber', 'Integer', 'Paragraph']);

export const FOLLOW_KINDS = new Set<Link['kind']>(['attach', 'midpoint', 'on_graph', 'on_circle', 'coords', 'measure', 'intersection', 'projection']);
/** Kinds whose object is an ordinary one while uncoupled; the others are built once from their sources (construct.STANDALONE_KINDS). */
export const STANDALONE_KINDS = new Set<Link['kind']>([...FOLLOW_KINDS, 'segment', 'circle2', 'polygon', 'perpendicular', 'parallel', 'tangent', 'secant']);
const KIND_TYPE: Partial<Record<Link['kind'], GeoType>> = {
  midpoint: 'point', on_graph: 'point', on_circle: 'point', coords: 'point', intersection: 'point', projection: 'point',
  segment: 'line', tangent: 'line', secant: 'line', perpendicular: 'line', parallel: 'line',
  circle2: 'circle', polygon: 'polygon', angle: 'angle', graph: 'graph', area: 'area', riemann: 'riemann', brace: 'annotation',
  highlight: 'annotation',
};

/** Names generated code defines itself (construct.RESERVED_NAMES). */
export const RESERVED_NAMES = new Set(['Constraints', 'Geometry', 'TransformTerms', 'TimedAnimations', 'TransformMatchingAbstractBase', 'np', 'self', 'constraints']);

const factory = (ctor: string) => ctor.match(/^([A-Za-z_]\w*)\.(\w+)$/);

export function geoType(o: SceneObject | undefined, doc: SceneDoc): GeoType {
  if (!o) return 'other';
  const k = o.link?.kind;
  if (k && KIND_TYPE[k]) return KIND_TYPE[k]!;
  const c = o.ctor.trim();
  if (POINT.has(c)) return 'point';
  if (LINE.has(c)) return 'line';
  if (c === 'Circle') return 'circle';
  if (POLYGON.has(c)) return 'polygon';
  if (AXES.has(c)) return 'axes';
  if (c === 'NumberLine') return 'numberline';
  if (EQUATION.has(c)) return 'equation';
  if (TEXT.has(c)) return 'text';
  if (c === 'ValueTracker') return 'param';
  if (c === 'Angle') return 'angle';
  const f = factory(c);
  if (f && (f[2] === 'plot' || f[2] === 'get_graph')) {
    const owner = doc.objects.find((x) => x.name === f[1]);
    if (owner && geoType(owner, doc) === 'axes') return 'graph';
  }
  return 'other';
}

/** Axes object a graph is plotted on. */
export function graphAxes(g: SceneObject, doc: SceneDoc): SceneObject | undefined {
  if (g.link?.kind === 'graph') return doc.objects.find((o) => o.id === (g.link as { axes: string }).axes);
  const f = factory(g.ctor.trim());
  return f ? doc.objects.find((o) => o.name === f[1]) : undefined;
}

/** Link fields that hold object ids. */
const SOURCE_KEYS = ['to', 'a', 'b', 'graph', 'circle', 'axes', 'of', 'l1', 'l2', 'target', 'bounded', 'line', 'through', 'point', 'onto'];

/** Object ids a link refers to. */
export function linkSources(link: Link | undefined): string[] {
  if (!link) return [];
  const l = link as Record<string, unknown>;
  const out: string[] = [];
  for (const k of SOURCE_KEYS) if (typeof l[k] === 'string' && l[k]) out.push(l[k] as string);
  if (link.kind === 'polygon') out.push(...link.points);
  return out;
}

/** Math-expression fields of a link (they may name parameters). */
export const EXPR_FIELDS: Partial<Record<Link['kind'], string[]>> = {
  on_graph: ['x'], on_circle: ['angle'], coords: ['x', 'y'], measure: ['expr'], tangent: ['x', 'length'], secant: ['x', 'dx', 'length'],
  area: ['a', 'b'], riemann: ['a', 'b', 'dx'], angle: ['radius'], graph: ['expr'], perpendicular: ['length'], parallel: ['length'],
};

const words = (s: string) => s.match(/[A-Za-z_]\w*/g) ?? [];

/** Parameter names (ValueTracker objects) a link's expressions read. */
export function linkParams(link: Link | undefined, doc: SceneDoc): string[] {
  if (!link) return [];
  const trackers = new Set(doc.objects.filter((o) => o.ctor === 'ValueTracker').map((o) => o.name));
  const out = new Set<string>();
  for (const f of EXPR_FIELDS[link.kind] ?? []) {
    const v = (link as Record<string, unknown>)[f];
    if (typeof v === 'string') for (const w of words(v)) if (trackers.has(w)) out.add(w);
  }
  return [...out];
}

/** Classes that only hold other objects: without one of them they are still a group of the rest. */
const HOLDS = new Set(['VGroup', 'Group']);
const TEXTS = /[rRbBuU]?("""[\s\S]*?"""|'''[\s\S]*?'''|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')/g;
const wordsIn = new Map<string, Set<string>>(); // code already read (asked for on every object, on every change)

/** The other objects an object's own code names: `VGroup(a, b)`, `.next_to(a)`. */
function namedBy(o: SceneObject, doc: SceneDoc): SceneObject[] {
  const code = `${Object.values(o.args).join(' ')} ${o.chain}`;
  if (!/[A-Za-z_]/.test(code)) return [];
  let used = wordsIn.get(code);
  if (!used) {
    if (wordsIn.size > 2000) wordsIn.clear();
    used = new Set(words(code.replace(TEXTS, '')));
    wordsIn.set(code, used);
  }
  return doc.objects.filter((x) => x !== o && used.has(x.name) && x.name !== o.name);
}

/** The members of a group written as a plain list of names; null for anything else. */
export function membersOf(o: SceneObject, doc: SceneDoc): SceneObject[] | null {
  if (!HOLDS.has(o.ctor.trim()) || !o.args['*']) return null;
  const out = splitTop(o.args['*']).filter(Boolean).map((n) => doc.objects.find((x) => x.name === n));
  return out.length && out.every(Boolean) ? (out as SceneObject[]) : null;
}

/** The group that arranges an object (in a row, a grid…): moving the object itself changes nothing. */
export const arrangerOf = (o: SceneObject, doc: SceneDoc): SceneObject | undefined =>
  doc.objects.find((g) => /\.arrange(_in_grid)?\s*\(/.test(g.chain) && membersOf(g, doc)?.includes(o));

/** Take objects out of the groups that hold them (one left with nothing keeps its list, and goes with them). */
export function leaveGroups(doc: SceneDoc, ids: Set<string>): void {
  const names = new Set(doc.objects.filter((o) => ids.has(o.id)).map((o) => o.name));
  for (const o of doc.objects) {
    if (ids.has(o.id) || !HOLDS.has(o.ctor.trim()) || !o.args['*']) continue;
    const items = splitTop(o.args['*']).filter(Boolean);
    const rest = items.filter((x) => !names.has(x));
    if (rest.length && rest.length < items.length) o.args['*'] = rest.join(', ');
  }
}

/** What can't be made any more without `ids`: what is built from them, or names them in its code. */
export function brokenBy(doc: SceneDoc, ids: string[]): SceneObject[] {
  const d = { ...doc, objects: doc.objects.map((o) => ({ ...o, args: { ...o.args } })) };
  leaveGroups(d, new Set(ids));
  return dependentsOf(d, ids, false);
}

/**
 * Everything an object structurally depends on: link sources, parameters, the owner of a factory constructor (axes in axes.plot)
 * and the objects its own code names.
 * `paused: false` leaves out the sources of uncoupled objects that stand alone (they don't need them).
 */
export function objectDeps(o: SceneObject, doc: SceneDoc, paused = true): string[] {
  const link = paused || !standsAlone(o) ? o.link : undefined;
  const ids = new Set(linkSources(link));
  for (const p of linkParams(link, doc)) {
    const t = doc.objects.find((x) => x.name === p);
    if (t) ids.add(t.id);
  }
  const f = factory(o.ctor.trim());
  if (f) {
    const owner = doc.objects.find((x) => x.name === f[1]);
    if (owner) ids.add(owner.id);
  }
  for (const x of namedBy(o, doc)) ids.add(x.id);
  ids.delete(o.id);
  return [...ids];
}

/** Objects that (transitively) depend on any of `ids` (`paused: false`: not through uncoupled objects that stand alone). */
export function dependentsOf(doc: SceneDoc, ids: Iterable<string>, paused = true): SceneObject[] {
  const hit = new Set(ids);
  const out: SceneObject[] = [];
  let grew = true;
  while (grew) {
    grew = false;
    for (const o of doc.objects) {
      if (hit.has(o.id)) continue;
      if (objectDeps(o, doc, paused).some((d) => hit.has(d))) {
        hit.add(o.id);
        out.push(o);
        grew = true;
      }
    }
  }
  return out;
}

/** Would making `id` depend on `sources` create a cycle? */
export function wouldCycle(doc: SceneDoc, id: string, sources: string[]): boolean {
  if (sources.includes(id)) return true;
  const deps = new Set(dependentsOf(doc, [id]).map((o) => o.id));
  return sources.some((s) => deps.has(s));
}

/**
 * Order objects so each comes after what it depends on, moving as little as possible
 * (document order is construction order). Cycles are left in place for the backend to report.
 */
export function sortByDependencies(doc: SceneDoc): void {
  const idx = new Map(doc.objects.map((o, i) => [o.id, i]));
  const deps = new Map(doc.objects.map((o) => [o.id, objectDeps(o, doc).filter((d) => idx.has(d))]));
  const done = new Set<string>();
  const out: SceneObject[] = [];
  const pending = [...doc.objects];
  while (pending.length) {
    const i = pending.findIndex((o) => deps.get(o.id)!.every((d) => done.has(d)));
    const pick = pending.splice(i < 0 ? 0 : i, 1)[0]; // i < 0: a cycle; keep going in document order
    done.add(pick.id);
    out.push(pick);
  }
  doc.objects = out;
}

/** A text template with `fn` applied to the math in each {…} (not to the words around them, nor to {{ and }}). */
export function mapPlaceholders(template: string, fn: (math: string) => string): string {
  return template.replace(/\{\{|\}\}|\{([^{}]*)\}/g, (m, inner?: string) => (inner === undefined ? m : `{${fn(inner)}}`));
}

/** The math in each {…} of a text template, with its decimals (`{t:2}`: "t", 2). */
export function placeholders(template: string): { math: string; digits?: number }[] {
  const out: { math: string; digits?: number }[] = [];
  mapPlaceholders(template, (inner) => {
    const m = /^([\s\S]*?)(?::\s*(\d+))?\s*$/.exec(inner)!;
    out.push({ math: m[1], digits: m[2] === undefined ? undefined : +m[2] });
    return inner;
  });
  return out;
}

/** Rename references to objects in Python fields and link expressions (never inside string literals). */
export function renameRefs(o: SceneObject, names: Map<string, string>): void {
  if (!names.size) return;
  const rep = (s: string) => renameIdentifiers(s, names);
  o.ctor = rep(o.ctor);
  o.chain = rep(o.chain);
  if (o.chain_layout) o.chain_layout = o.chain_layout.map(rep);
  for (const k in o.args) o.args[k] = rep(o.args[k]);
  if (o.link) {
    const l = o.link as Record<string, unknown>;
    for (const f of EXPR_FIELDS[o.link.kind] ?? []) if (typeof l[f] === 'string') l[f] = rep(l[f] as string);
    if (o.link.kind === 'text') o.link.template = mapPlaceholders(o.link.template, rep);
  }
}

/** Point a copied object's link at copied sources (`ids`); sources outside the copy stay shared. */
export function remapLink(o: SceneObject, ids: Map<string, string>): void {
  if (!o.link) return;
  const l = o.link as Record<string, unknown>;
  for (const k of SOURCE_KEYS)
    if (typeof l[k] === 'string' && ids.has(l[k] as string)) l[k] = ids.get(l[k] as string);
  if (o.link.kind === 'polygon') o.link.points = o.link.points.map((p) => ids.get(p) ?? p);
}

/** The relationship is in effect (not uncoupled, not frozen). */
export const isCoupled = (o: SceneObject) => !!o.link && !o.link.off && !o.link.frozen;
/** Uncoupled and an ordinary object meanwhile: edited like any other. */
export const standsAlone = (o: SceneObject) => !!o.link?.off && STANDALONE_KINDS.has(o.link.kind);
export type LinkState = 'coupled' | 'uncoupled' | 'frozen';
export const linkState = (o: SceneObject): LinkState | null => (!o.link ? null : o.link.off ? 'uncoupled' : o.link.frozen ? 'frozen' : 'coupled');
export const isFollow = (o: SceneObject) => isCoupled(o) && FOLLOW_KINDS.has(o.link!.kind);
export const isRedraw = (o: SceneObject) => isCoupled(o) && !FOLLOW_KINDS.has(o.link!.kind) && o.link!.kind !== 'text'; // a text with values is placed and styled like any other
/** Whether the construction decides where the object is (a value label without an anchor keeps its own position). */
export const ownsPosition = (o: SceneObject) => isRedraw(o) || (isFollow(o) && !(o.link!.kind === 'measure' && !o.link!.of));

/** Human-readable description of a link. */
export function describeLink(o: SceneObject, doc: SceneDoc): string {
  const l = o.link;
  if (!l) return '';
  const n = (id?: string) => doc.objects.find((x) => x.id === id)?.name ?? '(missing)';
  switch (l.kind) {
    case 'attach': return `attached to ${n(l.to)}${l.parts?.length ? ` (${l.parts.length} term${l.parts.length > 1 ? 's' : ''})` : ''}`;
    case 'midpoint': return l.b ? `midpoint of ${n(l.a)} and ${n(l.b)}` : `midpoint of ${n(l.a)}`;
    case 'on_graph': return `on ${n(l.graph)} at x = ${l.x}`;
    case 'on_circle': return `on ${n(l.circle)} at angle ${l.angle}`;
    case 'coords': return `at (${l.x}, ${l.y}) on ${n(l.axes)}`;
    case 'intersection': return `${ordinal(l.which ?? 0)}where ${axisName(doc, l.a, l.axis)} meets ${axisName(doc, l.b, l.axis)}`;
    case 'projection': return `foot of the perpendicular from ${n(l.point)} to ${axisName(doc, l.onto, l.axis)}`;
    case 'measure': return l.what === 'value' ? `shows ${l.expr}` : `${l.what} of ${n(l.of)}`;
    case 'segment': return `${l.mode === 'boundary' ? 'connects' : 'from'} ${n(l.a)} ${l.mode === 'boundary' ? 'and' : 'to'} ${n(l.b)}`;
    case 'circle2': return l.mode === 'diameter' ? `circle with diameter ${n(l.a)}–${n(l.b)}` : `circle centered at ${n(l.a)} through ${n(l.b)}`;
    case 'perpendicular': return l.mode === 'foot' ? `from ${n(l.through)} perpendicular to ${axisName(doc, l.line, l.axis)}` : `perpendicular to ${axisName(doc, l.line, l.axis)} through ${n(l.through)}`;
    case 'parallel': return `parallel to ${axisName(doc, l.line, l.axis)} through ${n(l.through)}`;
    case 'polygon': return `polygon through ${l.points.map(n).join(', ')}`;
    case 'angle': return `angle between ${n(l.l1)} and ${n(l.l2)}`;
    case 'graph': return `${l.expr} on ${n(l.axes)}`;
    case 'tangent': return `tangent to ${n(l.graph)} at x = ${l.x}`;
    case 'secant': return `secant of ${n(l.graph)} from x = ${l.x} to x + ${l.dx}`;
    case 'area': return `area under ${n(l.graph)} from ${l.a} to ${l.b}`;
    case 'riemann': return `Riemann rectangles under ${n(l.graph)} from ${l.a} to ${l.b}`;
    case 'brace': return `brace on ${n(l.target)}`;
    case 'highlight': return `highlight on ${n(l.target)}`;
    case 'text': return `shows “${l.template}”`;
  }
}

const ordinal = (i: number) => (i ? `intersection ${i + 1}: ` : '');

/** An axes source reads as its x- or y-axis. */
function axisName(doc: SceneDoc, id: string, axis: 'x' | 'y' | undefined): string {
  const n = doc.objects.find((x) => x.id === id)?.name ?? '(missing)';
  const o = doc.objects.find((x) => x.id === id);
  return o && geoType(o, doc) === 'axes' ? `the ${axis ?? 'x'}-axis of ${n}` : n;
}

/** Plain number or null (drags only edit literals or a single parameter). */
export function literal(src: string | undefined): number | null {
  if (src === undefined) return null;
  const s = src.trim();
  return /^-?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i.test(s) ? parseFloat(s) : null;
}

/** The parameter an expression is exactly (e.g. "t"), if it's a ValueTracker. */
export function soleParam(src: string | undefined, doc: SceneDoc): SceneObject | undefined {
  const s = (src ?? '').trim();
  return /^[A-Za-z_]\w*$/.test(s) ? doc.objects.find((o) => o.name === s && o.ctor === 'ValueTracker') : undefined;
}

const MEET_TYPES: GeoType[] = ['line', 'circle', 'graph', 'axes', 'numberline'];
const STRAIGHT_TYPES: GeoType[] = ['line', 'axes', 'numberline'];

/** Source fields of each link kind: [field, label, accepted types (null = any), required]. Mirrors construct.SOURCES. */
export const SOURCE_FIELDS: Record<Link['kind'], [string, string, GeoType[] | null, boolean][]> = {
  attach: [['to', 'attached to', null, true]],
  midpoint: [['a', 'of', ['point', 'line'], true], ['b', 'and', ['point'], false]],
  on_graph: [['graph', 'graph', ['graph'], true]],
  on_circle: [['circle', 'circle', ['circle'], true]],
  coords: [['axes', 'axes', ['axes', 'numberline'], true]],
  intersection: [['a', 'of', MEET_TYPES, true], ['b', 'and', MEET_TYPES, true]],
  projection: [['point', 'from', null, true], ['onto', 'onto', STRAIGHT_TYPES, true]],
  measure: [['of', 'of', null, false]],
  segment: [['a', 'from', null, true], ['b', 'to', null, true]],
  circle2: [['a', 'center / end', null, true], ['b', 'through / end', null, true]],
  perpendicular: [['line', 'to', STRAIGHT_TYPES, true], ['through', 'through', null, true]],
  parallel: [['line', 'to', STRAIGHT_TYPES, true], ['through', 'through', null, true]],
  polygon: [],
  angle: [['l1', 'line 1', ['line'], true], ['l2', 'line 2', ['line'], true]],
  graph: [['axes', 'axes', ['axes'], true]],
  tangent: [['graph', 'graph', ['graph'], true]],
  secant: [['graph', 'graph', ['graph'], true]],
  area: [['graph', 'graph', ['graph'], true], ['bounded', 'down to graph', ['graph'], false]],
  riemann: [['graph', 'graph', ['graph'], true], ['bounded', 'down to graph', ['graph'], false]],
  brace: [['target', 'on', null, true]],
  highlight: [['target', 'on', null, true]],
  text: [],
};

export const EXPR_LABELS: Record<string, string> = {
  x: 'x', y: 'y', angle: 'angle (rad)', expr: 'value', length: 'length', dx: 'dx', a: 'from x', b: 'to x', radius: 'radius',
};

/** Constructor arguments a link supplies itself (hidden from the argument editor). */
export const CONTROLLED_ARGS: Partial<Record<Link['kind'], string[]>> = {
  segment: ['start', 'end', '*'], circle2: ['radius', 'arc_center'], polygon: ['*'], angle: ['line1', 'line2', 'radius', 'other_angle', 'quadrant'],
  graph: ['function', 'x_range', 'discontinuities', 'dt'], tangent: ['start', 'end', '*'], secant: ['start', 'end', '*'],
  area: ['graph', 'x_range', 'bounded_graph'], riemann: ['graph', 'x_range', 'dx', 'input_sample_type', 'bounded_graph'],
  brace: ['mobject', 'direction'], highlight: ['mobject', '*'], perpendicular: ['start', 'end', '*'], parallel: ['start', 'end', '*'],
  text: ['*'],
};
