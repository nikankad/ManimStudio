import { useEffect, useRef, useState } from 'react';
import { askPath } from '../api';
import { pyQuote } from '../pyparse';
import { addStep, getState, sceneCalls, selectedObjectIds, updateDoc, useStore, wrapInBlock } from '../store';
import { findStep } from '../timeline';

const objNames = () => selectedObjectIds().map((id) => getState().doc.objects.find((o) => o.id === id)?.name ?? '').filter(Boolean);

// Scene methods worth naming in words; the rest are in the list under them, by their manim name.
const CALLS: [string, string, string][] = [
  ['move_camera', 'Move the camera', 'Turn, tilt or zoom the 3D camera'],
  ['add_sound', 'Sound', 'Play a sound file from here'],
  ['add_subcaption', 'Subtitle', 'A caption saved beside the video'],
  ['next_section', 'Section', 'Start a new section of the video'],
];

/** A sound file at the playhead: asks which one. */
async function addSound() {
  const file = await askPath('open', '', ['Sound (*.wav;*.mp3;*.m4a;*.ogg;*.flac;*.aac)', 'All files (*.*)'], 'Sound file path:');
  if (!file) return;
  const id = addStep('call', { method: 'add_sound' });
  updateDoc((d) => { findStep(d, id)!.args = { sound_file: pyQuote(file) }; }, 'sound');
}

/** Everything that can be put at the playhead besides an animation: what it does in words, and the manim it is. */
export function AddStep() {
  const [open, setOpen] = useState(false);
  const doc = useStore((s) => s.doc);
  const catalog = useStore((s) => s.catalog);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    box.current?.querySelector<HTMLElement>('.add-item')?.focus();
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent) {
        if (e.key !== 'Escape') return;
        e.stopPropagation();
      } else if (box.current?.contains(e.target as Node)) return;
      setOpen(false);
    };
    window.addEventListener('pointerdown', close, true);
    window.addEventListener('keydown', close, true);
    return () => { window.removeEventListener('pointerdown', close, true); window.removeEventListener('keydown', close, true); };
  }, [open]);
  const calls = open && catalog ? sceneCalls(doc) : [];
  const item = (name: string, what: string, code: string, fn: () => void) => (
    <button key={name} className="add-item" role="menuitem" aria-label={name} onClick={() => { setOpen(false); fn(); }}>
      <b>{name}</b><code>{code}</code><span>{what}</span>
    </button>
  );
  const rest = calls.filter((m) => !CALLS.some(([c]) => c === m));
  return (
    <div className="add-step" ref={box} onKeyDown={(e) => {
      if (!open || !['ArrowDown', 'ArrowUp'].includes(e.key) || e.target instanceof HTMLSelectElement) return;
      e.preventDefault();
      const all = [...box.current!.querySelectorAll<HTMLElement>('.add-item')];
      all[(all.indexOf(document.activeElement as HTMLElement) + (e.key === 'ArrowDown' ? 1 : -1) + all.length) % all.length]?.focus();
    }}>
      <button className={`ghost small ${open ? 'on' : ''}`} aria-haspopup="menu" aria-expanded={open} title="Add anything else at the playhead: show or hide without an animation, change an object, loops, sounds, sections, code…" onClick={() => setOpen(!open)}>+ Step ▾</button>
      {open && (
        <div className="add-menu" role="menu">
          <div className="menu-head">Objects, without an animation</div>
          {item('Show', 'Appears at once', 'self.add', () => addStep('add', { targets: objNames() }))}
          {item('Hide', 'Disappears at once', 'self.remove', () => addStep('remove', { targets: objNames() }))}
          {item('Change', 'Moves, recolors… at once', 'x.set_color(…)', () => addStep('apply', { target: objNames()[0] }))}
          {item('Uncouple', 'Stops following what it is connected to', 'free', () => addStep('uncouple', { targets: objNames() }))}
          {item('Couple', 'Follows it again', 'follow', () => addStep('couple', { targets: objNames() }))}
          <div className="menu-head">Logic</div>
          {item('Repeat', 'Loops the selected clips, or an empty loop', 'for i in …', () => { const sel = getState().selection; wrapInBlock(sel?.kind === 'clips' ? sel.ids : []); })}
          {item('Value', 'A number or list later steps use', 'k = 2', () => addStep('assign'))}
          {item('Code', 'Any manim code', 'python', () => addStep('code'))}
          <div className="menu-head">The scene</div>
          {CALLS.filter(([m]) => calls.includes(m)).map(([m, name, what]) => item(name, what, `self.${m}`, () => (m === 'add_sound' ? addSound() : addStep('call', { method: m }))))}
          {rest.length > 0 && (
            <select className="inline scene-call" value="" aria-label="Another scene method" title="Call another method of the scene at the playhead"
              onChange={(e) => { if (e.target.value) { addStep('call', { method: e.target.value }); setOpen(false); } }}>
              <option value="">More: self.…</option>
              {rest.map((m) => <option key={m} value={m}>self.{m}(…)</option>)}
            </select>
          )}
        </div>
      )}
    </div>
  );
}
