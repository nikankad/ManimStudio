import { useEffect, useMemo, useReducer, useState } from 'react';
import { docLayout, getState, selectClips, timecode, useStore } from '../store';
import { cutSound, moveSound, readable, recordVoice, soundInfo, sounds, timeToSpeech, trimSound, watchSounds, type Sound } from '../sound';
import type { SceneDoc, SoundInfo, Step } from '../types';
import type { Layout } from '../timeline';

export const SOUND_ROW = 40; // a sound track's height

/** Redraw when a sound file has been read. */
export function useSoundFiles() {
  const [, again] = useReducer((n: number) => n + 1, 0);
  useEffect(() => watchSounds(again), []);
}

/** The scene's sounds, each on the first sound track that is free while it plays. */
export function placeSounds(doc: SceneDoc, lay: Layout): { snd: Sound; row: number; info: SoundInfo | null; error?: string }[] {
  const ends: number[] = [];
  return sounds(doc, lay).sort((a, b) => a.at - b.at).map((snd) => {
    const i = soundInfo(snd.file);
    const info = readable(i);
    const end = snd.at + Math.max(0.3, info?.duration ?? 1);
    let row = ends.findIndex((e) => e <= snd.at + 1e-6);
    if (row < 0) row = ends.length;
    ends[row] = end;
    return { snd, row, info, error: i && 'error' in i ? i.error : undefined };
  });
}

/** A waveform as a filled shape, `per` seconds a point. */
function wave(info: SoundInfo, w: number, h: number): string {
  const n = Math.max(2, Math.min(info.peaks.length, Math.round(w / 2)));
  const top: string[] = [], low: string[] = [];
  for (let i = 0; i < n; i++) {
    const a = Math.floor((i / n) * info.peaks.length), b = Math.max(a + 1, Math.floor(((i + 1) / n) * info.peaks.length));
    let v = 0;
    for (let k = a; k < b; k++) v = Math.max(v, info.peaks[k] ?? 0);
    const x = ((i / (n - 1)) * w).toFixed(1), y = Math.max(0.5, Math.sqrt(v) * (h / 2 - 2));
    top.push(`${x},${(h / 2 - y).toFixed(1)}`);
    low.unshift(`${x},${(h / 2 + y).toFixed(1)}`);
  }
  return `M${top.join('L')}L${low.join('L')}Z`;
}

const nameOf = (s: Sound) => s.file?.split(/[\\/]/).pop() ?? 'Sound';

export function SoundClip({ placed: { snd, info, error }, top, x, pps, laneW, snap, onGuide }: {
  placed: ReturnType<typeof placeSounds>[number]; top: number; x: (t: number) => number; pps: number; laneW: number;
  snap: (t: number) => { v: number; guide: number | null }; onGuide: (t: number | null) => void;
}) {
  const selected = useStore((s) => s.selection?.kind === 'clips' && s.selection.ids.includes(snd.step.id));
  const [live, setLive] = useState<{ at: number; from: number; to: number } | null>(null);
  const length = info?.duration ?? 1;
  const whole = info?.whole ?? { from: 0, to: length, duration: length };
  const now = live ?? { at: snd.at, from: whole.from, to: whole.to };
  const left = x(now.at), w = Math.max(6, (now.to - now.from) * pps);
  const full = (whole.to - whole.from) * pps;
  const path = useMemo(() => (info ? wave(info, full, SOUND_ROW - 6) : ''), [info, full]);
  if (left > laneW + 40 || left + w < -40) return null;

  const start = (e: React.PointerEvent, mode: 'move' | 'in' | 'out') => {
    if (e.button !== 0) return;
    e.stopPropagation();
    selectClips(e.shiftKey && getState().selection?.kind === 'clips' ? [...new Set([...(getState().selection as { ids: string[] }).ids, snd.step.id])] : [snd.step.id]);
    const x0 = e.clientX, from = { at: snd.at, from: whole.from, to: whole.to };
    let next = from;
    const move = (ev: PointerEvent) => {
      const dt = (ev.clientX - x0) / pps;
      if (Math.abs(ev.clientX - x0) < 3 && next === from) return;
      if (mode === 'move') {
        // its start or its end meets something
        const a = snap(Math.max(0, from.at + dt)), b = snap(Math.max(0, from.at + dt) + length);
        const at = a.guide === null && b.guide !== null ? Math.max(0, b.v - length) : a.v;
        onGuide(a.guide ?? b.guide);
        next = { ...from, at };
      } else if (info) {
        const edge = snap(mode === 'in' ? from.at + dt : from.at + length + dt);
        onGuide(edge.guide);
        if (mode === 'in') {
          const by = Math.min(length - 0.05, Math.max(-from.from, -from.at, edge.v - from.at));
          next = { at: from.at + by, from: from.from + by, to: from.to };
        } else next = { ...from, to: Math.min(whole.duration, Math.max(from.from + 0.05, from.from + edge.v - from.at)) };
      }
      setLive(next);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', () => {
      window.removeEventListener('pointermove', move);
      onGuide(null);
      if (next === from) return setLive(null);
      if (mode === 'move') { moveSound(snd, next.at); setLive(null); }
      else void trimSound(snd, next.from, next.to).then(() => setLive(null));
    }, { once: true });
  };
  return (
    <div className={`sound-clip ${selected ? 'sel' : ''} ${error ? 'err' : ''}`} role="button" tabIndex={0} aria-pressed={selected}
      style={{ left, width: w, top: top + 3, height: SOUND_ROW - 6 }}
      aria-label={`Sound ${nameOf(snd)}, ${timecode(now.at)} to ${timecode(now.at + now.to - now.from)}`}
      title={error ?? `${nameOf(snd)}\n${timecode(now.at)} → ${timecode(now.at + now.to - now.from)}  (${(now.to - now.from).toFixed(2)}s)${info ? '\nDrag to move it, drag its ends to trim it' : snd.file ? '\nReading it…' : '\nIts file is worked out in code'}`}
      onKeyDown={(e) => { if (e.key === 'Enter' && e.target === e.currentTarget) { e.preventDefault(); selectClips([snd.step.id]); } }}
      onPointerDown={(e) => start(e, 'move')}>
      {info && (
        <svg width={full} height={SOUND_ROW - 6} style={{ left: (whole.from - now.from) * pps }} aria-hidden="true">
          <path d={path} />
          {info.phrases.length > 1 && info.phrases.map(([a], i) => <line key={i} x1={a * pps} x2={a * pps} y1={0} y2={SOUND_ROW} />)}
        </svg>
      )}
      <span className="sound-name">{nameOf(snd)}</span>
      {info && <><span className="sound-edge in" onPointerDown={(e) => start(e, 'in')} /><span className="sound-edge out" onPointerDown={(e) => start(e, 'out')} /></>}
    </div>
  );
}

