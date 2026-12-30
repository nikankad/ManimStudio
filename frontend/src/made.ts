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
