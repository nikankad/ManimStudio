import { useState } from 'react';
import { useSignature, useStore } from '../store';
import { ends } from '../made';
import { useParts } from '../parts';
import { rootName } from '../timeline';
import { type Call, formatChain, NAME, parseArgs, parseChain } from '../pyparse';
import type { Args, Param } from '../types';
import { Field, ParamField } from './ParamField';
import { Tip, type TipContent } from './Tip';

// The settings of a call, as fields: a constructor's or an animation's arguments, and the methods called on an object.

export function ArgsEditor({ params, args, onChange, hideStar, flat, title = 'Arguments' }: { params: Param[]; args: Args; onChange: (k: string, v: string) => void; hideStar?: boolean; flat?: boolean; title?: string }) {
  const [more, setMore] = useState(false);
  const [newKey, setNewKey] = useState('');
  // Starters like Text("Hello") store the first positional argument under "*"; show it in that parameter's field.
  const alias = !params.some((p) => p.name === '*') && args['*'] !== undefined ? params.find((p) => p.pos === 0) : undefined;
  const two = ends(args, params); // Arrow(a, b): its start and end
  const keyOf = (p: Param) => (p === alias ? '*' : p.name);
  const shown = params.filter((p) => !(hideStar && (p.name === '*' || p === alias)));
  const primary = shown.filter((p) => !p.from || p.required || p.kind === 'rate_func' || args[keyOf(p)] !== undefined || (two && (p.name === 'start' || p.name === 'end')));
  const inherited = shown.filter((p) => !primary.includes(p));
  const known = new Set([...params.map(keyOf), ...(two ? ['*'] : [])]);
  const extra = Object.keys(args).filter((k) => !known.has(k) && !(hideStar && k === '*'));
  const field = (p: Param) => two && (p.name === 'start' || p.name === 'end') ? (
    <ParamField key={p.name} param={p} value={two[p.name] ?? ''} siblings={args} onChange={(v) => {
      const next = { ...two, [p.name]: v };
      if (next.start && next.end) return onChange('*', `${next.start}, ${next.end}`);
      onChange('*', next.start ?? '');
      if (next.end) onChange('end', next.end);
    }} />
  ) : <ParamField key={p.name} param={p} value={args[keyOf(p)] ?? ''} siblings={args} onChange={(v) => onChange(keyOf(p), v)} />;
  if (flat) return <>{shown.map(field)}</>; // just the fields (a search's results)
  return (
    <section>
      <h4>{title}</h4>
      {primary.map(field)}
      {extra.map((k) => (
        <ParamField key={k} param={{ name: k, label: k, kind: 'expr', default: '', required: false, annotation: '', from: '' }} value={args[k]} onChange={(v) => onChange(k, v)} onRemove={() => onChange(k, '')} />
      ))}
      {inherited.length > 0 && (
        <>
          <button className="ghost small" onClick={() => setMore(!more)}>
            {more ? '▾' : '▸'} {inherited.length} more ({[...new Set(inherited.map((p) => p.from))].join(', ')})
          </button>
          {more && inherited.map(field)}
        </>
      )}
      <div className="row">
        <input className="field mono" placeholder="other_kwarg" value={newKey} onChange={(e) => setNewKey(e.target.value)} />
        <button className="ghost" disabled={!/^\w+$/.test(newKey)} onClick={() => { onChange(newKey, 'None'); setNewKey(''); }}>+ kwarg</button>
      </div>
    </section>
  );
}

/** Class whose methods a chain on `name` calls: the object's constructor class, or a sensible base. */
export function useChainClass(name: string | undefined): string {
  const obj = useStore((s) => s.doc.objects.find((o) => o.name === name));
  // a part of one (axes.x_axis): what it is, found in the object itself
  const owner = useStore((s) => (obj || !name || NAME.test(name) ? undefined : s.doc.objects.find((o) => o.name === rootName(name))));
  const part = useParts(owner?.name ?? '', name);
  if (name === 'self.camera.frame') return 'ScreenRectangle';
  if (obj && /^[A-Za-z_]\w*$/.test(obj.ctor)) return obj.ctor;
  return part?.cls ?? 'VMobject';
}

