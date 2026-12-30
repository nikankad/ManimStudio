import { useMemo, useState, type ReactNode } from 'react';
import { readLook, writeLook, type LookKey, type Setting, type Styled } from '../look';
import { chainCalls } from '../keyframes';
import { evalNumber, parseList } from '../pyparse';
import { useStore } from '../store';
import type { Drawn, Param } from '../types';
import { ChoiceField, ColorField, Field, numStep, scrubber, VectorField } from './ParamField';
import { Tip } from './Tip';

/** What each setting does, and the code that sets it. */
const ABOUT: Record<LookKey, { text: string; method: string }> = {
  color: { text: 'The main colour: its lines, and its fill where it is filled. Add a second colour for a gradient.', method: '.set_color(…)' },
  fill_color: { text: 'The colour inside. It shows when fill_opacity is above 0. Add a second colour for a gradient.', method: '.set_fill(…)' },
  fill_opacity: { text: 'How solid the inside is: 0 is empty, 1 hides what is behind.', method: '.set_fill(opacity=…)' },
  stroke_color: { text: 'The colour of its lines. Add a second colour for a gradient.', method: '.set_stroke(…)' },
  stroke_width: { text: 'How thick its lines are (manim draws 4 by default).', method: '.set_stroke(width=…)' },
  stroke_opacity: { text: 'How solid its lines are, from 0 to 1.', method: '.set_stroke(opacity=…)' },
  opacity: { text: 'How solid all of it is, fill and lines together.', method: '.set_opacity(…)' },
  background_stroke_color: { text: 'The colour of the outline drawn behind it.', method: '.set_stroke(…, background=True)' },
  background_stroke_width: { text: 'How thick the outline behind it is: it keeps text readable over a busy picture. 0 is none.', method: '.set_stroke(width=…, background=True)' },
  background_stroke_opacity: { text: 'How solid the outline behind it is.', method: '.set_stroke(opacity=…, background=True)' },
  sheen_factor: { text: 'Gloss: how much lighter it gets towards one side (below 0: darker).', method: '.set_sheen(…)' },
  sheen_direction: { text: 'The side the gloss or a gradient runs towards.', method: '.set_sheen_direction(…)' },
  z_index: { text: 'Its layer: a higher number is drawn over a lower one, whatever was added first.', method: '.set_z_index(…)' },
  cap_style: { text: 'How the ends of its own line look (each part of a group has its own).', method: '.set_cap_style(…)' },
};
const MAIN: LookKey[] = ['color', 'fill_color', 'fill_opacity', 'stroke_color', 'stroke_width', 'stroke_opacity'];
const MORE: LookKey[] = ['opacity', 'background_stroke_color', 'background_stroke_width', 'background_stroke_opacity', 'sheen_factor', 'sheen_direction', 'z_index', 'cap_style'];
export const LOOK_KEYS: readonly string[] = [...MAIN, ...MORE];
const CAPS = ['CapStyleType.AUTO', 'CapStyleType.ROUND', 'CapStyleType.BUTT', 'CapStyleType.SQUARE'];
const isColor = (k: LookKey) => k.endsWith('color');

/** One colour, or several blended into a gradient (`[BLUE, GREEN]`). */
export function ColorsField({ value, onChange, placeholder }: { value: string; onChange: (v: string) => void; placeholder?: string }) {
  const list = parseList(value);
  const write = (next: string[]) => onChange(next.length > 1 ? `[${next.join(', ')}]` : next[0] ?? '');
  if (!list) {
    return (
      <div className="row">
        <ColorField value={value} onChange={onChange} placeholder={placeholder} />
        <button className="ghost small" title="Blend into a second colour (a gradient)" aria-label="Add a colour" onClick={() => write([value || (placeholder?.startsWith('#') ? `"${placeholder}"` : 'BLUE'), 'YELLOW'])}>+</button>
      </div>
    );
  }
  return (
    <div className="list-field">
      {list.map((c, i) => (
        <div key={i} className="row list-row">
          <ColorField value={c} onChange={(v) => write(list.map((x, k) => (k === i ? v || 'WHITE' : x)))} />
          <button className="x-btn" title="Remove this colour" aria-label="Remove this colour" onClick={() => write(list.filter((_, k) => k !== i))}>×</button>
        </div>
      ))}
      <button className="ghost small" onClick={() => write([...list, 'WHITE'])}>+ colour</button>
    </div>
  );
}

/** How it is drawn now, for a setting the code doesn't set (colours by manim's names for them). */
function shown(key: LookKey, drawn: Drawn | null | undefined, def: string | undefined, names: Record<string, string>): string {
  // its main colour: of its lines and its fill, as far as they show
  const main = drawn && [...new Set([drawn.stroke_color, drawn.fill_color].filter((c) => c !== undefined))];
  const d = key === 'color' && main?.length ? (main.length > 1 ? null : main[0]) : drawn?.[key];
  if (d === null) return 'mixed';
  if (Array.isArray(d)) return 'gradient';
  if (typeof d === 'string' && d.startsWith('#')) return names[d.toUpperCase()] ?? d;
  return d !== undefined ? String(d) : def && def !== 'None' ? def : '';
}

export interface LookProps {
  get: (key: LookKey) => (Setting & { mixed?: boolean }) | undefined;
  set: (key: LookKey, value: string) => void;
  byMethod: (key: LookKey) => boolean; // written with its method, not as an argument
  drawn?: Drawn | null; // how it looks as created
  custom?: boolean; // its methods are more than calls one after another (`[0].set_color(…)`): not read here
  params?: Param[]; // the constructor's, for their help and defaults
}

