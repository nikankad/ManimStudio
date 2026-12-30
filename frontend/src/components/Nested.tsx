import { createContext, useContext, useState } from 'react';
import { formatEach, formatMade, parseEach, parseMade, readArgs, writeArgs, type Made } from '../made';
import { parseList, splitTop } from '../pyparse';
import { asOneEdit, getState, uid, uniqueName, updateDoc, useSignature, useStore } from '../store';
import type { Args } from '../types';
import { ArgsEditor, ChainEditor } from './Arguments';
import { ValueEditor } from './Value';
import { DeadArguments, LOOK_KEYS, LookSection, lookOf } from './Look';
import { Field, ScrubNumber } from './ParamField';

// Shapes made inside another's arguments, `VGroup(Square(), Dot(UP))`: each a card with the same settings as an
// object of its own.

/** The object whose settings are being shown: a shape can be taken out of it, into an object of its own. */
export const Owner = createContext<string | null>(null);

const COMMON = ['Dot', 'Circle', 'Square', 'Rectangle', 'Triangle', 'Line', 'Arrow', 'Text', 'MathTex', 'VGroup'];

/** Whether `src` makes an object this editor knows (a class of manim's or of the project). */
export function isMade(src: string): boolean {
  const m = parseMade(src);
  return !!m && !!getState().catalog?.mobjects.some((e) => e.name === m.ctor);
}

/** Whether a list of objects can be edited item by item: objects, shapes, and shapes made in a loop. */
export const listable = (items: string[] | null) => !!items && items.every((x) => !!parseEach(x) || (!x.startsWith('*') && !/\sfor\s[\s\S]*\sin\s/.test(x)));

/** The code of a new `ctor`, with what it can't do without. */
function fresh(ctor: string): string {
  const entry = getState().catalog?.mobjects.find((m) => m.name === ctor);
  const args = Object.entries(entry?.starter ?? {}).filter(([, v]) => v !== '@target');
  return `${ctor}(${args.map(([k, v]) => (k === '*' ? v : `${k}=${v}`)).join(', ')})`;
}

export function AddShape({ onAdd, label = '+ shape', loops }: { onAdd: (src: string) => void; label?: string; loops?: boolean }) {
  const all = useStore((s) => s.catalog?.mobjects) ?? [];
  return (
    <select className="inline" aria-label="Make a new shape here" value="" onChange={(e) => e.target.value && onAdd(e.target.value === '*' ? '*[Dot().shift(i * RIGHT) for i in range(5)]' : fresh(e.target.value))}>
      <option value="">{label}</option>
      {loops && <option value="*">Several, in a loop…</option>}
      <optgroup label="Common">{COMMON.map((c) => <option key={c}>{c}</option>)}</optgroup>
      <optgroup label="All">{all.filter((m) => !COMMON.includes(m.name)).map((m) => <option key={m.name}>{m.name}</option>)}</optgroup>
    </select>
  );
}

/** Give a shape made in an object's arguments a name of its own; `use` puts the name where it was. */
function takeOut(owner: string, made: Made, args: Args, use: (name: string) => void) {
  asOneEdit(() => {
    let name = '';
    updateDoc((d) => {
      const at = d.objects.findIndex((o) => o.id === owner);
      if (at < 0) return;
      name = uniqueName(d, made.ctor.replace(/([a-z\d])([A-Z])/g, '$1_$2').toLowerCase());
      const after = d.objects[at].after;
      d.objects.splice(at, 0, { id: uid('o'), name, ctor: made.ctor, args: { ...args }, pos: null, chain: made.chain, ...(after ? { after } : {}) });
    });
    if (name) use(name);
  });
}

