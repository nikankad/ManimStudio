import { useState } from 'react';
import { isRedraw } from '../construct';
import { partNamed } from '../keyframes';
import { editPart, partStep, usePartNow, useParts } from '../parts';
import { rootName } from '../timeline';
import { addAnimation, selectObjects, setState, toast, updateDoc, useSignature, useStore } from '../store';
import type { PartInfo, PartsResult, SceneObject } from '../types';
import { ChainEditor } from './Arguments';
import { KeyframeChannels } from './Inspector';
import { LookSection, lookOf } from './Look';
import { colorHex } from './ParamField';
import { Tip } from './Tip';

const FEW = 8;
const PART_ANIMS = ['Indicate', 'Create', 'FadeIn', 'FadeOut', 'Circumscribe', 'Wiggle'];

const select = (id: string, part?: string) => setState({ selection: { kind: 'object', id, ...(part ? { part } : {}) }, partBox: null });

/** What an object (or a part of it) is made of: click a part to configure it. */
export function PartsSection({ obj, expr, info: { parts, total, whole } }: { obj: SceneObject; expr: string; info: PartsResult & { ok: true } }) {
  const [all, setAll] = useState(false);
  const [other, setOther] = useState('');
  const doc = useStore((s) => s.doc);
  if (!parts.length) return null;
  const changed = parts.filter((p) => partStep(doc, obj, p.expr));
  const listed = all || parts.length <= FEW + 1 ? parts : [...new Set([...parts.slice(0, FEW), ...changed])];
  const hover = (p: PartInfo | null) => setState({ partBox: p?.box && whole ? { object: obj.id, expr: p.expr, box: p.box, whole } : null });
  return (
    <section className="parts">
      <h4><Tip tip={{ title: 'Parts', text: 'What it is made of. Click a part to change how it looks, or call any method on it; hover to see where it is.', notes: [`In the code: ${parts[0].expr}.set_color(RED)`] }}>Parts</Tip> <span className="muted">{total}</span></h4>
      <div className="part-list" onPointerLeave={() => hover(null)}>
        {listed.map((p) => (
          <button key={p.expr} className={`part ${changed.includes(p) ? 'changed' : ''}`} title={p.object ? `${p.object}, an object of the scene` : p.expr}
            onPointerEnter={() => hover(p)} onFocus={() => hover(p)} onBlur={() => hover(null)}
            onClick={() => {
              const o = p.object && doc.objects.find((x) => x.name === p.object);
              setState({ partBox: null });
              if (o) selectObjects([o.id]);
              else select(obj.id, p.expr);
            }}>
            <Swatch p={p} />
            <span className="part-label">{p.object ?? p.label}</span>
            <span className="muted small">{p.object ? `${p.cls} ↗` : p.cls === 'VMobjectFromSVGPath' ? '' : p.cls}</span>
          </button>
        ))}
      </div>
      {listed.length < parts.length && <button className="ghost small" onClick={() => setAll(true)}>▸ all {parts.length}{total > parts.length ? ` of ${total}` : ''}</button>}
      <form className="row" onSubmit={(e) => { e.preventDefault(); if (other.trim()) select(obj.id, reach(expr, other)); setOther(''); }}>
        <input className="field mono" aria-label="Another part, as code" placeholder={/\[\d+\]$/.test(parts[parts.length - 1].expr) ? 'several: [0:3]' : 'another: .submobjects[0]'} value={other} onChange={(e) => setOther(e.target.value)} />
        <button className="ghost" type="submit" disabled={!other.trim()}>Open</button>
      </form>
    </section>
  );
}

