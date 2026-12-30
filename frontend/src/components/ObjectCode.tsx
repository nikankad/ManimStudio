import { useEffect, useRef, useState } from 'react';
import { api, type CodeSpan } from '../api';
import { getState, projectEpoch, setState, toast, updateDoc, useStore } from '../store';
import { CodeArea } from './CodeArea';

/** Where one element's code is in the whole file, as whole lines. */
interface Piece { from: number; to: number; indent: string; text: string; code: string }

function pieceOf(code: string, spans: CodeSpan[] | undefined): Piece | null {
  if (!spans?.length) return null;
  const lines = code.split('\n');
  const from = Math.min(...spans.map((s) => s[0])) - 1;
  const to = Math.max(...spans.map((s) => s[2]));
  const own = lines.slice(from, to);
  const indent = own[0]?.match(/^\s*/)?.[0] ?? '';
  return { from, to, indent, code, text: own.map((l) => (l.startsWith(indent) ? l.slice(indent.length) : l)).join('\n') };
}

/** The code that makes an object, edited where it is: anything Python can say, read back into its settings. */
export function ObjectCode({ id }: { id: string }) {
  const doc = useStore((s) => s.doc);
  const [open, setOpen] = useState(false);
  const [piece, setPiece] = useState<Piece | null>(null);
  const [text, setText] = useState('');
  const [error, setError] = useState('');
  const edited = !!piece && text !== piece.text;
  const editing = useRef(false);
  editing.current = edited;

  useEffect(() => {
    if (!open) return;
    let live = true;
    const t = setTimeout(() => {
      api.code(doc).then((r) => {
        const p = pieceOf(r.code, r.spans?.[id]);
        if (!live || editing.current) return;
        setPiece(p);
        setText(p?.text ?? '');
      }).catch(() => undefined);
    }, 80);
    return () => { live = false; clearTimeout(t); };
  }, [doc, id, open]);

  const apply = async () => {
    if (!piece) return;
    const base = getState().doc;
    const opened = projectEpoch();
    const name = base.objects.find((o) => o.id === id)?.name;
    try {
      // the rest of the file as it is now: something else may have changed since this was shown
      const now = await api.code(base);
      const p = pieceOf(now.code, now.spans?.[id]);
      if (!p) return setError('Its code is no longer there');
      const lines = p.code.split('\n');

      lines.splice(p.from, p.to - p.from, ...text.trimEnd().split('\n').map((l) => (l ? p.indent + l : l)));
      const res = await api.importCode(lines.join('\n'), base, base.scene.name);
      if (projectEpoch() !== opened || getState().doc !== base) return setError('The scene changed meanwhile: apply it again');
      if (!res.ok) return setError(`${res.error}${res.line ? ` (line ${res.line - p.from})` : ''}`);
      setError('');
      editing.current = false;
      setPiece({ ...p, text }); // what it became arrives with the new document
      updateDoc((d) => {
        for (const k of Object.keys(d)) delete (d as unknown as Record<string, unknown>)[k];
        Object.assign(d, res.doc);
      });
      const same = res.doc.objects.find((o) => o.id === id) ?? res.doc.objects.find((o) => o.name === name);
      if (same) setState({ selection: { kind: 'object', id: same.id } });
      else toast(`${name ?? 'The object'} is no longer made by this code`);
    } catch (e) {
      setError(String(e).replace(/^Error: /, ''));
    }
  };

  return (
    <div className="object-code">
      <button className="ghost small" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? '▾' : '▸'} Edit its code</button>
      {open && piece && (
        <div onKeyDown={(e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void apply(); } }}>
          <CodeArea value={text} minLines={1} onChange={(v) => { setText(v); setError(''); }} />
          {error && <p className="warn small" role="alert">{error}</p>}
          <div className="row">
            <button className="primary small" disabled={!edited} onClick={() => void apply()}>Apply</button>
            <button className="ghost small" disabled={!edited} onClick={() => { setText(piece.text); setError(''); }}>Undo typing</button>
          </div>
        </div>
      )}
      {open && !piece && <p className="muted small">Its code can’t be shown while the scene has an error.</p>}
    </div>
  );
}
