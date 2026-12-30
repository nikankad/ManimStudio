// The functions a scene is given to run every frame (updaters, what always_redraw draws): a lambda where it is used, or a
// `def` above it. Read as the methods they call or the value they return, and written back where they are.

import { closing, formatChain, parseChain, type Call } from './pyparse';
import type { SceneDoc } from './types';

export interface Fn {
  params: string[];
  /** What it does to its first parameter, one chain of methods for each statement (null: something else). */
  chains: Call[][] | null;
  /** What it returns, when that is all it does. */
  result: string | null;
  /** The code it is: a lambda (as it is used), or a def of the scene or of the file. */
  code: string;
  at: 'lambda' | { step: string } | 'file';
  /** Its code with other parameters, methods or result. */
  write: (next: { params?: string[]; chains?: Call[][]; result?: string }) => string;
}

const LAMBDA = /^lambda\b\s*([^:]*):\s*([\s\S]+)$/;

/** Statements of a body, each over the lines its brackets need. */
function statements(body: string): { from: number; to: number; text: string }[] | null {
  const out: { from: number; to: number; text: string }[] = [];
  let i = 0;
  while (i < body.length) {
    const nl = body.indexOf('\n', i);
    const eol = nl < 0 ? body.length : nl;
    const line = body.slice(i, eol);
    if (!line.trim() || /^\s*#/.test(line)) { i = eol + 1; continue; }
    const from = i + line.search(/\S/);
    let k = from;
    for (; k < body.length && body[k] !== '\n'; k++) {
      if (body[k] === '"' || body[k] === "'") {
        const q = body[k];
        for (k++; k < body.length && body[k] !== q; k++) if (body[k] === '\\') k++;
      } else if ('([{'.includes(body[k])) {
        const end = closing(body, k);
        if (end < 0) return null;
        k = end;
      } else if (body[k] === '#') break;
    }
    const text = body.slice(from, k).trimEnd();
    out.push({ from, to: from + text.length, text });
    const next = body.indexOf('\n', k);
    i = next < 0 ? body.length : next + 1;
  }
  return out;
}

const chainOf = (text: string, param: string): Call[] | null =>
  new RegExp(`^${param}\\s*\\.`).test(text) ? parseChain(text.slice(param.length).trim()) : null;

function readDef(src: string, name: string, at: Fn['at']): (Fn & { from: number; to: number }) | null {
  const head = new RegExp(`^def ${name}\\(([^()]*)\\)[^:\\n]*:[ \\t]*`, 'm').exec(src);
  if (!head) return null;
  const start = head.index + head[0].length;
  const rest = src.slice(start);
  const stop = rest.search(/\n(?=[^\s#])/);
  const body = (stop < 0 ? rest : rest.slice(0, stop)).trimEnd();
  const params = head[1].split(',').map((p) => p.trim()).filter(Boolean);
  const first = params[0]?.match(/^\w+/)?.[0] ?? '';
  let list = statements(body);
  if (list?.length && /^[rR]?("""|'''|"|')/.test(list[0].text)) list = list.slice(1); // its docstring
  if (list?.length && first && list[list.length - 1].text === `return ${first}`) list = list.slice(0, -1);
  const chains = first && list?.length ? list.map((s) => chainOf(s.text.replace(/^return\s+/, ''), first)) : [null];
  const all = chains.every((c) => c?.length) ? (chains as Call[][]) : null;
  const only = list?.length === 1 ? list[0].text.match(/^return\s+([\s\S]+)$/)?.[1] ?? null : null;
  return {
    params, chains: all, result: all ? null : only, code: src.slice(head.index, start) + body, at, from: head.index, to: start + body.length,
    write: (next) => {
      let out = body;
      const args = next.params ?? params;
      if (next.chains && list) {
        const lines = next.chains.map((c) => `${first}${formatChain(c)}`);
        const indent = body.slice(body.lastIndexOf('\n', list[0].from) + 1, list[0].from).match(/^\s*$/) ? body.slice(body.lastIndexOf('\n', list[0].from) + 1, list[0].from) : '    ';
        // (backwards, so the places of the ones before stay right; the ones taken out go with their line)
        for (let i = Math.max(lines.length, list.length) - 1; i >= 0; i--) {
          const was = list[i];
          if (!was) { const end = list[list.length - 1].to; out = `${out.slice(0, end)}\n${indent}${lines[i]}${out.slice(end)}`; continue; }
          const ret = /^return\s/.test(was.text) ? 'return ' : '';
          if (i < lines.length) out = out.slice(0, was.from) + ret + lines[i] + out.slice(was.to);
          else out = out.slice(0, Math.max(0, out.lastIndexOf('\n', was.from))) + out.slice(was.to);
        }
        if (!lines.length) out = `\n${indent}pass`;
      }
      if (next.result !== undefined && list) out = `${out.slice(0, list[0].from)}return ${next.result}${out.slice(list[0].to)}`;
      return `${head[0].replace(/\(([^()]*)\)/, () => `(${args.join(', ')})`)}${out}`;
    },
  };
}

export function readFunction(code: string, doc: SceneDoc): Fn | null {
  const src = code.trim();
  const m = src.match(LAMBDA);
  if (m) {
    const params = m[1].split(',').map((p) => p.trim()).filter(Boolean);
    const chain = params[0] ? chainOf(m[2].trim(), params[0]) : null;
    return {
      params, chains: chain?.length ? [chain] : null, result: chain?.length ? null : m[2].trim(), code: src, at: 'lambda',
      write: (n) => {
        const p = (n.params ?? params).join(', ');
        const body = n.chains ? `${params[0]}${formatChain(n.chains.flat())}` : n.result ?? m[2].trim();
        return `lambda${p ? ` ${p}` : ''}: ${body}`;
      },
    };
  }
  if (!/^\w+$/.test(src)) return null;
  for (const s of doc.timeline) {
    const fn = s.kind === 'code' && s.code ? readDef(s.code, src, { step: s.id }) : null;
    if (fn) return fn;
  }
  return doc.header ? readDef(doc.header, src, 'file') : null;
}

/** Put a def's new code where the old one was (a lambda is written by whoever uses it). */
export function writeDef(d: SceneDoc, name: string, fn: Fn, code: string) {
  const put = (src: string) => {
    const now = readDef(src, name, fn.at);
    return now ? src.slice(0, now.from) + code + src.slice(now.to) : src;
  };
  if (fn.at === 'file') d.header = put(d.header ?? '');
  else if (fn.at !== 'lambda') {
    const id = fn.at.step;
    const s = d.timeline.find((x) => x.id === id);
    if (s?.code) s.code = put(s.code);
  }
}
