import type { Catalog, Def, DefInfo, Job, PartsResult, Repeat, RunResult, SceneDoc, Signature, Template, SoundInfo } from './types';

export interface FunctionAnalysis {
  ok: boolean;
  error: string | null;
  hint: string;
  notes: string[];
  params: string[];
  undefined: string[];
  python: string;
  normalized: string;
  discontinuities: number[];
  gap: number | null;
  undefined_intervals: [number, number][];
  y_extent: [number, number] | null;
}

export interface ValueCheck {
  ok: boolean;
  error?: string;
  hint?: string;
  params?: string[];
  python?: string; // what the math becomes in the code
  literal?: number | null;
}

/** What a line of the generated code comes from. */
export type LineKind = 'object' | 'step' | 'anim' | 'header' | 'scene'; // scene: another scene of the project, by name
export type CodeSpan = [number, number, number, number];

export type ImportResult =
  | { ok: true; doc: SceneDoc; scenes: string[]; notes: string[]; translated?: boolean } // translated: it was ManimGL code
  | { ok: false; error: string; line: number | null };

export interface EquationCheck {
  ok: boolean;
  glyphs: number[];
  error: string | null;
}

const token = document.querySelector<HTMLMetaElement>('meta[name="me-token"]')?.content ?? '';

async function post<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-MathEngine-Token': token },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error ?? res.statusText);
  return data as T;
}

async function get<T>(path: string): Promise<T> {
  const res = await fetch(path, { headers: { 'X-MathEngine-Token': token } });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error ?? res.statusText);
  return data as T;
}

export interface AppInfo {
  version: string;
  channel: 'stable' | 'nightly' | 'dev';
  commit: string;
  repository: string;
  releases: string;
}
export interface UpdateInfo extends AppInfo {
  available: boolean;
  latest?: string;
  url?: string;
}

export interface RecentProject {
  path: string;
  name: string;
  folder: string;
  opened: number | null; // seconds since the epoch
  modified: number | null;
  size: number | null; // bytes
  exists: boolean;
  thumbnail: string | null; // data URL
}
export interface Recovery {
  id: string;
  path: string | null; // the project it was a copy of (none: untitled)
  name: string;
  scene: string;
  saved: number; // seconds since the epoch
}
export interface Sample {
  id: string;
  name: string;
  description: string;
  duration: number;
  thumbnail: string | null;
}

