// The camera: a 3D scene's point of view (set_camera_orientation, move_camera, ambient rotation), and following or
// closing in on objects in a scene whose frame moves (self.camera.frame).

import { evalNumber, fmtNum } from './pyparse';
import { addStep, asOneEdit, docLayout, frameSnap, getState, placeAt, placeStepAt, setState, toast, uid, updateDoc } from './store';
import { findAnim, layout, newAnim, walk } from './timeline';
import type { SceneDoc, Step } from './types';

export type Angle = 'phi' | 'theta' | 'gamma' | 'zoom';
const START: Record<Angle, number> = { phi: 0, theta: -90, gamma: 0, zoom: 1 };
const SETS = new Set(['set_camera_orientation', 'move_camera']);

export const is3D = (doc: SceneDoc) => /ThreeD|SpecialThreeD/.test(doc.scene.base);

/** An angle's code as degrees (a zoom: as it is); null when it is an expression. */
function read(a: Angle, src: string | undefined): number | null | undefined {
  if (src === undefined || src.trim() === 'None') return undefined;
  const v = evalNumber(src);
  return v === null ? null : a === 'zoom' ? v : Math.round((v * 180) / Math.PI * 1000) / 1000;
}
const write = (a: Angle, v: number) => (a === 'zoom' ? fmtNum(v) : `${fmtNum(v, 1)} * DEGREES`);

/** The statement whose view is in force at the playhead (none: nothing sets it before), and the angles it starts from. */
export function cameraAt(doc: SceneDoc, time: number): { step?: Step; values: Record<Angle, number | null> } {
  const lay = layout(doc, getState().timeline);
  const values: Record<Angle, number | null> = { ...START };
  let step: Step | undefined;
  for (const s of doc.timeline) {
    if (s.kind !== 'call' || s.disabled || !SETS.has(s.method ?? '')) continue;
    if ((lay.steps.get(s.id)?.start ?? 0) > time + 1e-6) break;
    step = s;
    for (const a of ['phi', 'theta', 'gamma', 'zoom'] as Angle[]) {
      const v = read(a, s.args?.[a]);
      if (v !== undefined) values[a] = v;
    }
  }
  return { step, values };
}

/** Look from elsewhere: changes the statement in force at the playhead, or sets how the scene starts. */
export function setCamera(d: SceneDoc, time: number, to: Partial<Record<Angle, number>>) {
  const now = cameraAt(d, time).step;
  let step = now && d.timeline.find((s) => s.id === now.id);
  if (!step) {
    step = { id: uid('s'), kind: 'call', method: 'set_camera_orientation', args: {} };
    d.timeline.unshift(step);
  }
  step.args ??= {};
  for (const [a, v] of Object.entries(to) as [Angle, number][]) step.args[a] = write(a, v);
}

/** The camera moves on from the view it has: a clip at the playhead, changed like any other view. */
export function moveCamera(to: Partial<Record<Angle, number>> = {}) {
  const { values } = cameraAt(getState().doc, getState().time);
  const step: Step = { id: uid('s'), kind: 'call', method: 'move_camera', args: {} };
  for (const a of ['phi', 'theta'] as Angle[]) step.args![a] = write(a, to[a] ?? values[a] ?? START[a]);
  if (to.zoom !== undefined || values.zoom !== 1) step.args!.zoom = write('zoom', to.zoom ?? values.zoom ?? 1);
  step.args!.run_time = '2';
  updateDoc((d) => void placeStepAt(d, step));
  const at = docLayout().steps.get(step.id);
  setState({ time: frameSnap(at?.end ?? getState().time), showVideo: false });
}

/** The camera keeps turning round from the playhead, or stops there. */
export function turnCamera(on: boolean) {
  asOneEdit(() => {
    const id = addStep('call', { method: on ? 'begin_ambient_camera_rotation' : 'stop_ambient_camera_rotation' });
    if (on) updateDoc((d) => { d.timeline.find((s) => s.id === id)!.args = { rate: '0.2' }; });
  });
}

// ---------------------------------------------------------------------------- a frame that moves

/** What the scene must be to have `self.camera.frame`; null: it already has. */
export function frameBase(doc: SceneDoc): string | null | undefined {
  const base = doc.scene.base.trim();
  if (/MovingCameraScene|ZoomedScene/.test(base)) return null;
  return base === 'Scene' ? 'MovingCameraScene' : undefined; // undefined: can't have both (3D, a scene of the project)
}

function moveFrame(chain: string) {
  const base = frameBase(getState().doc);
  if (base === undefined) return toast('Only a plain scene’s camera can close in on things; a 3D scene has its own view (no selection › 3D view)');
  const a = { ...newAnim('animate', 'self.camera.frame'), chain };
  let start = getState().time;
  updateDoc((d) => {
    if (base) d.scene.base = base;
    start = placeAt(d, [a]);
  });
  setState({ time: frameSnap(start + 1), showVideo: false });
}

/** What the picture shows at the playhead: changes the move that ends there (or runs there), else adds one; at the very start, how the scene begins. */
export function framePicture(center: [number, number], width: number) {
  const { doc, time } = getState();
  const base = frameBase(doc);
  const chain = `.set(width=${fmtNum(width, 2)}).move_to(np.array([${fmtNum(center[0], 2)}, ${fmtNum(center[1], 2)}, 0]))`;
  const lay = docLayout();
  const mine = doc.timeline.flatMap((s) => [...walk(s.anims)]).find((a) => {
    const sp = lay.anims.get(a.id);
    return !a.disabled && a.cls === 'animate' && a.target === 'self.camera.frame' && sp && sp.start < time - 1e-3 && time <= sp.end + 1e-3;
  });
  if (mine) return updateDoc((d) => void (findAnim(d, mine.id)!.anim.chain = chain));
  if (time > 1e-3) return moveFrame(chain);
  updateDoc((d) => {
    if (base) d.scene.base = base;
    const first = d.timeline.find((s) => s.kind === 'play' || s.kind === 'wait' || s.target === 'self.camera.frame');
    if (first?.kind === 'apply') first.chain = chain;
    else d.timeline.unshift({ id: uid('s'), kind: 'apply', target: 'self.camera.frame', chain });
  });
}

/** The picture closes in on objects: `self.camera.frame.animate.set(width=a.width * 1.6).move_to(a)`. */
export function closeInOn(names: string[]) {
  const what = names.length === 1 ? names[0] : `VGroup(${names.join(', ')})`;
  // as wide as it needs to hold them, whichever way they are longer
  moveFrame(`.set(width=max(${what}.width, ${what}.height * config.aspect_ratio) * 1.6).move_to(${what})`);
}
export const showEverything = () => moveFrame('.set(width=config.frame_width).move_to(ORIGIN)');
