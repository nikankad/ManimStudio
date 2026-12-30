// Where objects are relative to each other (lined up, spread out, in a row, in a group, combined into one shape), what
// keeps them moving, and where the camera is.

import { align, arrange, combinable, combine, distribute, group, placeNext, ungroup, type Combine, type Edge, type Layout, type Side } from '../arrange';
import { cameraAt, is3D, moveCamera, setCamera, turnCamera, type Angle } from '../camera';
import { arrangerOf, membersOf } from '../construct';
import { readFunction, writeDef, type Fn } from '../functions';
import { leaveTrail, motionCalls, MOTIONS, readCall, readMotion, removeMotion, selectMotion, setMotion, setUpdater, startMotion, stopMotion, type MotionField } from '../motion';
import { formatChain, parseChain, type Call } from '../pyparse';
import { docLayout, params, selectObjects, setState, timecode, updateDoc, useStore } from '../store';
import { rules, type Rule } from '../timeline';
import type { SceneDoc, SceneObject } from '../types';
import { ChainEditor, useChainClass } from './Arguments';
import { CodeArea } from './CodeArea';
import { ScrubNumber } from './ParamField';
import { Tip } from './Tip';

const EDGES: [Edge, string, string][] = [
  ['left', '⇤', 'Left edges'], ['center', '↔', 'Centres, side to side'], ['right', '⇥', 'Right edges'],
  ['top', '⤒', 'Top edges'], ['middle', '↕', 'Centres, up and down'], ['bottom', '⤓', 'Bottom edges'],
];
const LAYOUTS: [Layout, string, string][] = [['row', 'Row', '.arrange(RIGHT)'], ['column', 'Column', '.arrange(DOWN)'], ['grid', 'Grid', '.arrange_in_grid(…)']];
const SIDES: [Side, string][] = [['UP', '↑'], ['DOWN', '↓'], ['LEFT', '←'], ['RIGHT', '→']];
const COMBINE: [Combine, string, string][] = [
  ['Union', 'Union', 'Everything any of them covers'], ['Difference', 'Subtract', 'The first one without the second'],
  ['Intersection', 'Intersect', 'Only what they all cover'], ['Exclusion', 'Exclude', 'What only one of the two covers'],
];

/** Put the selected objects (or a group's members) in order. */
export function ArrangeSection({ ids }: { ids: string[] }) {
  const doc = useStore((s) => s.doc);
  const objs = ids.map((id) => doc.objects.find((o) => o.id === id)).filter((o): o is SceneObject => !!o);
  const one = objs.length === 1 ? objs[0] : null;
  const members = one && membersOf(one, doc);
  const holds = one && /^(VGroup|Group)$/.test(one.ctor);
  const by = one && arrangerOf(one, doc);
  if (one?.ctor === 'ValueTracker' || !objs.length) return null;
  const first = objs[0].name;
  return (
    <section className="arrange">
      <h4>Arrange</h4>
      {by && <p className="muted small"><button className="link mono" onClick={() => selectObjects([by.id])}>{by.name}</button> arranges it with its other members.</p>}
      {!by && <div className="fx-row"><span><Tip tip={one ? { title: 'Line up', text: 'With the frame’s edges or centre.' } : { title: 'Line up', text: `With ${first}, the first one selected.`, notes: ['Moves them there now. When recording, they glide there.'] }}>Line up</Tip></span>
        <div className="seg icons">{EDGES.map(([e, icon, what]) => <button key={e} aria-label={`Line up: ${what}`} title={`${what} ${one ? 'to the frame' : `to ${first}`}`} onClick={() => align(ids, e)}>{icon}</button>)}</div>
      </div>}
      {objs.length > 2 && <div className="fx-row"><span>Spread</span>
        <div className="seg"><button title="Equal gaps from left to right" onClick={() => distribute(ids, 0)}>Across</button><button title="Equal gaps from top to bottom" onClick={() => distribute(ids, 1)}>Down</button></div>
      </div>}
      {(objs.length > 1 || holds) && <div className="fx-row"><span><Tip tip={{ title: 'In a', text: one ? 'Puts what is in the group in order.' : 'Groups them and puts them in order. The group’s Methods have the gap and the rest.', notes: ['In the code: VGroup(a, b).arrange(RIGHT, buff=0.5)'] }}>In a</Tip></span>
        <div className="seg">{LAYOUTS.map(([l, label, code]) => <button key={l} title={code} onClick={() => arrange(ids, l)}>{label}</button>)}</div>
      </div>}
      {objs.length > 1 && <div className="fx-row"><span><Tip tip={{ title: 'Next to', text: `Puts ${objs[1].name} beside ${first}${objs.length > 2 ? ', and each one beside the one before' : ''}, wherever ${first} is made.`, notes: [`In the code: ${objs[1].name}.next_to(${first}, RIGHT)`, 'To follow it as it moves: Motion › Stay beside'] }}>Next to</Tip></span>
        <div className="seg icons">{SIDES.map(([s, icon]) => <button key={s} aria-label={`Next to, ${s.toLowerCase()}`} title={`${objs[1].name}.next_to(${first}, ${s})`} onClick={() => placeNext(ids, s)}>{icon}</button>)}</div>
      </div>}
      {objs.length > 1 && objs.every(combinable) && <div className="fx-row"><span><Tip tip={{ title: 'Combine', text: 'Makes one shape from them at the playhead; they fade out as it comes.', notes: [`In the code: Union(${objs.map((o) => o.name).join(', ')})`] }}>Combine</Tip></span>
        <div className="chips">{COMBINE.map(([c, label, what]) => <button key={c} className="chip" disabled={objs.length > 2 && (c === 'Difference' || c === 'Exclusion')} title={`${what}: ${c}(…)`} onClick={() => combine(ids, c)}>{label}</button>)}</div>
      </div>}
      <div className="row">
        {objs.length > 1 && <button title="VGroup(…): moved, styled and animated as one (Ctrl+G)" onClick={() => void group(ids)}>Group</button>}
        {members && <button title="Its members on their own again, where they are (Ctrl+Shift+G)" onClick={() => ungroup(one!.id)}>Ungroup</button>}
        {members?.map((m) => <button key={m.id} className="chip mono" title={`Select ${m.name}`} onClick={() => selectObjects([m.id])}>{m.name}</button>)}
      </div>
    </section>
  );
}

