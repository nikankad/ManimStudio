// An object made in the middle of an expression: `VGroup(Square(), Dot(UP).set_color(RED))`. Read into its class,
// arguments and methods, so it can be configured like an object of its own; written back as the same kind of code.

import { closing, parseArgs, parseChain, splitTop } from './pyparse';
import type { Args, Param } from './types';

export interface Made { ctor: string; args: string; chain: string }

/** `Square(side_length=1).shift(UP)` → its parts; null when it isn't a call of one name, then methods. */
export function parseMade(src: string): Made | null {
  const s = src.trim();
  const m = s.match(/^([A-Za-z_]\w*)\s*\(/);
  if (!m) return null;
  const open = m[0].length - 1;
  const close = closing(s, open);
  if (close < 0) return null;
  const chain = s.slice(close + 1);
  if (chain.trim() && !parseChain(chain)?.length) return null;
  return { ctor: m[1], args: s.slice(open + 1, close).trim(), chain: chain.trim() };
}

export const formatMade = (m: Made) => `${m.ctor}(${m.args})${parseChain(m.chain)?.map((c) => `.${c.name}(${c.args})`).join('') ?? m.chain}`;

/** The parameters a constructor takes by position, in order (Line and its kin: start and end). */
function positional(params: Param[]): Param[] {
  const own = params.filter((p) => p.pos !== undefined).sort((a, b) => a.pos! - b.pos!);
  if (own.length || params.some((p) => p.name === '*')) return own;
  return ['start', 'end'].map((n) => params.find((p) => p.name === n)).filter((p): p is Param => !!p);
}

/** A constructor call's arguments by parameter name (`*`: any number by position); null when they don't fit. */
export function readArgs(src: string, params: Param[]): Args | null {
  const { pos, kw } = parseArgs(src);
  const out: Args = {};
  const order = positional(params);
  const star = params.some((p) => p.name === '*');
  pos.forEach((v, i) => {
    if (star && !order.length) out['*'] = out['*'] ? `${out['*']}, ${v}` : v;
    else if (i < order.length) out[order[i].name] = v;
    else if (star) out['*'] = out['*'] ? `${out['*']}, ${v}` : v;
    else out['?'] = v;
  });
  if (out['?'] !== undefined || pos.some((v) => v.startsWith('**'))) return null;
  for (const [k, v] of kw) out[k] = v;
  return out;
}

/** Arguments as code: the ones `before` gave by position stay so while none before them is gone, the rest are named. */
export function writeArgs(args: Args, before: string, params: Param[]): string {
  const rest = { ...args };
  const out: string[] = [];
  const count = parseArgs(before).pos.length;
  for (const p of positional(params)) {
    if (!rest[p.name]?.trim() || (out.length >= count && !rest['*'])) break;
    out.push(rest[p.name]);
    delete rest[p.name];
  }
  if (rest['*']) out.push(rest['*']);
  delete rest['*'];
  for (const [k, v] of Object.entries(rest)) if (v.trim()) out.push(`${k}=${v}`);
  return out.join(', ');
}

/** Line-like objects written `Arrow(a, b)`: the two ends are its start and end. */
export function ends(args: Args, params: Param[]): Args | null {
  if (args['*'] === undefined || params.some((p) => p.name === '*')) return null;
  const [start, end, ...more] = splitTop(args['*']);
  if (more.length || !params.some((p) => p.name === 'start') || !params.some((p) => p.name === 'end') || start?.startsWith('*')) return null;
  return { ...(start ? { start } : {}), ...(end ? { end } : {}) };
}

/** Shapes made in a loop, in a list: `*[Dot().shift(i * RIGHT) for i in range(5)]`. */
export interface Each { body: string; vars: string; over: string; open: string; close: string }

/** Where a word of Python stands by itself outside brackets and strings, from `from` on (-1: nowhere). */
function wordAt(src: string, word: string, from: number): number {
  for (let i = from; i < src.length; i++) {
    if (src[i] === '"' || src[i] === "'") {
      const q = src[i];
      for (i++; i < src.length && src[i] !== q; i++) if (src[i] === '\\') i++;
    } else if ('([{'.includes(src[i])) {
      const end = closing(src, i);
      if (end < 0) return -1;
      i = end;
    } else if (src.startsWith(word, i) && !/\w/.test(src[i - 1] ?? ' ') && !/\w/.test(src[i + word.length] ?? ' ')) return i;
  }
  return -1;
}

export function parseEach(src: string): Each | null {
  const m = src.trim().match(/^(\*?\s*[[(])([\s\S]*)([\])])$/);
  if (!m || closing(src.trim(), m[1].length - 1) !== src.trim().length - 1) return null;
  const inner = m[2];
  const loop = wordAt(inner, 'for', 0);
  const within = loop < 0 ? -1 : wordAt(inner, 'in', loop);
  if (loop <= 0 || within < 0 || wordAt(inner, 'for', within) >= 0) return null; // (a loop in a loop stays code)
  return { body: inner.slice(0, loop).trim(), vars: inner.slice(loop + 3, within).trim(), over: inner.slice(within + 2).trim(), open: m[1], close: m[3] };
}
export const formatEach = (e: Each) => `${e.open}${e.body} for ${e.vars} in ${e.over}${e.close}`;
