// How something is drawn (colour, fill, stroke, gloss, layer…), read from and written to its code. manim takes these
// as constructor arguments (`Circle(color=RED)`) or with methods (`.set_fill(BLUE, opacity=0.5)`), later ones winning;
// some classes take an argument and ignore it (Axes, Matrix…) or refuse it (Graph), so for those only the method
// works. Reading gives the setting that counts; writing changes that one, where it is, in the form it has.

import { chainCalls, spliceChain, splitWithSpans, type ChainCall } from './keyframes';
import type { Args } from './types';

/** What holds the code: an object (its arguments and methods), or an apply step (`axes.x_axis.set_color(RED)`: methods only). */
export interface Styled { args?: Args; chain?: string; chain_layout?: string[] }

export type LookKey =
  | 'color' | 'fill_color' | 'fill_opacity' | 'stroke_color' | 'stroke_width' | 'stroke_opacity' | 'opacity'
  | 'background_stroke_color' | 'background_stroke_width' | 'background_stroke_opacity' | 'sheen_factor' | 'sheen_direction' | 'z_index' | 'cap_style';

/** A method that sets it: the parameter, and whether the call must be the one for the outline behind (background=True). */
interface Way { method: string; param: string; background?: boolean }

const WAYS: Record<LookKey, Way[]> = {
  color: [{ method: 'set_color', param: 'color' }],
  fill_color: [{ method: 'set_fill', param: 'color' }, { method: 'set_style', param: 'fill_color' }],
  fill_opacity: [{ method: 'set_fill', param: 'opacity' }, { method: 'set_style', param: 'fill_opacity' }],
  stroke_color: [{ method: 'set_stroke', param: 'color' }, { method: 'set_style', param: 'stroke_color' }],
  stroke_width: [{ method: 'set_stroke', param: 'width' }, { method: 'set_style', param: 'stroke_width' }],
  stroke_opacity: [{ method: 'set_stroke', param: 'opacity' }, { method: 'set_style', param: 'stroke_opacity' }],
  opacity: [{ method: 'set_opacity', param: 'opacity' }],
  background_stroke_color: [{ method: 'set_stroke', param: 'color', background: true }, { method: 'set_background_stroke', param: 'color' }, { method: 'set_style', param: 'background_stroke_color' }],
  background_stroke_width: [{ method: 'set_stroke', param: 'width', background: true }, { method: 'set_background_stroke', param: 'width' }, { method: 'set_style', param: 'background_stroke_width' }],
  background_stroke_opacity: [{ method: 'set_stroke', param: 'opacity', background: true }, { method: 'set_background_stroke', param: 'opacity' }, { method: 'set_style', param: 'background_stroke_opacity' }],
  sheen_factor: [{ method: 'set_sheen', param: 'factor' }, { method: 'set_style', param: 'sheen_factor' }],
  sheen_direction: [{ method: 'set_sheen_direction', param: 'direction' }, { method: 'set_sheen', param: 'direction' }, { method: 'set_style', param: 'sheen_direction' }],
  z_index: [{ method: 'set_z_index', param: 'z_index_value' }],
  cap_style: [{ method: 'set_cap_style', param: 'cap_style' }],
};

/** The order each method takes its arguments in. */
const ORDER: Record<string, string[]> = {
  set_color: ['color', 'family'], set_fill: ['color', 'opacity', 'family'], set_stroke: ['color', 'width', 'opacity', 'background', 'family'],
  set_opacity: ['opacity', 'family'], set_sheen: ['factor', 'direction', 'family'], set_sheen_direction: ['direction', 'family'],
  set_z_index: ['z_index_value', 'family'], set_cap_style: ['cap_style'], set_background_stroke: [],
  set_style: ['fill_color', 'fill_opacity', 'stroke_color', 'stroke_width', 'stroke_opacity', 'background_stroke_color', 'background_stroke_width',
    'background_stroke_opacity', 'sheen_factor', 'sheen_direction', 'background_image', 'family'],
};

/** Other methods that also change it (what was set before them no longer counts). */
const RECOLOR = ['set_color_by_gradient', 'set_submobject_colors_by_gradient', 'set_colors_by_radial_gradient', 'set_submobject_colors_by_radial_gradient', 'match_color', 'match_style', 'become'];
const OVERRIDES: Partial<Record<LookKey, string[]>> = {
  color: RECOLOR,
  fill_color: ['set_color', ...RECOLOR], stroke_color: ['set_color', ...RECOLOR],
  fill_opacity: ['set_opacity', 'fade', 'match_style', 'become'], stroke_opacity: ['set_opacity', 'fade', 'match_style', 'become'],
  stroke_width: ['match_style', 'become'], opacity: ['fade', 'become'],
};

/** Settings no constructor argument reaches in every class (an argument misses the parts of a text, a group…): written with their method. */
const METHOD_ONLY = new Set<LookKey>(['opacity', 'background_stroke_color', 'background_stroke_width', 'background_stroke_opacity', 'sheen_factor', 'sheen_direction', 'z_index']);

type Given = Record<string, { src: string; start: number; end: number; keyword: boolean }>;

/** A call's arguments by parameter name, with where each value is in the call's arguments; null: more than is known here (`*args`…). */
function given(call: ChainCall): Given | null {
  const order = ORDER[call.name] ?? [];
  const out: Given = {};
  let i = 0;
  for (const p of splitWithSpans(call.args)) {
    const m = p.text.match(/^([A-Za-z_]\w*)\s*=(?!=)\s*/);
    if (m) out[m[1]] = { src: p.text.slice(m[0].length), start: p.start + m[0].length, end: p.start + p.text.length, keyword: true };
    else if (p.text.startsWith('*') || i >= order.length) return null;
    else out[order[i++]] = { src: p.text, start: p.start, end: p.start + p.text.length, keyword: false };
  }
  return out;
}