// ---------------------------------------------------------------------------- motion

function MotionValue({ f, value, names, trackers, onChange }: { f: MotionField; value: string; names: string[]; trackers: string[]; onChange: (v: string) => void }) {
  if (f.kind === 'number') return <ScrubNumber value={Number(value)} step={f.step ?? 0.05} precision={3} suffix={f.unit} onChange={(v) => onChange(String(Math.round(v * 1000) / 1000))} />;
  if (f.kind === 'side') return <select className="field" aria-label={f.label} value={value} onChange={(e) => onChange(e.target.value)}>{['UP', 'DOWN', 'LEFT', 'RIGHT', 'UL', 'UR', 'DL', 'DR'].map((s) => <option key={s}>{s}</option>)}</select>;
  const list = f.kind === 'tracker' ? trackers : f.kind === 'point' ? ['ORIGIN', ...names.map((n) => `${n}.get_center()`)] : names;
  return (
    <select className="field" aria-label={f.label} value={value} onChange={(e) => onChange(e.target.value)}>
      {!list.includes(value) && <option value={value}>{value || 'choose…'}</option>}
      {list.map((n) => <option key={n} value={n}>{n.replace('.get_center()', '')}</option>)}
    </select>
  );
}

/** An updater that does several things, or something no motion has a name for: each method it calls every frame. */
function UpdaterCard({ r, fn, obj, names, trackers, end, can }: { r: Rule; fn: Fn; obj: SceneObject; names: string[]; trackers: string[]; end: number; can: (id: string) => boolean }) {
  const cls = useChainClass(obj.name);
  const all = fn.chains!;
  const count = all.flat().length;
  const put = (i: number, k: number, calls: Call[]) => setUpdater(r, fn, { chains: all.map((c, a) => (a === i ? [...c.slice(0, k), ...calls, ...c.slice(k + 1)] : c)).filter((c) => c.length) });
  const add = (id: string) => {
    const m = MOTIONS.find((x) => x.id === id);
    if (!m) return;
    const { calls, params } = motionCalls(m, Object.fromEntries(m.fields.map((f) => [f.id, f.start || (f.kind === 'tracker' ? trackers[0] : names[0])])), fn);
    setUpdater(r, fn, { params, chains: [...all, calls] });
  };
  return (
    <div className="motion-card" data-motion="several">
      <div className="call-head">
        <button className="ghost made-open" title="Go to where it starts" onClick={() => selectMotion(r)}><b>{fn.at === 'lambda' ? 'Every frame' : r.code}</b> <span className="muted small">{timecode(r.start)} → {r.end >= end - 1e-6 ? 'end' : timecode(r.end)}</span></button>
        <button className="x-btn" title="Remove" aria-label="Remove this motion" onClick={() => removeMotion(r)}>×</button>
      </div>
      {all.map((calls, i) => calls.map((c, k) => {
        const got = readCall(c, fn);
        return (
          <div key={`${i}.${k}`} className="value-item">
            {got ? (
              <>
                <div className="call-head"><b className="small">{got.motion.label}</b><span className="spacer" />{count > 1 && <button className="x-btn" title="Remove" aria-label={`Remove ${got.motion.label}`} onClick={() => put(i, k, [])}>×</button>}</div>
                {got.motion.fields.map((f) => (
                  <div key={f.id} className="fx-row"><span>{f.label}</span>
                    <MotionValue f={f} value={got.values[f.id]} names={names} trackers={trackers} onChange={(v) => put(i, k, motionCalls(got.motion, { ...got.values, [f.id]: v }, fn).calls)} />
                  </div>
                ))}
              </>
            ) : <ChainEditor title={`${c.name}, every frame`} cls={cls} chain={formatChain([c])} placeholder="" onChange={(v) => { const next = parseChain(v); if (next && (next.length || count > 1)) put(i, k, next); }} />}
          </div>
        );
      }))}
      <select className="inline" aria-label="Also, every frame" value="" onChange={(e) => add(e.target.value)}>
        <option value="">+ and also</option>
        {MOTIONS.map((m) => <option key={m.id} value={m.id} disabled={!can(m.id)} title={m.hint}>{m.label}</option>)}
      </select>
    </div>
  );
}

