import { useState } from 'react';
import { formatItems, formatMade, readArgs, readValue, writeArgs } from '../made';
import { formatChain, parseArgs, parseChain, splitTop } from '../pyparse';
import { useSignature, useStore } from '../store';
import type { Args } from '../types';
import { ArgsEditor, ChainEditor, useChainClass } from './Arguments';
import { EachCard, isMade, MadeCard } from './Nested';
import { Field } from './ParamField';

// Any value of the code, piece by piece: a list or dictionary of shapes, one of two shapes, shapes made in a loop, a
// shape redrawn every frame, an animation kept in a variable. What is made in it has the settings it has anywhere else.

interface Props {
  value: string;
  onChange: (v: string) => void;
  label?: string;
  /** What each item of a list is called (`a, b = …`). */
  names?: string[];
  /** Show a field for what can't be taken apart (false: the caller shows the code itself). */
  code?: boolean;
}

export function ValueEditor({ value, onChange, label = 'Value', names, code = true }: Props) {
  const v = readValue(value);
  switch (v.kind) {
    case 'items': {
      const write = (items: string[]) => onChange(formatItems(v, items));
      if (!code && v.items.every((x) => readValue(x).kind === 'code')) return null; // numbers, names: the code says it all
      return (
        <div className="value-items">
          {v.items.map((it, i) => (
            <div key={i} className="value-item">
              <div className="call-head">
                <span className="mono muted small">{names?.[i] ?? (v.open.includes('[') ? `[${i}]` : `${i + 1}`)}</span>
                <span className="spacer" />
                {i > 0 && !names && <button className="x-btn" title="Move up (earlier)" aria-label="Move up" onClick={() => write(v.items.map((x, k) => (k === i - 1 ? it : k === i ? v.items[i - 1] : x)))}>↑</button>}
                {!names && v.items.length > 1 && <button className="x-btn" title="Remove" aria-label={`Remove item ${i + 1}`} onClick={() => write(v.items.filter((_, k) => k !== i))}>×</button>}
              </div>
              <ValueEditor value={it} label={`${label}, item ${i + 1}`} onChange={(x) => x.trim() && write(v.items.map((y, k) => (k === i ? x : y)))} />
            </div>
          ))}
          {!names && <button className="ghost small" title="One more like the last" onClick={() => write([...v.items, v.items[v.items.length - 1]])}>+ another</button>}
        </div>
      );
    }
    case 'dict': {
      const write = (items: [string, string][]) => onChange(v.call ? `dict(${items.map(([k, x]) => `${k.slice(1, -1)}=${x}`).join(', ')})` : `{${items.map(([k, x]) => `${k}: ${x}`).join(', ')}}`);
      if (!code && v.items.every(([, x]) => readValue(x).kind === 'code')) return null;
      return (
        <div className="value-items">
          {v.items.map(([k, x], i) => (
            <div key={i} className="value-item">
              <div className="call-head">
                <Field className="mono num" value={k} ariaLabel={`Key ${i + 1}`} onChange={(n) => n.trim() && write(v.items.map((y, m) => (m === i ? [n.trim(), y[1]] : y)))} />
                <span className="spacer" />
                {v.items.length > 1 && <button className="x-btn" title="Remove" aria-label={`Remove ${k}`} onClick={() => write(v.items.filter((_, m) => m !== i))}>×</button>}
              </div>
              <ValueEditor value={x} label={k} onChange={(n) => n.trim() && write(v.items.map((y, m) => (m === i ? [y[0], n] : y)))} />
            </div>
          ))}
        </div>
      );
    }
    case 'either': {
      const write = (n: Partial<typeof v>) => { const x = { ...v, ...n }; onChange(`${x.yes} if ${x.cond} else ${x.no}`); };
      return (
        <div className="value-items">
          <div className="call-head"><span className="small">If</span><Field className="mono" value={v.cond} ariaLabel="Condition" onChange={(x) => x.trim() && write({ cond: x })} /></div>
          <div className="value-item"><ValueEditor value={v.yes} label={`${label}, when it is true`} onChange={(x) => x.trim() && write({ yes: x })} /></div>
          <div className="call-head"><span className="small">Otherwise</span></div>
          <div className="value-item"><ValueEditor value={v.no} label={`${label}, otherwise`} onChange={(x) => x.trim() && write({ no: x })} /></div>
        </div>
      );
    }
    case 'each':
      return <EachCard value={value.trim()} onChange={onChange} />;
    case 'redraw':
      return (
        <div className="value-items">
          <p className="muted small">Made again every frame, from what its settings name at that moment.</p>
          <ValueEditor value={v.body} label={label} onChange={(x) => x.trim() && onChange(`${v.head}${x}${v.tail}`)} />
        </div>
      );
    case 'animate':
      return <AnimateCard v={v} onChange={onChange} />;
    case 'call':
      return isMade(value) ? <MadeCard value={value.trim()} onChange={onChange} /> : <CallCard value={value} onChange={onChange} label={label} code={code} />;
    default:
      return code ? <Field multiline className="mono" value={value} onChange={onChange} ariaLabel={label} /> : null;
  }
}