/** One setting: its name (drag a number's to change it), and its control. */
export function LookRow({ k, get, set, byMethod, drawn, params }: LookProps & { k: LookKey }) {
  const now = get(k);
  const table = useStore((s) => s.catalog?.color_hex);
  const names = useMemo(() => Object.fromEntries(Object.entries(table ?? {}).reverse().map(([n, h]) => [h.toUpperCase(), n])), [table]);
  const value = now?.src ?? '';
  const param = params?.find((p) => p.name === k);
  const hint = now?.mixed || (now && now.src === undefined) ? (now.mixed ? 'mixed' : `by .${now.method}`) : shown(k, drawn, param?.default, names);
  const step = k === 'z_index' ? 1 : /width/.test(k) ? 0.1 : numStep(k);
  const number = !isColor(k) && k !== 'sheen_direction' && k !== 'cap_style';
  const scrub = number ? scrubber(() => evalNumber(value) ?? (parseFloat(hint) || 0), step, (v) => set(k, String(clamp(k, v)))) : undefined;
  const written = now?.by === 'method' ? now.method === 'set_style' ? '.set_style(…)' : ABOUT[k].method : now?.by === 'arg' ? `${k}=…` : byMethod(k) ? ABOUT[k].method : `${k}=…`;
  const range = /opacity/.test(k) ? [0, 1, 0.01] : k === 'stroke_width' ? [0, 16, 0.5] : k === 'background_stroke_width' ? [0, 24, 0.5] : k === 'sheen_factor' ? [-1, 1, 0.01] : null;
  const n = evalNumber(value) ?? parseFloat(hint);
  let control: ReactNode;
  if (isColor(k)) control = <ColorsField value={value} onChange={(v) => set(k, v)} placeholder={hint} />;
  else if (k === 'sheen_direction') control = <VectorField value={value} onChange={(v) => set(k, v)} placeholder={param?.default ?? 'UL'} />;
  else if (k === 'cap_style') control = <ChoiceField options={CAPS} value={value} onChange={(v) => set(k, v)} def={param?.default} />;
  else {
    control = (
      <div className="row look-num">
        {range && <input type="range" className="slider" aria-label={k} min={range[0]} max={range[1]} step={range[2]} value={Number.isFinite(n) ? n : range[0]} onChange={(e) => set(k, e.target.value)} />}
        <Field value={value} onChange={(v) => set(k, v)} placeholder={hint || '—'} className="num mono" ariaLabel={k} />
      </div>
    );
  }
  return (
    <div className={`param look ${now ? 'set' : ''}`} data-look={k}>
      <span className={`pname ${scrub ? 'scrubbable' : ''}`} onPointerDown={scrub}>
        <Tip tip={{ title: k, text: ABOUT[k].text, notes: [`In the code: ${written}`, ...(number ? ['Drag the name left or right to change it (Shift ×10, Alt ÷10).'] : [])] }}>{k.replace('background_stroke', 'outline')}</Tip>
      </span>
      {control}
    </div>
  );
}

const clamp = (k: LookKey, v: number) => (/opacity/.test(k) ? Math.min(1, Math.max(0, v)) : /width/.test(k) ? Math.max(0, v) : k === 'sheen_factor' ? Math.min(1, Math.max(-1, v)) : v);

/** How it is drawn: colour, fill and lines, and (opened when any is set) the outline behind, gloss, layer and line ends. */
export function LookSection(p: LookProps & { vector?: boolean; note?: ReactNode; title?: string }) {
  const [open, setOpen] = useState(false);
  const main = p.vector === false ? [] : MAIN;
  const more = p.vector === false ? (['opacity', 'z_index'] as LookKey[]) : MORE;
  if (p.custom) return <section className="fx-section"><h4>{p.title ?? 'Style'}</h4><p className="muted small">Its methods are custom Python: change its style there.</p></section>;
  const used = more.filter((k) => p.get(k));
  const row = (k: LookKey) => <LookRow key={k} k={k} {...p} />;
  return (
    <section className="fx-section">
      <h4>{p.title ?? 'Style'}</h4>
      {p.note}
      {main.map(row)}
      {(main.length ? used : more).filter(() => !open).map(row)}
      {main.length > 0 && <button className="ghost small" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? '▾' : '▸'} Outline, gloss, layer, line ends</button>}
      {open && main.length > 0 && more.map(row)}
    </section>
  );
}

/** A Style section's reading and writing, for one thing that is styled. */
export function lookOf(h: Styled, styleByMethod: readonly string[], edit: (fn: (h: Styled) => void, key: string) => void): Pick<LookProps, 'get' | 'set' | 'byMethod' | 'custom'> {
  return {
    custom: chainCalls(h.chain ?? '') === null,
    get: (k) => readLook(h, k),
    set: (k, v) => edit((x) => writeLook(x, k, v, styleByMethod), `look:${k}`),
    byMethod: (k) => !h.args || styleByMethod.includes(k) || !MAIN.includes(k),
  };
}

/** Arguments given to a class that ignores or refuses them (Axes(color=RED)): what to do about it. */
export function DeadArguments({ h, cls, styleByMethod, edit }: { h: Styled; cls: string; styleByMethod: readonly string[]; edit: (fn: (h: Styled) => void, key: string) => void }) {
  const dead = MAIN.filter((k) => styleByMethod.includes(k) && h.args?.[k]?.trim());
  if (!dead.length) return null;
  return (
    <p className="warn small">
      {cls} doesn’t draw with {dead.map((k) => `${k}=…`).join(', ')} as an argument.{' '}
      <button className="ghost small" onClick={() => edit((x) => { for (const k of dead) writeLook(x, k, x.args![k], styleByMethod); }, 'look:fix')}>Set with a method instead</button>
    </p>
  );
}