/** What an object does on every frame: spins, drifts, follows; each an updater from where the playhead was. */
export function MotionSection({ obj }: { obj: SceneObject }) {
  const doc = useStore((s) => s.doc);
  const lay = useStore((s) => docLayout(s.doc, s.timeline));
  const time = useStore((s) => s.time);
  const mine = rules(doc, lay).filter((r) => r.name === obj.name && r.what === '.add_updater(…)');
  const names = doc.objects.filter((o) => o.id !== obj.id && !/ValueTracker/.test(o.ctor) && !uses(doc, o, obj.name)).map((o) => o.name);
  const trackers = params(doc).map((p) => p.name);
  const running = mine.some((r) => r.start <= time + 1e-6 && time < r.end - 1e-6);
  const start = (id: string) => {
    const m = MOTIONS.find((x) => x.id === id);
    if (!m) return;
    startMotion(obj.name, m.code(Object.fromEntries(m.fields.map((f) => [f.id, f.start || (f.kind === 'tracker' ? trackers[0] : names[0])]))));
  };
  const can = (id: string) => MOTIONS.find((m) => m.id === id)!.fields.every((f) => (f.kind === 'tracker' ? trackers.length : f.kind === 'object' ? names.length : true));
  const card = (r: Rule) => {
    const got = readMotion(r.code);
    const fn = got ? null : readFunction(r.code, doc);
    if (fn?.chains) return <UpdaterCard key={r.id} r={r} fn={fn} obj={obj} names={names} trackers={trackers} end={lay.end} can={can} />;
    return (
      <div key={r.id} className="motion-card" data-motion={got?.motion.id ?? 'code'}>
        <div className="call-head">
          <button className="ghost made-open" title="Go to where it starts" onClick={() => selectMotion(r)}><b>{got?.motion.label ?? 'Its own code'}</b> <span className="muted small">{timecode(r.start)} → {r.end >= lay.end - 1e-6 ? 'end' : timecode(r.end)}</span></button>
          <button className="x-btn" title="Remove" aria-label={`Remove ${got?.motion.label ?? 'this motion'}`} onClick={() => removeMotion(r)}>×</button>
        </div>
        {got ? got.motion.fields.map((f) => (
          <div key={f.id} className="fx-row"><span>{f.label}</span>
            <MotionValue f={f} value={got.values[f.id]} names={names} trackers={trackers} onChange={(v) => setMotion(r, got.motion.code({ ...got.values, [f.id]: v }))} />
          </div>
        )) : fn && fn.at !== 'lambda' ? <CodeArea value={fn.code} minLines={3} onChange={(v) => updateDoc((d) => writeDef(d, r.code.trim(), fn, v), `motion:${r.id}`)} /> : <code className="small">{r.code}</code>}
      </div>
    );
  };
  return (
    <section className="motion">
      <h4><Tip tip={{ title: 'Motion', text: 'What it does all the time from the playhead on, while anything plays or waits.', notes: ['In the code: an updater, x.add_updater(lambda m, dt: …)', 'Shown as a ⟳ bar on the timeline'] }}>Motion</Tip>
        <span className="spacer" />
        <select className="inline" aria-label="Start a motion" value="" onChange={(e) => start(e.target.value)}>
          <option value="">+ keeps moving</option>
          {MOTIONS.map((m) => <option key={m.id} value={m.id} disabled={!can(m.id)} title={m.hint}>{m.label}{can(m.id) ? '' : m.fields[0].kind === 'tracker' ? ' (needs a parameter)' : ' (needs another object)'}</option>)}
        </select>
      </h4>
      {mine.map(card)}
      <div className="chips">
        {running && <button className="chip" title={`${obj.name}.clear_updaters()`} onClick={() => stopMotion(obj.name)}>Stop here</button>}
        <button className="chip" title="Draw where it goes on the canvas: MoveAlongPath(…)" onClick={() => setState({ tool: 'curve', drawPath: obj.name })}>Draw its path…</button>
        <button className="chip" title={`A line behind it from here on: TracedPath(${obj.name}.get_center)`} onClick={() => leaveTrail(obj.name, false)}>Leave a trail</button>
        <button className="chip" title="A trail that fades after a second" onClick={() => leaveTrail(obj.name, true)}>Fading trail</button>
      </div>
    </section>
  );
}