export const api = {
  version: () => get<AppInfo>('/api/version'),
  updateCheck: () => post<UpdateInfo>('/api/update_check', {}),
  openRelease: (url: string) => post<{ ok: boolean }>('/api/open_release', { url }),
  catalog: (header: string) => post<Catalog>('/api/catalog', { header }),
  tex: () => post<{ latex: boolean; dir: string | null; hint: string }>('/api/tex', {}),
  signature: (expr: string, header: string, object_classes: Record<string, string>) =>
    post<Signature>('/api/signature', { expr, header, object_classes }),
  run: (doc: SceneDoc, t: number | null, render: boolean, width = 960) =>
    post<RunResult>('/api/run', { doc, t, render, width }),
  parts: (doc: SceneDoc, name: string, expr?: string, at?: number) => post<PartsResult>('/api/parts', { doc, name, expr, at }),
  // spans: where each element's code is, [line, col, end line, end col] (an animation: its exact expression)
  code: (doc: SceneDoc) => post<{ code: string; linemap: Record<string, [LineKind, string]>; spans?: Record<string, CodeSpan[]> }>('/api/code', { doc }),
  importCode: (code: string, base: SceneDoc | null, scene?: string) => post<ImportResult>('/api/import_code', { code, base, scene }),
  exportCode: (doc: SceneDoc, path: string) => post<{ path: string }>('/api/export_code', { doc, path }),
  render: (doc: SceneDoc, quality: string, output?: string, all = false, more: { format?: string; at?: number; clear?: boolean } = {}) => post<Job>('/api/render', { doc, quality, output, all, ...more }), // all: every scene, as one video
  job: (id: string) => get<Job>(`/api/render/${id}`),
  reveal: (id: string, how: 'show' | 'open') => post<{ ok: boolean }>('/api/reveal', { id, how }),
  cancelJob: (id: string) => get<Job>(`/api/render/${id}/cancel`),
  mediaUrl: (id: string) => `/media/${id}.mp4?token=${encodeURIComponent(token)}`,
  enterDrawing: (doc: SceneDoc, name: string, given: Record<string, string>) => post<{ doc: SceneDoc }>('/api/drawing/enter', { doc, name, given }),
  leaveDrawing: (doc: SceneDoc, name: string, inner: SceneDoc) => post<{ doc: SceneDoc }>('/api/drawing/leave', { doc, name, inner }),
  sound: (file: string) => post<SoundInfo>('/api/sound', { file }),
  trimSound: (file: string, start: number, end: number) => post<{ file: string }>('/api/sound/trim', { file, start, end }),
  recordSound: (data: string) => post<{ file: string }>('/api/sound/record', { data }),
  soundUrl: (file: string) => `/media/sound?file=${encodeURIComponent(file)}&token=${encodeURIComponent(token)}`,
  initialProject: () => get<{ doc: SceneDoc; path: string | null; home: boolean; missing?: string | null; error?: string | null; imported?: string; notes?: string[]; scenes?: string[]; translated?: boolean; recovery?: Recovery[] }>('/api/project/initial'),
  openProject: (path: string) => post<{ doc: SceneDoc; path: string | null; imported?: string; notes?: string[]; scenes?: string[]; translated?: boolean; recovery?: Recovery[] }>('/api/project/open', { path }),
  saveProject: (path: string, doc: SceneDoc) => post<{ path: string }>('/api/project/save', { path, doc }),
  home: () => get<{ recent: RecentProject[]; recovery: Recovery[] }>('/api/home'),
  samples: () => get<{ samples: Sample[] }>('/api/samples'),
  removeRecent: (path: string) => post<{ recent: RecentProject[] }>('/api/recent/remove', { path }),
  saveRecovery: (id: string, path: string | null, doc: SceneDoc) => post<{ ok: boolean }>('/api/recovery/save', { id, path, doc }),
  openRecovery: (id: string) => post<{ doc: SceneDoc; path: string | null }>('/api/recovery/open', { id }),
  clearRecovery: (id: string) => post<{ recovery: Recovery[] }>('/api/recovery/clear', { id }),
  openSample: (id: string) => post<{ doc: SceneDoc; path: null }>('/api/samples/open', { id }),
  analyzeFunction: (expr: string, params: Record<string, number>, domain: [number, number], y_range?: [number, number], defs?: Def[]) =>
    post<FunctionAnalysis>('/api/expr', { expr, params, domain, y_range, defs }),
  checkValue: (expr: string, params: string[], defs?: Def[], vars?: string[]) => post<ValueCheck>('/api/expr', { mode: 'value', expr, params, defs, vars }),
  repeatHead: (repeat: Repeat, defs: Def[] | undefined, vars: string[]) => post<{ head?: string; error?: string; hint?: string }>('/api/repeat', { repeat, defs, vars }),
  checkDefs: (defs: Def[]) => post<{ defs: Record<string, DefInfo> }>('/api/defs', { defs }),
  checkEquation: (parts: string[], ctor: string) => post<EquationCheck>('/api/check_equation', { parts, ctor }),
  constructions: () => get<{ starters: Template[]; library: Template[]; path: string }>('/api/constructions'),
  saveLibrary: (library: Template[]) => post<{ path: string }>('/api/constructions', { library }),
  prefs: () => get<{ prefs: Record<string, string> }>('/api/prefs'),
  setPref: (key: string, value: string | null) => post<{ prefs: Record<string, string> }>('/api/prefs', { key, value }),
  setTitle: (title: string, dirty: boolean) => post<{ ok: boolean }>('/api/title', { title, dirty }),
  dialog: (kind: 'open' | 'save', filename = '', types: string[] = []) =>
    post<{ path: string | null; unsupported?: boolean }>('/api/dialog', { kind, filename, types }),
};

/** Native file dialog in the desktop window, a prompt in a plain browser. */
export async function askPath(kind: 'open' | 'save', filename: string, types: string[], promptText: string): Promise<string | null> {
  const res = await api.dialog(kind, filename, types);
  if (!res.unsupported) return res.path;
  return window.prompt(promptText, filename) || null;
}
