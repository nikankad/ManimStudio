// An object made in the middle of an expression: `VGroup(Square(), Dot(UP).set_color(RED))`. Read into its class,
// arguments and methods, so it can be configured like an object of its own; written back as the same kind of code.

import { closing, parseArgs, parseChain, parseDict, splitTop } from './pyparse';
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

/** Things made in a loop, in a list: `*[Dot().shift(i * RIGHT) for i in range(5)]`. One loop in another is two loops. */
export interface Loop { vars: string; over: string; when?: string }
export interface Each { body: string; loops: Loop[]; open: string; close: string }

/** Where a word of Python stands by itself outside brackets and strings, from `from` on (-1: nowhere). */
export function wordAt(src: string, word: string, from = 0): number {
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
  let at = wordAt(inner, 'for');
  if (at <= 0) return null;
  const body = inner.slice(0, at).trim();
  if (wordAt(body, 'async') >= 0) return null;
  const loops: Loop[] = [];
  while (at >= 0) {
    const within = wordAt(inner, 'in', at);
    if (within < 0) return null;
    const next = wordAt(inner, 'for', within);
    const rest = inner.slice(within + 2, next < 0 ? undefined : next);
    const cond = wordAt(rest, 'if');
    if (cond >= 0 && wordAt(rest, 'else', cond) >= 0) return null; // (… if … else …, over one of two lists)
    loops.push({ vars: inner.slice(at + 3, within).trim(), over: rest.slice(0, cond < 0 ? undefined : cond).trim(), ...(cond >= 0 ? { when: rest.slice(cond + 2).trim() } : {}) });
    at = next;
  }
  return { body, loops, open: m[1], close: m[3] };
}
export const formatEach = (e: Each) => `${e.open}${e.body}${e.loops.map((l) => ` for ${l.vars} in ${l.over}${l.when?.trim() ? ` if ${l.when.trim()}` : ''}`).join('')}${e.close}`;

/** What an expression is, as far as it can be shown in pieces. */
export type Value =
  | { kind: 'items'; open: string; close: string; items: string[] } // [a, b], (a, b), a, b
  | { kind: 'dict'; items: [string, string][]; call: boolean }
  | { kind: 'either'; cond: string; yes: string; no: string } // a if c else b
  | { kind: 'each' }
  | { kind: 'redraw'; head: string; body: string; tail: string } // always_redraw(lambda: x)
  | { kind: 'animate'; target: string; args: string | null; chain: string } // x.animate(…).shift(UP)
  | { kind: 'call'; made: Made }
  | { kind: 'code' };

export function readValue(src: string): Value {
  const s = src.trim();
  if (!s) return { kind: 'code' };
  if (parseEach(s)) return { kind: 'each' };
  const top = splitTop(s).filter(Boolean);
  if (top.length > 1 && !s.startsWith('lambda')) return { kind: 'items', open: '', close: '', items: top };
  const list = s.match(/^(\*?\s*[[(])[\s\S]*([\])])$/);
  if (list && closing(s, list[1].length - 1) === s.length - 1) {
    const inner = s.slice(list[1].length, -1);
    const items = splitTop(inner).filter(Boolean);
    if (list[2] === ']' || items.length > 1) return { kind: 'items', open: list[1], close: list[2], items };
    if (items.length === 1 && !/,\s*$/.test(inner)) return readValue(inner); // (x): x
  }
  const pairs = s[0] === '{' || s.startsWith('dict(') ? parseDict(s) : null;
  if (pairs?.length) return { kind: 'dict', items: pairs, call: s[0] !== '{' };
  const cond = wordAt(s, 'if');
  const other = cond > 0 ? wordAt(s, 'else', cond) : -1;
  if (other > 0 && !s.startsWith('lambda')) return { kind: 'either', yes: s.slice(0, cond).trim(), cond: s.slice(cond + 2, other).trim(), no: s.slice(other + 4).trim() };
  const redraw = s.match(/^always_redraw\(\s*lambda\s*:\s*/);
  if (redraw) {
    const end = closing(s, 'always_redraw'.length);
    if (end > 0) return { kind: 'redraw', head: 'always_redraw(lambda: ', body: s.slice(redraw[0].length, end).trim().replace(/,$/, ''), tail: s.slice(end) };
  }
  const anim = s.match(/^((?:self\.)?[A-Za-z_][\w.[\]"']*?)\.animate\b/);
  if (anim) {
    let rest = s.slice(anim[0].length);
    let args: string | null = null;
    if (rest[0] === '(') {
      const end = closing(rest, 0);
      if (end < 0) return { kind: 'code' };
      args = rest.slice(1, end).trim();
      rest = rest.slice(end + 1);
    }
    if (parseChain(rest)?.length) return { kind: 'animate', target: anim[1], args, chain: rest };
  }
  const made = parseMade(s);
  return made ? { kind: 'call', made } : { kind: 'code' };
}

/** A tuple of more than one (or a `*`) needs its brackets only where a comma would end it. */
export const formatItems = (v: { open: string; close: string }, items: string[]) =>
  `${v.open}${items.join(', ')}${v.close === ')' && items.length === 1 ? ',' : ''}${v.close}`;