/** One shape: its class, and (opened) its style, arguments and methods. */
export function MadeCard({ value, onChange, onRemove, onUp }: { value: string; onChange: (v: string) => void; onRemove?: () => void; onUp?: () => void }) {
  const [open, setOpen] = useState(false);
  const owner = useContext(Owner);
  const made = parseMade(value)!;
  const sig = useSignature(made.ctor);
  const args = sig && !sig.unknown ? readArgs(made.args, sig.params) : null;
  const vector = sig?.vector ?? true;
  const byMethod = sig?.style_by_method ?? [];
  const write = (h: { args?: Args; chain?: string }) => onChange(formatMade({ ctor: made.ctor, args: writeArgs(h.args ?? {}, made.args, sig!.params), chain: h.chain ?? '' }));
  const edit = (fn: (h: { args?: Args; chain?: string }) => void) => {
    const h = { args: { ...args }, chain: made.chain };
    fn(h);
    write(h);
  };
  const styled = (k: string) => LOOK_KEYS.includes(k) && (vector || k === 'opacity' || k === 'z_index');
  return (
    <div className="made-card" data-made={made.ctor}>
      <div className="call-head">
        <button className="ghost made-open" aria-expanded={open} title={value} onClick={() => setOpen(!open)}>
          <span>{open ? '▾' : '▸'}</span> <b className="mono">{made.ctor}</b> <span className="muted small mono made-src">{value.slice(made.ctor.length).replace(/\s*\n\s*/g, ' ')}</span>
        </button>
        {onUp && <button className="x-btn" title="Move up (earlier)" aria-label="Move up" onClick={onUp}>↑</button>}
        {onRemove && <button className="x-btn" title="Remove" aria-label={`Remove this ${made.ctor}`} onClick={onRemove}>×</button>}
      </div>
      {open && (args ? (
        <>
          <LookSection {...lookOf({ args, chain: made.chain }, byMethod, edit)} params={sig!.params} vector={vector}
            note={<DeadArguments h={{ args, chain: made.chain }} cls={made.ctor} styleByMethod={byMethod} edit={edit} />} />
          <ArgsEditor params={sig!.params.filter((p) => !styled(p.name))} args={Object.fromEntries(Object.entries(args).filter(([k]) => !styled(k)))}
            onChange={(k, v) => edit((h) => { if (v.trim()) h.args![k] = v; else delete h.args![k]; })} />
          <ChainEditor title="Methods" cls={made.ctor} chain={made.chain} placeholder=".shift(UP)" onChange={(v) => edit((h) => void (h.chain = v))} />
          {owner && <button className="ghost small" title="Give it a name of its own: then it can be animated by itself" onClick={() => takeOut(owner, made, args, onChange)}>Make it its own object</button>}
        </>
      ) : <Field multiline className="mono" value={value} onChange={onChange} ariaLabel={`${made.ctor} as code`} />)}
    </div>
  );
}

