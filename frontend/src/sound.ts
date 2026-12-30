import { api } from './api';
import { fmtNum, pyQuote, pyString } from './pyparse';
import { addStep, asOneEdit, docLayout, getState, setPlaying, setState, subscribe, toast, updateDoc, uid } from './store';
import { findStep, literal, numSrc, type Layout } from './timeline';
import type { SceneDoc, SoundInfo, Step } from './types';

/** A sound on the timeline: `self.add_sound(file, time_offset=…, gain=…)`, as often as it plays. */
export interface Sound {
  step: Step;
  file: string | null; // null: worked out in code, so only manim knows
  base: number; // when its step is reached
  at: number; // when it starts
  gain: number; // decibels
}

const fileOf = (s: Step) => pyString(s.args?.sound_file ?? s.args?.['*'] ?? '') ?? null;

export function sounds(doc: SceneDoc, lay: Layout): Sound[] {
  return doc.timeline.flatMap((step) => {
    if (step.kind !== 'call' || step.method !== 'add_sound' || step.disabled) return [];
    const sp = lay.steps.get(step.id);
    if (!sp || sp.skipped) return [];
    const offset = literal(step.args?.time_offset ?? '0') ?? 0, gain = literal(step.args?.gain ?? '0') ?? 0;
    return [...(sp.elsewhere ? [] : [sp.start]), ...(sp.iters ?? []).map((i) => i.start)].map((base) => ({ step, file: fileOf(step), base, at: Math.max(0, base + offset), gain }));
  });
}

// what is known of each file: its waveform, or why it can't be read
const known = new Map<string, SoundInfo | { error: string } | null>();
const listeners = new Set<() => void>();
export const watchSounds = (fn: () => void) => { listeners.add(fn); return () => void listeners.delete(fn); };

/** A sound file's length and waveform; undefined until it has been read. */
export function soundInfo(file: string | null): SoundInfo | { error: string } | undefined {
  if (!file) return undefined;
  if (!known.has(file)) {
    known.set(file, null);
    api.sound(file).then((i) => known.set(file, i), (e) => known.set(file, { error: String(e.message ?? e) })).then(() => listeners.forEach((f) => f()));
  }
  return known.get(file) ?? undefined;
}
export const readable = (i: SoundInfo | { error: string } | undefined): SoundInfo | null => (i && 'duration' in i ? i : null);

/** Look again at the files that couldn't be read (the project moved, or was saved beside them). */
export function forgetSounds() {
  for (const [f, i] of known) if (i && 'error' in i) known.delete(f);
}

// ---------------------------------------------------------------- hearing them in the quick preview

const players = new Map<string, HTMLAudioElement>(); // by step and occurrence

function hear() {
  const s = getState();
  const on = new Set<string>();
  if (s.playing && !s.showVideo) { // (manim's own video has them in it)
    sounds(s.doc, docLayout()).forEach((snd, i) => {
      const info = readable(soundInfo(snd.file));
      const t = s.time - snd.at;
      if (!info || t < 0 || t >= info.duration) return;
      const key = `${snd.step.id}:${i}:${snd.file}`;
      on.add(key);
      let el = players.get(key);
      if (!el) players.set(key, (el = new Audio(api.soundUrl(snd.file!))));
      el.volume = Math.min(1, 10 ** (snd.gain / 20));
      if (el.paused || Math.abs(el.currentTime - t) > 0.2) {
        el.currentTime = t;
        void el.play().catch(() => undefined);
      }
    });
  }
  for (const [key, el] of players) if (!on.has(key)) { el.pause(); players.delete(key); }
}
subscribe(hear);

// ---------------------------------------------------------------- changing them

const setOffset = (s: Step, by: number) => {
  s.args = { ...s.args };
  const v = Math.round(by * 1000) / 1000;
  if (v) s.args.time_offset = numSrc(v);
  else delete s.args.time_offset;
};

/** Make it start at `t`: `time_offset` says how far that is from its step. */
export function moveSound(snd: Sound, t: number) {
  updateDoc((d) => { const s = findStep(d, snd.step.id); if (s) setOffset(s, Math.max(0, t) - snd.base); });
}

const setFile = (s: Step, file: string) => {
  s.args = { ...s.args };
  s.args[s.args.sound_file !== undefined || s.args['*'] === undefined ? 'sound_file' : '*'] = pyQuote(file);
};

/** Keep only `from`–`to` seconds of it (of the whole sound, when it is already a part): the part is a file of its own. */
export async function trimSound(snd: Sound, from: number, to: number) {
  const info = readable(soundInfo(snd.file));
  if (!info || !snd.file) return;
  const had = info.whole?.from ?? 0;
  try {
    const { file } = await api.trimSound(snd.file, from, to);
    updateDoc((d) => {
      const s = findStep(d, snd.step.id);
      if (!s) return;
      setFile(s, file);
      setOffset(s, Math.max(0, snd.at + from - had) - snd.base);
    });
  } catch (e) { toast(String((e as Error).message ?? e)); }
}