/** What was typed, as the code of a part: `[0:3]`, `.tip`, `tip` or the whole `arrow.tip`. */
function reach(expr: string, typed: string): string {
  const t = typed.trim();
  return t.startsWith(expr) ? t : /^[.[]/.test(t) ? expr + t : /^-?\d/.test(t) ? `${expr}[${t}]` : `${expr}.${t}`;
}

function Swatch({ p }: { p: PartInfo }) {
  const table = useStore((s) => s.catalog?.color_hex) ?? {};
  const pick = (p.look.fill_opacity === 0 || p.look.fill_color === undefined ? p.look.stroke_color : p.look.fill_color) ?? null;
  const colors = Array.isArray(pick) ? pick : pick === null ? [] : [String(pick)];
  const hex = colors.map((c) => colorHex(c, table)).filter(Boolean);
  return <i className={`part-swatch ${hex.length ? '' : 'mixed'}`} style={hex.length ? { background: hex.length > 1 ? `linear-gradient(90deg, ${hex.join(', ')})` : hex[0]! } : undefined} />;
}

/** The way from the object to the part: `axes`, `.x_axis`, `.numbers`, `[2]`. */
export function trail(name: string, expr: string): { expr: string; text: string }[] {
  const out = [{ expr: name, text: name }];
  let at = name.length;
  while (at < expr.length) {
    let end = at + 1;
    let depth = expr[at] === '[' ? 1 : 0;
    while (end < expr.length && (depth > 0 || !(expr[end] === '.' || expr[end] === '['))) {
      if ('[('.includes(expr[end])) depth++;
      else if ('])'.includes(expr[end])) depth--;
      end++;
    }
    out.push({ expr: expr.slice(0, end), text: expr.slice(at, end).replace(/^\./, '') });
    at = end;
  }
  return out;
}

/** The keyframes of a part: `axes.x_axis.animate.shift(UP)`, and new ones at the playhead. */
export function PartKeyframes({ expr, clip }: { expr: string; clip?: string }) {
  const doc = useStore((s) => s.doc);
  const obj = partNamed(doc, expr);
  const owner = doc.objects.find((o) => o.name === rootName(expr));
  const now = usePartNow(obj && owner, expr);
  return obj && owner ? <KeyframeChannels obj={obj} clip={clip} part={{ owner: owner.id, center: now?.center }} /> : null;
}

/** A part of an object: how it looks, its methods, its own parts, and animations of just it. */
export function PartInspector({ obj, part }: { obj: SceneObject; part: string }) {
  const info = useParts(obj.name, part);
  const step = useStore((s) => partStep(s.doc, obj, part));
  const cls = info?.cls ?? 'VMobject';
  const sig = useSignature(cls);
  const edit = (fn: (h: { chain?: string }) => void, key: string) => updateDoc((d) => editPart(d, obj.id, part, fn), `${obj.id}:${part}:${key}`);
  const holder = { chain: step?.chain ?? '' };
  return (
    <div className="pad">
      <nav className="part-trail mono" aria-label="Part of">
        {trail(obj.name, part).map((t, i, a) => (
          <span key={t.expr}>
            {i > 0 && <span className="muted"> › </span>}
            {i === a.length - 1 ? <b>{t.text}</b> : <button className="ghost small" onClick={() => select(obj.id, i ? t.expr : undefined)}>{t.text}</button>}
          </span>
        ))}
      </nav>
      <p className="doc">{info ? <>{info.cls}{info.label ? ` “${info.label}”` : ''} in {obj.name}. </> : `A part of ${obj.name}. `}What you set here is written right after {obj.name} is made: <code>{part}{step?.chain?.trim() ? step.chain.replace(/\n\s*/g, '') : '.…'}</code></p>
      {isRedraw(obj) && <p className="warn small">{obj.name} is drawn again on every frame by its relationship, so changes to its parts don’t last.</p>}
      <LookSection {...lookOf(holder, [], edit)} drawn={info?.look} vector={sig?.vector ?? true} />
      <ChainEditor title="Methods" cls={cls} chain={holder.chain} placeholder=".shift(UP)" onChange={(v) => edit((h) => void (h.chain = v), 'chain')} />
      {info && <PartsSection key={part} obj={obj} expr={part} info={info} />}
      <PartKeyframes expr={part} />
      <section>
        <h4>Animate this part at the playhead</h4>
        <div className="chips">
          <button className="chip" onClick={() => addAnimation('animate', part)}>.animate</button>
          {PART_ANIMS.map((a) => <button key={a} className="chip" onClick={() => addAnimation(a, part)}>{a}</button>)}
        </div>
      </section>
      {step && <div className="row actions"><button className="danger" onClick={() => { edit((h) => void (h.chain = ''), 'reset'); toast(`${part} is as ${obj.name} makes it again`); }}>Reset this part</button></div>}
    </div>
  );
}