/** Things made in a loop: how many (or over what), and one of them, whose settings can use the counter. */
export function EachCard({ value, onChange, onRemove, single = false }: { value: string; onChange: (v: string) => void; onRemove?: () => void; single?: boolean }) {
  const e = parseEach(value)!;
  const set = (next: Partial<typeof e>) => onChange(formatEach({ ...e, ...next }));
  const vars = e.loops.map((l) => l.vars).join(', ');
  return (
    <div className="made-card each-card">
      {e.loops.map((l, k) => {
        const count = l.over.match(/^range\(\s*(\d+)\s*\)$/);
        const loop = (next: Partial<typeof l>) => set({ loops: e.loops.map((x, i) => (i === k ? { ...x, ...next } : x)) });
        return (
          <div className="call-head" key={k}>
            <span className="small">{k ? 'and each time,' : ''} {count ? 'Repeat' : 'For each'}</span>
            {count && <><ScrubNumber value={Number(count[1])} min={0} step={0.1} precision={0} onChange={(n) => loop({ over: `range(${Math.round(n)})` })} /><span className="muted small nowrap" title={`${l.vars} is 0 the first time, then 1, 2…`}>times, counter</span></>}
            <Field className="mono num" value={l.vars} onChange={(v) => /^[A-Za-z_][\w\s,()]*$/.test(v) && loop({ vars: v })} ariaLabel="Counter" />
            {!count && <><span className="muted small">in</span><Field className="mono" value={l.over} onChange={(v) => v.trim() && loop({ over: v })} ariaLabel="What it goes over" /></>}
            {l.when !== undefined && <><span className="muted small">only if</span><Field className="mono" value={l.when} onChange={(v) => loop({ when: v.trim() || undefined })} ariaLabel="Only if" /></>}
            <span className="spacer" />
            {l.when === undefined && <button className="x-btn" title="Only some of them: add a condition" aria-label="Only if" onClick={() => loop({ when: 'True' })}>if</button>}
            {count && <button className="x-btn" title={`Over something else: ${l.over} as code`} aria-label="Loop over something else" onClick={() => loop({ over: `[${Array.from({ length: Math.min(12, Number(count[1])) }, (_, i) => i).join(', ')}]` })}>{'{}'}</button>}
            {e.loops.length > 1
              ? <button className="x-btn" title="Remove this loop" aria-label="Remove this loop" onClick={() => set({ loops: e.loops.filter((_, i) => i !== k) })}>×</button>
              : onRemove && <button className="x-btn" title="Remove" aria-label="Remove these" onClick={onRemove}>×</button>}
          </div>
        );
      })}
      <Owner.Provider value={null}>{/* (one made in a loop can't be an object of its own) */}
        <ValueEditor value={e.body} onChange={(v) => v.trim() && set({ body: v })} label="What is made each time" />
      </Owner.Provider>
      <div className="row">
        <p className="muted small">Any setting can use <code>{vars}</code>{!single && <>, as in <code>.shift({vars.split(',')[0].trim()} * RIGHT)</code></>}.</p>
        <button className="ghost small" title="A loop in the loop: rows and columns" onClick={() => {
          const used = new Set(vars.split(/\W+/));
          set({ loops: [...e.loops, { vars: ['i', 'j', 'k', 'm', 'n'].find((x) => !used.has(x)) ?? 'i2', over: 'range(3)' }] });
        }}>+ loop</button>
      </div>
    </div>
  );
}

/** A list of objects where some are made right there: each in its place, the first drawn at the back. */
export function ShapeList({ value, onChange, star, names }: { value: string; onChange: (v: string) => void; star: boolean; names: string[] }) {
  const items = (star ? splitTop(value) : parseList(value) ?? []).filter(Boolean);
  const write = (next: string[]) => onChange(next.length ? (star ? next.join(', ') : `[${next.join(', ')}]`) : '');
  const free = names.filter((n) => !items.includes(n));
  const whole = !star && items.length === 1 && !items[0].startsWith('*') ? parseEach(value) : null; // [Dot() for i in range(5)], all of the list
  if (whole) return <div className="list-field shape-list"><EachCard value={value} onChange={onChange} onRemove={() => onChange('')} /></div>;
  return (
    <div className="list-field shape-list">
      {items.map((it, i) => {
        const set = (v: string) => write(v.trim() ? items.map((x, k) => (k === i ? v : x)) : items.filter((_, k) => k !== i));
        const remove = () => write(items.filter((_, k) => k !== i));
        const up = i > 0 ? () => write(items.map((x, k) => (k === i - 1 ? items[i] : k === i ? items[i - 1] : x))) : undefined;
        if (it.startsWith('*') && parseEach(it)) return <EachCard key={i} value={it} onChange={set} onRemove={remove} />;
        if (isMade(it)) return <MadeCard key={i} value={it} onChange={set} onRemove={remove} onUp={up} />;
        return (
          <div key={i} className="row list-row">
            {names.includes(it) ? <span className="mono part-label">{it}</span> : <Field className="mono" value={it} onChange={set} ariaLabel={`Item ${i + 1}`} />}
            {up && <button className="x-btn" title="Move up (earlier)" aria-label="Move up" onClick={up}>↑</button>}
            <button className="x-btn" title="Remove" aria-label={`Remove item ${i + 1}`} onClick={remove}>×</button>
          </div>
        );
      })}
      <div className="row">
        <AddShape loops onAdd={(src) => write([...items, src])} />
        {free.length > 0 && (
          <select className="inline" aria-label="Put an object of the scene in" value="" onChange={(e) => e.target.value && write([...items, e.target.value])}>
            <option value="">+ object</option>
            {free.map((n) => <option key={n}>{n}</option>)}
          </select>
        )}
      </div>
    </div>
  );
}