/** Two sounds where there was one, parted at the time `t`. */
export async function cutSound(snd: Sound, t: number) {
  const info = readable(soundInfo(snd.file));
  if (!info || !snd.file) return;
  const start = info.whole?.from ?? 0, cut = start + t - snd.at, end = start + info.duration;
  if (cut <= start + 0.02 || cut >= end - 0.02) return toast('Put the playhead over the sound, where to cut it');
  try {
    const [a, b] = [await api.trimSound(snd.file, start, cut), await api.trimSound(snd.file, cut, end)];
    updateDoc((d) => {
      const i = d.timeline.findIndex((s) => s.id === snd.step.id);
      if (i < 0) return;
      const second: Step = { ...structuredClone(d.timeline[i]), id: uid('s') };
      setFile(d.timeline[i], a.file);
      setFile(second, b.file);
      setOffset(second, t - snd.base);
      d.timeline.splice(i + 1, 0, second);
    });
  } catch (e) { toast(String((e as Error).message ?? e)); }
}

/**
 * Time the animations to what is said: each self.play after the sound begins with the next phrase, by the pause before
 * it. One that is still running when its phrase begins keeps its length, and the next follows it at once.
 */
export function timeToSpeech(snd: Sound) {
  const info = readable(soundInfo(snd.file));
  if (!info?.phrases.length) return toast('No pauses between words were found in this sound');
  const lay = docLayout();
  let fitted = 0, late = 0;
  updateDoc((d) => {
    const from = d.timeline.findIndex((s) => s.id === snd.step.id);
    let depth = 0, end = snd.base, pause: Step[] = [];
    const out = d.timeline.slice(0, from + 1);
    for (const s of d.timeline.slice(from + 1)) {
      if (s.kind === 'block') depth++;
      if (s.kind === 'end') depth--;
      const sp = lay.steps.get(s.id);
      if (depth || s.kind === 'block' || s.kind === 'end' || s.disabled) {
        end += !depth && s.kind === 'end' ? blockTime(lay, s.id) : 0;
        pause.forEach((w) => (end += (lay.steps.get(w.id)?.end ?? 0) - (lay.steps.get(w.id)?.start ?? 0)));
        pause = [];
      } else if (s.kind === 'wait' && fitted < info.phrases.length) pause.push(s);
      else if (s.kind === 'play' && fitted < info.phrases.length) {
        const gap = Math.round((snd.at + info.phrases[fitted++][0] - end) * 100) / 100;
        for (const w of pause) out.splice(out.indexOf(w), 1);
        if (gap > 0.01) {
          const wait = pause.find((w) => !w.comment) ?? { id: uid('s'), kind: 'wait' as const };
          wait.args = { ...wait.args, duration: fmtNum(gap, 2) };
          delete wait.args['*'];
          out.push(wait);
          end += gap;
        } else if (gap < -0.01) late++;
        pause = [];
      }
      out.push(s);
      if (s.kind !== 'wait' && s.kind !== 'block' && s.kind !== 'end' && !depth && sp) end += sp.end - sp.start;
    }
    d.timeline = out;
  });
  toast(fitted ? `${fitted} animation${fitted === 1 ? ' starts' : 's start'} with what is said${late ? `; ${late} had no room, so shorten what comes before` : ''}` : 'There is no animation after this sound to time');
}
const blockTime = (lay: Layout, end: string) => { const b = lay.blocks.find((x) => x.endId === end); return b ? b.end - b.start : 0; };

// ---------------------------------------------------------------- a voice-over

let recorder: MediaRecorder | null = null;
let begun = 0;

/** Record the microphone from the playhead on, while the scene plays; `self.add_sound` puts it there when it stops. */
export async function recordVoice() {
  if (recorder) return recorder.stop();
  let stream: MediaStream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch {
    return toast('The microphone can’t be used here. Record with another app, then add the file with + Step › Sound');
  }
  const pieces: Blob[] = [];
  recorder = new MediaRecorder(stream);
  recorder.ondataavailable = (e) => { if (e.data.size) pieces.push(e.data); };
  recorder.onstop = async () => {
    stream.getTracks().forEach((t) => t.stop());
    recorder = null;
    setPlaying(false);
    setState({ voice: false });
    try {
      const bytes = new Uint8Array(await new Blob(pieces).arrayBuffer());
      let text = '';
      for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
      const { file } = await api.recordSound(btoa(text));
      asOneEdit(() => {
        const id = addStep('call', { method: 'add_sound', start: begun });
        const base = docLayout().steps.get(id)?.start ?? begun;
        updateDoc((d) => { const s = findStep(d, id)!; s.args = { sound_file: pyQuote(file) }; setOffset(s, begun - base); });
      });
      setState({ time: begun });
    } catch (e) { toast(String((e as Error).message ?? e)); }
  };
  begun = getState().time;
  recorder.start();
  setState({ voice: true, showVideo: false });
  setPlaying(true);
}