/** What can be done with a sound: cut it, time the animations to it. */
export function SoundSection({ step }: { step: Step }) {
  useSoundFiles();
  const time = useStore((s) => s.time);
  const doc = useStore((s) => s.doc);
  const lay = docLayout(doc);
  const snd = sounds(doc, lay).find((s) => s.step.id === step.id);
  if (!snd) return null;
  const i = soundInfo(snd.file), info = readable(i);
  const over = info && time > snd.at + 0.02 && time < snd.at + info.duration - 0.02;
  const past = info ? snd.at + info.duration - lay.end : 0;
  return (
    <section>
      <h4>Sound</h4>
      {!snd.file ? <p className="muted small">Choose a file below: it plays from here. You see and hear it on the timeline.</p>
        : i && 'error' in i ? <p className="err-text small">{i.error}</p>
        : !info ? <p className="muted small">Reading it…</p>
        : (
          <>
            <p className="muted small">{info.duration.toFixed(2)}s from {timecode(snd.at)}{info.whole ? `, seconds ${info.whole.from}–${info.whole.to} of ${info.whole.file}` : ''}{info.phrases.length > 1 ? `. ${info.phrases.length} phrases, marked where each begins` : ''}.</p>
            <div className="chips">
              <button className="chip" disabled={!over} title={over ? 'Two sounds from here' : 'Put the playhead over the sound first'} onClick={() => void cutSound(snd, time)}>Cut at the playhead</button>
              <button className="chip" disabled={!info.phrases.length} title="Each animation after this sound begins with its next phrase: the pauses between them are set to fit" onClick={() => timeToSpeech(snd)}>Time the animations to it</button>
              {info.whole && <button className="chip" onClick={() => void trimSound(snd, 0, info.whole!.duration)}>Use all of it</button>}
            </div>
            {past > 0.05 && <p className="muted small">It plays {past.toFixed(1)}s longer than the scene: add a pause at the end so the picture stays.</p>}
          </>
        )}
    </section>
  );
}

/** Shown while the microphone is being recorded. */
export function VoiceButton() {
  const on = useStore((s) => s.voice);
  const time = useStore((s) => s.time);
  const [begun, setBegun] = useState(0);
  const [, tick] = useReducer((n: number) => n + 1, 0);
  useEffect(() => {
    if (!on) return;
    setBegun(performance.now());
    const id = setInterval(tick, 200);
    return () => clearInterval(id);
  }, [on]);
  return (
    <button className={`ghost small voice ${on ? 'on' : ''}`} aria-pressed={on} onClick={() => void recordVoice()}
      title={on ? 'Stop: what was said is added at the time it began' : `Record a voice-over from ${timecode(time)} while the scene plays: self.add_sound(…)`}>
      {on ? `■ Stop ${((performance.now() - begun) / 1000).toFixed(0)}s` : '● Voice'}
    </button>
  );
}