/** Method chain as editable call cards, each with the method's real signature. */
export function ChainEditor({ chain, cls, onChange, title, placeholder, help }: { chain: string; cls: string; onChange: (v: string) => void; title: string; placeholder: string; help?: TipContent }) {
  const sig = useSignature(cls);
  const common = useStore((s) => s.catalog?.methods) ?? [];
  const [raw, setRaw] = useState(false);
  const calls = parseChain(chain);
  const methods = sig?.methods ?? common;
  const top = methods.filter((m) => common.includes(m));
  const rest = methods.filter((m) => !common.includes(m));
  const write = (next: Call[]) => onChange(formatChain(next));
  return (
    <section>
      <h4>
        {help ? <Tip tip={help}>{title}</Tip> : title}{' '}
        <select className="inline" aria-label="Add a method call" value="" onChange={(e) => e.target.value && write([...(calls ?? []), { name: e.target.value, args: '' }])} disabled={!calls}>
          <option value="">+ method</option>
          <optgroup label="Common">{top.map((m) => <option key={m}>{m}</option>)}</optgroup>
          <optgroup label={`All ${cls} methods`}>{rest.map((m) => <option key={m}>{m}</option>)}</optgroup>
        </select>
        <span className="spacer" />
        <button className={`raw-toggle ${raw || !calls ? 'on' : ''}`} disabled={!calls} title={calls ? 'Edit as Python' : 'This chain is custom Python'} onClick={() => setRaw(!raw)}>{'{}'}</button>
      </h4>
      {raw || !calls ? (
        <Field multiline className="mono" value={chain} placeholder={placeholder} onChange={onChange} />
      ) : (
        <>
          {calls.length === 0 && <p className="muted small">No methods. Add one from the list.</p>}
          {calls.map((c, i) => (
            <CallCard key={i} cls={cls} call={c} onChange={(nc) => write(calls.map((x, j) => (j === i ? nc : x)))}
              onRemove={() => write(calls.filter((_, j) => j !== i))}
              onUp={i > 0 ? () => write(calls.map((x, j) => (j === i - 1 ? calls[i] : j === i ? calls[i - 1] : x))) : undefined} />
          ))}
        </>
      )}
    </section>
  );
}

function CallCard({ cls, call, onChange, onRemove, onUp }: { cls: string; call: Call; onChange: (c: Call) => void; onRemove: () => void; onUp?: () => void }) {
  const sig = useSignature(`${cls}.${call.name}`);
  const [newKey, setNewKey] = useState('');
  const params = sig?.params ?? [];
  const { pos, kw } = parseArgs(call.args);
  // Map positional source onto parameters in order ("*" swallows the rest).
  const args: Args = {};
  const positional = params.filter((p) => !p.kwonly);
  let overflow = false;
  pos.forEach((src, i) => {
    const p = positional[Math.min(i, positional.length - 1)];
    if (!p || (p.name !== '*' && i >= positional.length)) overflow = true;
    else if (p.name === '*') args['*'] = args['*'] ? `${args['*']}, ${src}` : src;
    else args[p.name] = src;
  });
  for (const [k, v] of kw) args[k] = v;
  const write = (next: Args) => {
    const out: string[] = [];
    const star = params.findIndex((p) => p.name === '*');
    let i = 0;
    // Leading required (or pre-*args) parameters stay positional, the rest become keywords.
    for (; i < positional.length; i++) {
      const p = positional[i];
      if (p.name === '*') { if (next['*']) out.push(next['*']); i++; break; }
      const v = next[p.name];
      if (star > i && next['*']) { out.push(v || p.default || 'None'); continue; }
      if (!v || !p.required) break;
      out.push(v);
    }
    const done = new Set(positional.slice(0, i).map((p) => p.name));
    for (const [k, v] of Object.entries(next)) if (v && k !== '*' && !done.has(k)) out.push(`${k}=${v}`);
    onChange({ name: call.name, args: out.join(', ') });
  };
  const set = (k: string, v: string) => {
    const next = { ...args };
    if (v.trim()) next[k] = v;
    else delete next[k];
    write(next);
  };
  const known = new Set(params.map((p) => p.name));
  return (
    <div className="call-card">
      <div className="call-head">
        <span className="mono">.{call.name}</span>
        <span className="spacer" />
        {onUp && <button className="x-btn" title="Move up" onClick={onUp}>↑</button>}
        <button className="x-btn" title="Remove" onClick={onRemove}>×</button>
      </div>
      {sig?.doc && <p className="doc small">{sig.doc}</p>}
      {!sig || sig.unknown || overflow ? (
        <Field className="mono" value={call.args} placeholder="arguments" onChange={(v) => onChange({ name: call.name, args: v })} />
      ) : (
        <>
          {params.map((p) => <ParamField key={p.name} param={p} value={args[p.name] ?? ''} siblings={args} onChange={(v) => set(p.name, v)} />)}
          {Object.keys(args).filter((k) => !known.has(k)).map((k) => (
            <ParamField key={k} param={{ name: k, label: k, kind: 'expr', default: '', required: false, annotation: '', from: '' }} value={args[k]} onChange={(v) => set(k, v)} onRemove={() => set(k, '')} />
          ))}
          <div className="row">
            <input className="field mono" placeholder="other_kwarg" value={newKey} onChange={(e) => setNewKey(e.target.value)} />
            <button className="ghost small" disabled={!/^\w+$/.test(newKey)} onClick={() => { set(newKey, 'None'); setNewKey(''); }}>+ kwarg</button>
          </div>
        </>
      )}
    </div>
  );
}

/** Hover help for the clip settings that aren't manim arguments. */
