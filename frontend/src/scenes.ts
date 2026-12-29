// A project is a whole video: every scene of the manim file, in order. The document is the scene being edited;
// doc.scenes holds the others and doc.scene_at says how many come before it (mathengine/project.py).

import { getState, showScene, toast, updateDoc } from './store';
import type { SceneDoc, ScenePart } from './types';
import { keys } from './keys';

const part = (d: SceneDoc | ScenePart): ScenePart => ({ scene: d.scene, objects: d.objects, timeline: d.timeline, markers: d.markers });

export function sceneAt(doc: SceneDoc): number {
  const n = doc.scenes?.length ?? 0;
  return Math.min(Math.max(doc.scene_at ?? n, 0), n);
}

/** Every scene of the project, in the file's order. */
export function sceneParts(doc: SceneDoc): ScenePart[] {
  const out = [...(doc.scenes ?? [])];
  out.splice(sceneAt(doc), 0, part(doc));
  return out;
}

export const sceneNames = (doc: SceneDoc) => sceneParts(doc).map((s) => s.scene.name);

/** Make `parts` the project's scenes, editing the one at `at`. */
function setScenes(d: SceneDoc, parts: ScenePart[], at: number) {
  Object.assign(d, part(parts[at]));
  if (parts.length > 1) {
    d.scenes = parts.filter((_, i) => i !== at);
    d.scene_at = at;
    d.version = 5;
  } else {
    delete d.scenes;
    delete d.scene_at;
    d.version = 4;
  }
}

/** Edit another scene. This isn't a change to the project: no undo step, nothing to save. */
export function switchScene(to: number | string) {
  const doc = getState().doc;
  const parts = sceneParts(doc);
  const at = typeof to === 'string' ? parts.findIndex((s) => s.scene.name === to) : to;
  if (at < 0 || at >= parts.length || at === sceneAt(doc)) return;
  const next = { ...doc };
  setScenes(next, parts, at);
  showScene(next);
}

export const stepScene = (by: number) => switchScene(sceneAt(getState().doc) + by);

function uniqueScene(names: string[], base: string): string {
  if (!names.includes(base)) return base;
  const stem = base.replace(/\d+$/, '');
  for (let i = 2; ; i++) if (!names.includes(stem + i)) return stem + i;
}

/** The scenes changed: edit the document as one undo step, then show the scene now being edited. */
function editScenes(fn: (parts: ScenePart[], d: SceneDoc) => number) {
  updateDoc((d) => {
    const parts = sceneParts(d);
    const at = fn(parts, d);
    setScenes(d, parts, at);
  });
}

/** A new empty scene after the one being edited. */
export function addScene() {
  editScenes((parts, d) => {
    const at = sceneAt(d) + 1;
    parts.splice(at, 0, { scene: { name: uniqueScene(parts.map((p) => p.scene.name), `Scene${parts.length + 1}`), base: 'Scene' }, objects: [], timeline: [], markers: [] });
    return at;
  });
}

export function duplicateScene(i: number) {
  editScenes((parts) => {
    const copy = structuredClone(parts[i]);
    copy.scene.name = uniqueScene(parts.map((p) => p.scene.name), `${copy.scene.name}Copy`);
    delete copy.scene.above; // (what the original needs is written above it already)
    parts.splice(i + 1, 0, copy);
    return i + 1;
  });
}

const bases = (p: ScenePart) => p.scene.base.split(',').map((b) => b.trim());

/** Rename a scene (and the scenes made from it). Returns what is wrong with the name, if anything. */
export function renameScene(i: number, name: string): string | null {
  const parts = sceneParts(getState().doc);
  const old = parts[i].scene.name;
  if (name === old) return null;
  if (!/^[A-Za-z_]\w*$/.test(name)) return 'A scene’s name is a Python class name: letters, digits and _, not starting with a digit';
  if (parts.some((p) => p.scene.name === name)) return `There is already a scene called ${name}`;
  editScenes((ps, d) => {
    ps[i].scene.name = name;
    for (const p of ps) p.scene.base = bases(p).map((b) => (b === old ? name : b)).join(', ');
    return sceneAt(d);
  });
  return null;
}

const joinCode = (...texts: (string | undefined)[]) => texts.map((t) => (t ?? '').replace(/^\n+|\s+$/g, '')).filter(Boolean).join('\n\n\n');

export function deleteScene(i: number) {
  const parts = sceneParts(getState().doc);
  if (parts.length < 2) return;
  const { name } = parts[i].scene;
  const child = parts.find((p, k) => k !== i && bases(p).includes(name));
  if (child) return toast(`${child.scene.name} is made from ${name}, so ${name} can’t be deleted before it`);
  editScenes((ps, d) => {
    const at = sceneAt(d);
    const [gone] = ps.splice(i, 1);
    const above = joinCode(gone.scene.above); // code written above it stays in the file: other scenes may use it
    if (above) {
      if (i === 0) d.header = `${joinCode(d.header, above)}\n`;
      else if (ps[i]) ps[i].scene.above = `\n\n${joinCode(above, ps[i].scene.above)}\n\n`;
      else d.footer = `${joinCode(above, d.footer)}\n`;
    }
    if (i === 0) hoist(ps, d);
    return at > i || at >= ps.length ? at - 1 : at;
  });
  toast(`Deleted ${name}. ${keys('⌘Z')} brings it back`);
}

/** The first scene has nothing before it but the file's header, so code written above it is header code. */
function hoist(ps: ScenePart[], d: SceneDoc) {
  const above = joinCode(ps[0].scene.above);
  delete ps[0].scene.above;
  if (above) d.header = `${joinCode(d.header, above)}\n`;
}

/** Move a scene to another place in the video. */
export function moveScene(from: number, to: number) {
  const parts = sceneParts(getState().doc);
  to = Math.max(0, Math.min(parts.length - 1, to));
  if (from === to) return;
  const order = [...parts];
  order.splice(to, 0, ...order.splice(from, 1));
  const names = order.map((p) => p.scene.name);
  const wrong = order.find((p, i) => bases(p).some((b) => names.indexOf(b) > i));
  if (wrong) return toast(`${wrong.scene.name} is made from ${bases(wrong).find((b) => names.includes(b))}, which has to come before it`);
  editScenes((ps, d) => {
    const editing = ps[sceneAt(d)];
    ps.splice(to, 0, ...ps.splice(from, 1));
    hoist(ps, d);
    return ps.indexOf(editing);
  });
}
