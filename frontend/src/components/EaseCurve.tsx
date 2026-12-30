import { useRef } from 'react';
import { drawnEase, ratePath } from './rates';

const W = 220, H = 120, LOW = -0.5, HIGH = 1.5; // the heights shown: easings can go below the start and past the end

const PRESETS: [string, number[]][] = [['Ease', [0, 0, 1, 1]], ['Overshoot', [0, 0.2, 1.8, 1]], ['Wind up', [0, -0.8, 0.8, 1]], ['There and back', [0, 1.33, 1.33, 0]]];

/** An easing curve drawn by hand: time across, how far it has got up. Written as manim's own `bezier([…])`. */
export function EaseCurve({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const svg = useRef<SVGSVGElement>(null);
  const held = useRef<number | null>(null);
  const ys = drawnEase(value);
  if (!ys) return null;
  const n = ys.length - 1;
  const y = (v: number) => ((HIGH - v) / (HIGH - LOW)) * H;
  const write = (vs: number[]) => onChange(`bezier([${vs.map((v) => String(Math.round(v * 100) / 100)).join(', ')}])`);
  const set = (i: number, v: number) => write(ys.map((x, k) => (k === i ? Math.max(LOW, Math.min(HIGH, Math.abs(v - Math.round(v)) < 0.03 ? Math.round(v) : v)) : x)));
  const move = (e: React.PointerEvent) => {
    if (held.current === null) return;
    const r = svg.current!.getBoundingClientRect();
    set(held.current, HIGH - ((e.clientY - r.top) / r.height) * (HIGH - LOW));
  };
  return (
    <div className="ease-curve">
      <svg ref={svg} viewBox={`0 0 ${W} ${H}`} role="group" aria-label="Easing curve" onPointerMove={move} onPointerUp={() => { held.current = null; }}>
        <line className="axis" x1={0} x2={W} y1={y(0)} y2={y(0)} />
        <line className="axis" x1={0} x2={W} y1={y(1)} y2={y(1)} />
        <polyline className="pull" points={ys.map((v, i) => `${(i / n) * W},${y(v)}`).join(' ')} />
        <g transform={`translate(0 ${y(1)})`}><path className="curve" d={ratePath(value, W, y(0) - y(1))} /></g>
        {ys.map((v, i) => i > 0 && (
          <circle key={i} cx={(i / n) * W} cy={y(v)} r={6} tabIndex={0} role="slider" aria-label={i === n ? 'Where it ends' : `Pull ${i}`} aria-valuemin={LOW} aria-valuemax={HIGH} aria-valuenow={v}
            onPointerDown={(e) => { held.current = i; svg.current!.setPointerCapture(e.pointerId); }}
            onKeyDown={(e) => { const by = e.key === 'ArrowUp' ? 0.05 : e.key === 'ArrowDown' ? -0.05 : 0; if (by) { e.preventDefault(); e.stopPropagation(); set(i, v + by); } }} />
        ))}
      </svg>
      <div className="chips">
        {PRESETS.map(([name, vs]) => <button key={name} className="chip" onClick={() => write(vs)}>{name}</button>)}
        <button className="chip" title="One more point to pull it with" disabled={n >= 8} onClick={() => write([...Array(n + 2)].map((_, i) => (i === 0 ? ys[0] : i > n ? ys[n] : (i / (n + 1)) * ys[i - 1] + (1 - i / (n + 1)) * ys[i])))}>+ point</button>
        <button className="chip" disabled={n < 3} onClick={() => write([...ys.slice(0, n - 1), ys[n]])}>− point</button>
      </div>
    </div>
  );
}
