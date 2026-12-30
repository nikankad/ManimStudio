import { useEffect, useRef, useState } from 'react';
import { closeInside, setState, toast, useStore } from '../store';
import { addScene, deleteScene, duplicateScene, moveScene, renameScene, sceneAt, sceneParts, switchScene } from '../scenes';

/** The video's scenes, in order, as the timeline's tabs: click one to edit it. */
export function SceneTabs() {
  const doc = useStore((s) => s.doc);
  const inside = useStore((s) => s.inside);
  const parts = sceneParts(doc);
  const at = sceneAt(doc);
  const [naming, setNaming] = useState<number | null>(null);
  const [menu, setMenu] = useState<{ i: number; x: number; y: number } | null>(null);
  const [drag, setDrag] = useState<{ from: number; to: number } | null>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    box.current?.querySelector('.seq-tab.on')?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
  }, [doc.scene.name]);
  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    window.addEventListener('pointerdown', close);
    window.addEventListener('blur', close);
    return () => { window.removeEventListener('pointerdown', close); window.removeEventListener('blur', close); };
  }, [menu]);

  const rename = (i: number, name: string) => {
    setNaming(null);
    const wrong = renameScene(i, name.trim());
    if (wrong) toast(wrong);
  };
  // where a dragged tab would go: before the first tab whose middle is right of the pointer
  const startDrag = (e: React.PointerEvent, i: number) => {
    if (e.button !== 0 || naming !== null) return;
    const x0 = e.clientX;
    let to = i, moved = false;
    const move = (ev: PointerEvent) => {
      if (!moved && Math.abs(ev.clientX - x0) < 6) return;
      moved = true;
      const mids = [...box.current!.querySelectorAll<HTMLElement>('.seq-tab')].map((el) => { const r = el.getBoundingClientRect(); return r.left + r.width / 2; });
      to = mids.filter((m, k) => k !== i && m < ev.clientX).length;
      setDrag({ from: i, to });
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      setDrag(null);
      if (moved) moveScene(i, to);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up, { once: true });
  };
  const item = (label: string, fn: () => void, off = false) => (
    <button className="menu-item" role="menuitem" disabled={off} onClick={() => { setMenu(null); fn(); }}>{label}</button>
  );

  if (inside.length) {
    const back = (keep: boolean) => void closeInside(keep).catch((e) => toast(String(e.message ?? e)));
    return (
      <div className="seq-tabs inside-bar" role="group" aria-label={`Inside ${inside[inside.length - 1].name}`}>
        <span>Inside {inside.map((x, i) => <span key={i}>{i > 0 && ' › '}<b className="mono">{x.name}</b></span>)}: what draws it, wherever it is used</span>
        <button className="primary small" title={`Back, with these changes in class ${inside[inside.length - 1].name}`} onClick={() => back(true)}>Done</button>
        <button className="ghost small" title="Back, and leave the class as it was" onClick={() => back(false)}>Discard</button>
      </div>
    );
  }
  return (
    <div className="seq-tabs">
      <div className="seq-list" ref={box} role="tablist" aria-label="Scenes">
        {parts.map((p, i) => naming === i ? (
          <input key={`name${i}`} className="seq-name" autoFocus defaultValue={p.scene.name} aria-label="Scene name" spellCheck={false}
            onFocus={(e) => e.target.select()}
            onBlur={(e) => rename(i, e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter') e.currentTarget.blur();
              else if (e.key === 'Escape') { e.stopPropagation(); setNaming(null); }
            }} />
        ) : (
          <button key={p.scene.name} role="tab" aria-selected={i === at}
            className={`seq-tab ${i === at ? 'on' : ''} ${drag?.from === i ? 'dragging' : ''} ${drag && drag.from !== i && drag.to === (i > drag.from ? i - 1 : i) && drag.to < drag.from ? 'drop-before' : ''} ${drag && drag.to > drag.from && drag.to === i ? 'drop-after' : ''}`}
            title={`${p.scene.name}: scene ${i + 1} of ${parts.length} (class ${p.scene.name}(${p.scene.base}))\nClick to edit it, double-click to rename, drag to reorder, right-click for more`}
            onPointerDown={(e) => startDrag(e, i)}
            onClick={() => switchScene(i)}
            onDoubleClick={() => setNaming(i)}
            onContextMenu={(e) => { e.preventDefault(); setMenu({ i, x: e.clientX, y: e.clientY }); }}
            onKeyDown={(e) => {
              if (e.key === 'F2') setNaming(i);
              else if (e.key === 'ArrowRight' || e.key === 'ArrowLeft') {
                e.preventDefault();
                e.stopPropagation();
                const tabs = box.current!.querySelectorAll<HTMLElement>('.seq-tab');
                tabs[(i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length]?.focus();
              }
            }}>
            {parts.length > 1 && <span className="seq-n">{i + 1}</span>}{p.scene.name}
          </button>
        ))}
      </div>
      <button className="seq-add" title="Add a scene after this one: a video is made of scenes, played one after another" aria-label="Add scene" onClick={() => addScene()}>+{parts.length === 1 ? ' Scene' : ''}</button>
      {menu && (
        <div className="menu" role="menu" style={{ left: menu.x, bottom: window.innerHeight - menu.y }} onPointerDown={(e) => e.stopPropagation()}>
          {item('Rename…', () => setNaming(menu.i))}
          {item('Duplicate', () => duplicateScene(menu.i))}
          {item('Move left', () => moveScene(menu.i, menu.i - 1), menu.i === 0)}
          {item('Move right', () => moveScene(menu.i, menu.i + 1), menu.i === parts.length - 1)}
          {item('Scene settings…', () => { switchScene(menu.i); setState({ panel: 'settings' }); })}
          <div className="menu-sep" />
          {item('Delete scene', () => deleteScene(menu.i), parts.length === 1)}
        </div>
      )}
    </div>
  );
}