/** `dot.animate(run_time=2).shift(UP)`: what moves, and the methods it glides through. */
function AnimateCard({ v, onChange }: { v: { target: string; args: string | null; chain: string }; onChange: (s: string) => void }) {
  const cls = useChainClass(v.target);
  const write = (n: Partial<typeof v>) => { const x = { ...v, ...n }; onChange(`${x.target}.animate${x.args ? `(${x.args})` : ''}${formatChain(parseChain(x.chain) ?? [])}`); };
  return (
    <div className="made-card" data-made="animate">
      <label className="param"><span className="pname">Animates</span><Field className="mono" value={v.target} list="me-targets" ariaLabel="Object" onChange={(x) => x.trim() && write({ target: x.trim() })} /></label>
      <label className="param"><span className="pname">Options</span><Field className="mono" value={v.args ?? ''} placeholder="run_time=2" ariaLabel="Options" onChange={(x) => write({ args: x.trim() || null })} /></label>
      <ChainEditor title="Methods" cls={cls} chain={v.chain} placeholder=".shift(UP)" onChange={(x) => parseChain(x)?.length && write({ chain: x })} />
    </div>
  );
}

/** A call of an animation (its target, then its options) or of a function that can be looked up. */
function CallCard({ value, onChange, label, code }: { value: string; onChange: (v: string) => void; label: string; code: boolean }) {
  const [open, setOpen] = useState(true);
  const v = readValue(value);
  const made = v.kind === 'call' ? v.made : null;
  const sig = useSignature(made?.ctor ?? '');
  const known = useStore((s) => !!s.catalog?.animations.some((a) => a.name === made?.ctor));
  if (made && known && !sig) return <p className="muted small">…</p>;
  if (!made || !sig || sig.unknown || (!known && !sig.animation)) return code ? <Field multiline className="mono" value={value} onChange={onChange} ariaLabel={label} /> : null;
  const { pos } = parseArgs(made.args);
  const many = sig.target && sig.target.kind !== 'mobject'; // FadeIn(a, b), LaggedStart(one, two)
  const targets = many ? pos : pos.slice(0, sig.target ? 1 : 0);
  const rest = splitTop(made.args).filter(Boolean).slice(targets.length).join(', ');
  const args = readArgs(rest, sig.params);
  if (!args) return <Field multiline className="mono" value={value} onChange={onChange} ariaLabel={label} />;
  const write = (t: string[], a: Args) => onChange(formatMade({ ...made, args: [...t, writeArgs(a, rest, sig.params)].filter(Boolean).join(', ') }));
  return (
    <div className="made-card" data-made={made.ctor}>
      <div className="call-head">
        <button className="ghost made-open" aria-expanded={open} title={value} onClick={() => setOpen(!open)}><span>{open ? '▾' : '▸'}</span> <b className="mono">{made.ctor}</b></button>
      </div>
      {open && (
        <>
          {targets.map((t, i) => <ValueEditor key={i} value={t} label={`What it animates${targets.length > 1 ? `, ${i + 1}` : ''}`} onChange={(x) => write(x.trim() ? targets.map((y, k) => (k === i ? x : y)) : targets.filter((_, k) => k !== i), args)} />)}
          <ArgsEditor params={sig.params} args={args} onChange={(k, x) => { const next = { ...args }; if (x.trim()) next[k] = x; else delete next[k]; write(targets, next); }} />
        </>
      )}
    </div>
  );
}