const matches = (call: ChainCall, way: Way, args: Given | null) =>
  call.name === way.method && !!args && (call.name !== 'set_stroke' || (args.background?.src === 'True') === !!way.background);

export interface Setting {
  src?: string; // its value as code; none: another method sets it in a way that has no single value
  by: 'arg' | 'method';
  method?: string; // by a method: which (`set_color` also sets the fill's and the stroke's colour)
  own?: { call: ChainCall; at: Given[string]; param: string }; // it is this argument of this call
}

/** The setting that counts for `key`, if the code sets it. */
export function readLook(h: Styled, key: LookKey): Setting | undefined {
  for (const call of [...(chainCalls(h.chain ?? '') ?? [])].reverse()) {
    const args = given(call);
    for (const way of WAYS[key]) {
      const at = matches(call, way, args) ? args![way.param] : undefined;
      if (at && at.src !== 'None') return { src: at.src, by: 'method', method: call.name, own: { call, at, param: way.param } };
    }
    if (OVERRIDES[key]?.includes(call.name)) {
      const direct = call.name === 'set_color' ? args?.color?.src : call.name === 'set_opacity' ? args?.opacity?.src : undefined;
      return { src: direct, by: 'method', method: call.name };
    }
  }
  const arg = h.args?.[key]?.trim();
  return arg ? { src: arg, by: 'arg' } : undefined;
}

/**
 * Set `key` to `value` (code; empty: no longer set). `byMethod`: the settings this class only takes with a method
 * (Signature.style_by_method); something without arguments (a part) always does.
 */
export function writeLook(h: Styled, key: LookKey, value: string, byMethod: readonly string[] = []): void {
  const v = value.trim();
  const now = readLook(h, key);
  if (now?.own) {
    const { call, at, param } = now.own;
    if (v) return spliceChain(h, call.argStart + at.start, call.argStart + at.end, v);
    return dropArgument(h, call, param);
  }
  if (!v) {
    if (h.args) delete h.args[key];
    return;
  }
  const gradient = key.endsWith('color') && /^[[(]/.test(v); // color=[RED, BLUE] draws only the first (and fails for a text)
  const method = !h.args || gradient || byMethod.includes(key) || (METHOD_ONLY.has(key) && now?.by !== 'arg');
  if (!method && now?.by !== 'method') {
    h.args![key] = v;
    return;
  }
  if (h.args) delete h.args[key]; // it did nothing (or made manim fail), or a method overrides it
  const way = WAYS[key][0];
  // the method is called last already: one more argument of that call
  const last = (chainCalls(h.chain ?? '') ?? []).pop();
  const args = last && given(last);
  if (last && args && matches(last, way, args) && args[way.param]?.src !== 'None') {
    return spliceChain(h, last.argEnd, last.argEnd, `${last.args.trim() ? ', ' : ''}${way.param}=${v}`);
  }
  const first = ORDER[way.method][0] === way.param ? v : `${way.param}=${v}`;
  const end = (h.chain ?? '').length;
  spliceChain(h, end, end, `.${way.method}(${first}${way.background ? ', background=True' : ''})`);
}

/** Take one argument out of a call (the ones after it by position get their names), and the call with it when nothing is left. */
function dropArgument(h: Styled, call: ChainCall, param: string) {
  const args = given(call)!;
  const rest = Object.entries(args).filter(([k, a]) => k !== param && a.src !== 'None');
  if (!rest.some(([k]) => k !== 'background' && k !== 'family') || (call.name === 'set_sheen' && param === 'factor')) return spliceChain(h, call.at, call.end, '');
  let named = false;
  const text = rest.map(([k, a]) => {
    named ||= a.keyword || ORDER[call.name].indexOf(k) > ORDER[call.name].indexOf(param);
    return named ? `${k}=${a.src}` : a.src;
  }).join(', ');
  spliceChain(h, call.argStart, call.argEnd, text);
}

/** Turning about the x or the y axis (3D), in degrees: `.rotate(30 * DEGREES, axis=RIGHT)`. */
export type Tilt = 'RIGHT' | 'UP';

function tiltCall(h: Styled, axis: Tilt) {
  const call = (chainCalls(h.chain ?? '') ?? []).filter((c) => c.name === 'rotate').reverse().find((c) => new RegExp(`(^|,)\\s*axis\\s*=\\s*${axis}\\s*$`).test(c.args));
  const at = call && splitWithSpans(call.args)[0];
  return call && at && !at.text.startsWith('axis') ? { call, at } : undefined;
}

/** The angle's code, when it is set. */
export const readTilt = (h: Styled, axis: Tilt): string | undefined => tiltCall(h, axis)?.at.text;

export function writeTilt(h: Styled, axis: Tilt, degrees: number): void {
  const now = tiltCall(h, axis);
  const d = Math.round(degrees * 1000) / 1000;
  if (now) return d ? spliceChain(h, now.call.argStart + now.at.start, now.call.argStart + now.at.start + now.at.text.length, `${d} * DEGREES`) : spliceChain(h, now.call.at, now.call.end, '');
  const end = (h.chain ?? '').length;
  if (d) spliceChain(h, end, end, `.rotate(${d} * DEGREES, axis=${axis})`);
}