/** Whether `o` follows `name`, so `name` can't follow it back. */
const uses = (doc: SceneDoc, o: SceneObject, name: string) => new RegExp(`\\b${name}\\b`).test(o.chain) || doc.timeline.some((s) => s.kind === 'apply' && s.target === o.name && /add_updater/.test(s.chain ?? '') && new RegExp(`\\b${name}\\b`).test(s.chain ?? ''));

// ---------------------------------------------------------------------------- 3D view

const ANGLES: { id: Angle; label: string; text: string; step: number; suffix: string }[] = [
  { id: 'phi', label: 'Tilt', text: '0° looks straight down on the x–y plane, 90° from the side (phi).', step: 0.5, suffix: '°' },
  { id: 'theta', label: 'Around', text: 'Which side it is seen from: −90° has x to the right (theta).', step: 0.5, suffix: '°' },
  { id: 'gamma', label: 'Roll', text: 'Turns the picture itself (gamma).', step: 0.5, suffix: '°' },
  { id: 'zoom', label: 'Zoom', text: '2 is twice as big.', step: 0.01, suffix: '×' },
];
const VIEWS: [string, number, number][] = [['Classic', 70, -45], ['Front', 0, -90], ['Side', 90, -90], ['Above, turned', 45, -45]];

/** How a 3D scene is looked at, at the playhead. */
export function View3DSection() {
  const doc = useStore((s) => s.doc);
  const time = useStore((s) => s.time);
  const view = useStore((s) => s.frame?.camera?.view);
  if (!is3D(doc)) {
    if (doc.scene.base.trim() !== 'Scene') return null;
    return (
      <section><h4>3D</h4>
        <button className="ghost small" title="class … (ThreeDScene): the camera can turn, and surfaces, cubes and spheres have depth" onClick={() => { updateDoc((d) => { d.scene.base = 'ThreeDScene'; setCamera(d, 0, { phi: 70, theta: -45 }); }); }}>Make this a 3D scene</button>
      </section>
    );
  }
  const { step, values } = cameraAt(doc, time);
  const set = (to: Partial<Record<Angle, number>>) => updateDoc((d) => setCamera(d, time, to), `view:${Object.keys(to).join()}`);
  return (
    <section className="view3d">
      <h4>3D view</h4>
      <p className="muted small">{!step || step.method === 'set_camera_orientation' ? 'How the scene is seen from here.' : 'Where the camera moves to at this point.'} Drag it on the canvas with the ⟲ tool (9).</p>
      {ANGLES.map((a) => (
        <div key={a.id} className="fx-row"><span><Tip tip={{ title: a.label, text: a.text }}>{a.label}</Tip></span>
          <ScrubNumber value={values[a.id]} placeholder="code" step={a.step} precision={a.id === 'zoom' ? 2 : 1} suffix={a.suffix} min={a.id === 'zoom' ? 0.05 : undefined} onChange={(v) => set({ [a.id]: v })} />
          {view && values[a.id] !== null && Math.abs(view[a.id] - values[a.id]!) > 0.5 && <span className="muted small">now {Math.round(view[a.id] * 10) / 10}{a.suffix}</span>}
        </div>
      ))}
      <div className="chips">{VIEWS.map(([n, phi, theta]) => <button key={n} className="chip" title={`${phi}° tilt, ${theta}° around`} onClick={() => set({ phi, theta })}>{n}</button>)}</div>
      <div className="row wrap">
        <button title="self.move_camera(…) at the playhead: set where it goes after" onClick={() => moveCamera()}>Move camera here</button>
        <button className="ghost small" title="self.begin_ambient_camera_rotation(rate=0.2)" onClick={() => turnCamera(true)}>Keep turning</button>
        <button className="ghost small" title="self.stop_ambient_camera_rotation()" onClick={() => turnCamera(false)}>Stop turning</button>
      </div>
    </section>
  );
}
