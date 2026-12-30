import { useEffect, useRef, useState } from 'react';
import { currentActions, type Action } from '../actions';
import { FOLLOW_KINDS, geoType, graphAxes, isCoupled, isFollow, isRedraw, literal, ownsPosition, soleParam, standsAlone } from '../construct';
import { cameraAt, frameBase, framePicture, is3D, moveCamera, setCamera } from '../camera';
import { dist, dragHandle, freeShape, handlesOf, isClosed, nearestOnPath, nearestOnSegment, pathCode, shapeCenter, simplify, writeShape, type Shape } from '../geometry';
import { commitPart, previewPart, usePartNow } from '../parts';
import { onLevel, raised, seen } from '../view3d';
import { meetSnaps, type MeetSnap } from '../intersect';
import {
  addAnimation, addObject, addShape, animateParam, commitEdit, commitTransform, createLinked, deleteSelection, detachObjects, duplicateObjects, coupleObjects, uncoupleObjects, editPoints, fmt, fps,
  clearRange, playbackAt, playRange, setRangePoint, workArea,
  frameSnap, getState, previewEdit, previewTransform, requestFrame, selectedObjectIds, selectObjects, sequenceEnd, setPlaying, setPreviewWidth, setState,
  timecode, toast, toggleObjectSelection, type Center, type TransformDelta, useStore,
  selectClips, updateDoc,
} from '../store';
import { alongPath } from '../motion';
import { ScrubNumber } from './ParamField';
import { arrangedIn, rearrange, type Arranged } from '../arrange';
import type { ObjInfo, Pt, SceneDoc, SceneObject, Tool } from '../types';
import { DND_TYPE, type DragPayload } from './Library';

type Box = [number, number, number, number]; // x0, y0, x1, y1 in scene units (y up)
type Handle = 'move' | 'nw' | 'ne' | 'sw' | 'se' | 'n' | 's' | 'e' | 'w' | 'rot';

interface Drag {
  id: string;
  part?: string; // a part of it, as code
  handle: Handle;
  start: [number, number];
  center: Center;
  box: Box;
  delta: TransformDelta;
  moved: boolean;
  guides?: Guide[]; // what it lines up with, there
  arranged?: Arranged; // it is a member of a row, a column or a grid: a drag changes its place in it
}

/** A line two things share: at x (or y), from one end of it to the other. */
interface Guide { axis: 0 | 1; at: number; from: number; to: number }

/** Dragging a defining handle (endpoint, vertex, radius, interval bound…) or a constructed object. */
interface GeoDrag {
  id: string;
  handle: string;
  start: Pt;
  moved: boolean;
  last: Pt;
}

/**
 * Something the pointer snaps to. `obj` is set when it is a point object (lines drawn between points connect to them),
 * `meet` when it is where two objects cross (the point tool places their intersection there).
 */
interface Snap {
  pt: Pt;
  kind: 'point' | 'endpoint' | 'vertex' | 'center' | 'midpoint' | 'intersection' | 'curve' | 'grid' | 'free';
  obj?: string;
  curve?: { id: string; type: 'graph' | 'circle' };
  meet?: MeetSnap;
}

interface Draft {
  tool: Tool;
  points: Snap[];
}

export const TOOLS: { tool: Tool; key: string; label: string; icon: string; hint: string }[] = [
  { tool: 'select', key: '1', label: 'Select', icon: '⬚', hint: 'Select, move and edit (1). Shift-click adds to the selection; drag on empty space to select several.' },
  { tool: 'point', key: '2', label: 'Point', icon: '•', hint: 'Point (2). Click on a graph or circle to constrain the point to it, or where two lines, circles, graphs or axes cross to place their intersection.' },
  { tool: 'line', key: '3', label: 'Segment', icon: '╱', hint: 'Segment (3): click two endpoints. Endpoints on existing points connect to them.' },
  { tool: 'arrow', key: '4', label: 'Arrow', icon: '↗', hint: 'Arrow (4): click start and end.' },
  { tool: 'circle', key: '5', label: 'Circle', icon: '◯', hint: 'Circle (5): click the center, then a point on the circle.' },
  { tool: 'rect', key: '6', label: 'Rectangle', icon: '▭', hint: 'Rectangle (6): click two opposite corners.' },
  { tool: 'polygon', key: '7', label: 'Polygon', icon: '⬠', hint: 'Polygon (7): click the vertices; click the first one, double-click or press Enter to finish.' },
  { tool: 'curve', key: '8', label: 'Curve', icon: '〰', hint: 'Curve (8): click the points it goes through (double-click or Enter to finish, click the first one to close it), or hold the button and draw it by hand.' },
];
const ORBIT = { tool: 'orbit' as Tool, key: '9', label: 'Turn the view', icon: '⟲', hint: 'Turn the view (9): drag to look from elsewhere. With Record on, the camera moves there from the playhead on.' };

const FRAME = { tool: 'frame' as Tool, key: '0', label: 'Frame the picture', icon: '⛶', hint: 'Frame the picture (0): see the scene from further away and drag the camera’s frame to what it shows at the playhead.' };
/** The tools this scene has. */
const toolsOf = (doc: SceneDoc) => [...TOOLS, ...(is3D(doc) ? [ORBIT] : []), ...(frameBase(doc) !== undefined ? [FRAME] : [])];

const ENTRY_HINT: Record<Tool, string[]> = {
  select: [], point: ['x, y'], line: ['x, y of start', 'x, y of end'], arrow: ['x, y of start', 'x, y of end'],
  circle: ['x, y of center', 'radius'], rect: ['x, y of a corner', 'width, height'], polygon: ['x, y of next vertex'],
  curve: ['x, y of next point'], orbit: [], frame: [],
};

/** The preview video that failed to play (told once). */
let unplayable: string | null | undefined;

export function Viewport() {
  const doc = useStore((s) => s.doc);
  const frame = useStore((s) => s.frame);
  const selection = useStore((s) => s.selection);
  const snap = useStore((s) => s.snap);
  const record = useStore((s) => s.record);
  const video = useStore((s) => s.video);
  const showVideo = useStore((s) => s.showVideo);
  const playing = useStore((s) => s.playing);
  const time = useStore((s) => s.time);
  const tool = useStore((s) => s.tool);
  const wrapRef = useRef<HTMLDivElement>(null);
  const videoRef = useRef<HTMLVideoElement>(null);
  const [size, setSize] = useState({ w: 640, h: 360 });
  const [drag, setDrag] = useState<Drag | null>(null);
  const [geoDrag, setGeoDrag] = useState<GeoDrag | null>(null);
  const [marquee, setMarquee] = useState<{ a: Pt; b: Pt; base: string[] } | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [cursor, setCursor] = useState<Snap | null>(null);
  const [draft, setDraftState] = useState<Draft | null>(null);
  // Clicks can arrive faster than re-renders: the ref is the source of truth for the drawing in progress.
  const draftRef = useRef<Draft | null>(null);
  const strokeRef = useRef<Pt[] | null>(null); // a curve being drawn by hand
  const [stroke, setStroke] = useState<Pt[] | null>(null);
  const orbitRef = useRef<{ x: number; y: number; phi: number; theta: number; to: { phi: number; theta: number } | null } | null>(null);
  const setDraft = (d: Draft | null) => {
    draftRef.current = d;
    setDraftState(d);
  };
  const [menu, setMenu] = useState<{ x: number; y: number } | null>(null);
  const [entry, setEntry] = useState('');
  const [dropPoint, setDropPoint] = useState<[number, number] | null>(null);

  const aspect = doc.config.pixel_width / doc.config.pixel_height;

  useEffect(() => {
    const el = wrapRef.current!;
    const ro = new ResizeObserver(() => {
      const r = el.getBoundingClientRect();
      const w = Math.max(100, Math.min(r.width - 24, (r.height - 20) * aspect));
      setSize({ w, h: w / aspect });
      setPreviewWidth(Math.min(1920, Math.round((w * devicePixelRatio) / 160) * 160));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, [aspect]);

  useEffect(() => requestFrame(), [size.w]);
  useEffect(() => setFraming(null), [frame, tool]); // (drawn from there now)
  useEffect(() => { setDraft(null); if (tool !== 'curve') setState({ drawPath: null }); }, [tool]);

  // Tool shortcuts (1–9), Enter finishes a polygon or a curve, Escape cancels a drawing.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const el = e.target as HTMLElement;
      if (el.tagName === 'INPUT' || el.tagName === 'TEXTAREA' || el.tagName === 'SELECT' || e.metaKey || e.ctrlKey || e.altKey) return;
      const t = toolsOf(getState().doc).find((x) => x.key === e.key);
      if (t) {
        setState({ tool: t.tool });
        e.preventDefault();
      } else if (e.key === 'Enter' && draft?.tool === 'polygon' && draft.points.length >= 3) {
        finishPolygon(draft.points);
        e.preventDefault();
      } else if (e.key === 'Enter' && draft?.tool === 'curve' && draft.points.length >= 2) {
        finishCurve(draft.points.map((p) => p.pt));
        e.preventDefault();
      } else if (e.key === 'Escape' && (draft || getState().tool !== 'select')) {
        if (draft) setDraft(null);
        else setState({ tool: 'select' });
        e.stopPropagation();
      }
    };
    window.addEventListener('keydown', onKey, true);
    return () => window.removeEventListener('keydown', onKey, true);
  });

  // Keep the preview video in sync with the playhead.
  useEffect(() => {
    const v = videoRef.current;
    if (!v || !showVideo) return;
    if (playing) {
      if (Math.abs(v.currentTime - getState().time) > 0.25) v.currentTime = getState().time;
      v.play().catch((err: DOMException) => {
        // the video can't play here (a codec the window lacks, a file gone): play frame by frame instead
        if (err.name === 'AbortError' || !getState().playing) return;
        if (unplayable !== video?.url) toast('The preview video can’t play here, so playback shows frames as they are drawn');
        unplayable = video?.url;
        setState({ showVideo: false });
      });
      let raf = 0;
      const loop = () => {
        if (!getState().playing) return;
        // the range's end (or the video's): start over at In with Loop on, else stop there
        const p = playbackAt(v.ended ? Infinity : v.currentTime);
        if (p.wrapped) {
          v.currentTime = p.t;
          if (v.paused) void v.play().catch(() => {});
        }
        setState({ time: p.stop ? Math.min(p.t, v.duration || p.t) : p.t });
        if (p.stop) {
          v.pause();
          return setState({ playing: false, playingRange: false });
        }
        raf = requestAnimationFrame(loop);
      };
      raf = requestAnimationFrame(loop);
      return () => cancelAnimationFrame(raf);
    }
    v.pause();
  }, [playing, showVideo, video?.url]);
  useEffect(() => {
    const v = videoRef.current;
    if (v && showVideo && !playing && Math.abs(v.currentTime - time) > 0.01) v.currentTime = time;
  }, [time, playing, showVideo]);

  const shot = frame?.camera ?? { center: [0, 0] as [number, number], width: 8 * aspect, height: 8 };
  // framing the picture: seen from further away, so there is room round the frame to move it to
  const cam = tool === 'frame' ? { ...shot, width: shot.width * 2, height: shot.height * 2 } : shot;
  const view = frame?.camera?.view?.turned ? frame.camera.view : null; // a 3D scene seen from somewhere else than the front
  const toPx = (x: number, y: number): [number, number] => [
    ((x - cam.center[0]) / cam.width + 0.5) * size.w,
    (0.5 - (y - cam.center[1]) / cam.height) * size.h,
  ];
  const toScene = (px: number, py: number): [number, number] => [
    (px / size.w - 0.5) * cam.width + cam.center[0],
    (0.5 - py / size.h) * cam.height + cam.center[1],
  ];
  const localPoint = (e: { clientX: number; clientY: number }, el: Element) => {
    const r = el.getBoundingClientRect();
    return toScene(e.clientX - r.left, e.clientY - r.top);
  };
  /** Where a point of the x–y plane is drawn, and what point of it is under the pointer (3D: the view can be turned). */
  const level = useStore((s) => s.drawLevel) * (view ? 1 : 0);
  const drawPath = useStore((s) => s.drawPath);
  const floorPx = (x: number, y: number): [number, number] => (view ? toPx(...seen(view, cam.center, [x, y, level])) : toPx(x, y));
  const frameRef = useRef<{ start: Pt; resize: boolean; from: { center: Pt; width: number } } | null>(null);
  const [framing, setFraming] = useState<{ center: Pt; width: number } | null>(null);
  const picture = framing ?? { center: shot.center as Pt, width: shot.width };
  const floorPoint = (p: Pt): Pt | null => (view ? onLevel(view, cam.center, p, level) : p);
  /** A point at the height `z`, as a handle is seen and dragged. */
  const levelPx = (p: Pt, z = 0): [number, number] => (view ? toPx(...seen(view, cam.center, [p[0], p[1], z])) : toPx(...p));
  const unit = cam.width / size.w; // scene units per pixel
  const snapPt = ([x, y]: [number, number]): [number, number] =>
    snap ? [Math.round(x * 4) / 4, Math.round(y * 4) / 4] : [Math.round(x * 100) / 100, Math.round(y * 100) / 100];

  const objects = frame?.objects ?? [];
  const visible = objects.filter((o) => (o.visible || o.shown) && o.box);
  const objOf = (id: string) => doc.objects.find((o) => o.id === id);
  const axesOf = (id: string) => { const i = infoOf(id); return i?.flat?.axes ?? i?.axes; };
  const geomOf = (id: string) => { const i = infoOf(id); return i?.flat?.geom ?? i?.geom; };
  const infoOf = (id: string) => objects.find((o) => o.id === id);

  /** Distance from p to an object's drawn geometry (lines, curves, outlines) or box. */
  const hitDistance = (o: ObjInfo, p: Pt): number => {
    const g = o.geom;
    if (g?.kind === 'line') return dist(p, nearestOnSegment(p, g.start, g.end).pt);
    if (g?.kind === 'point') return Math.max(0, dist(p, g.center) - 0.08);
    if (g?.kind === 'circle') return Math.min(Math.abs(dist(p, g.center) - g.radius), dist(p, g.center) < g.radius ? 0.15 : Infinity);
    if (o.path && o.path.length > 1 && !g) return nearestOnPath(p, o.path)?.d ?? Infinity;
    const b = o.box!;
    const dx = Math.max(b[0] - p[0], 0, p[0] - b[2]), dy = Math.max(b[1] - p[1], 0, p[1] - b[3]);
    return Math.hypot(dx, dy);
  };
  const hitTest = (p: Pt): ObjInfo | undefined => {
    const tol = 8 * unit;
    const hits = visible.map((o) => ({ o, d: hitDistance(o, p) })).filter((h) => h.d <= tol);
    // Prefer points, then the closest outline, then the smallest box.
    hits.sort((a, b) => (a.o.geom?.kind === 'point' ? -1 : 0) - (b.o.geom?.kind === 'point' ? -1 : 0) || a.d - b.d || area(a.o.box!) - area(b.o.box!));
    return hits[0]?.o;
  };

  /** Shapes a variable holds (`dots[0]`): picked, they open the step that makes them. */
  const madeAt = (p: Pt) => (frame?.made ?? []).filter((o) => p[0] >= o.box[0] - 4 * unit && p[0] <= o.box[2] + 4 * unit && p[1] >= o.box[1] - 4 * unit && p[1] <= o.box[3] + 4 * unit)
    .sort((a, b) => area(a.box) - area(b.box))[0];

  /** Snap to points, intersections, endpoints, vertices, centers, midpoints, curves, then the grid. */
  const snapTo = (p: Pt, exclude: Set<string> = new Set()): Snap => {
    const tol = 10 * unit;
    let best: Snap | null = null, bestD = tol;
    const consider = (s: Snap, d: number, bias = 0) => {
      if (d - bias < bestD) {
        best = s;
        bestD = d - bias;
      }
    };
    for (const o of visible) {
      if (exclude.has(o.id)) continue;
      const g = o.geom;
      const obj = objOf(o.id);
      if (g?.kind === 'point') consider({ pt: g.center, kind: 'point', obj: obj && geoType(obj, doc) === 'point' ? o.id : undefined }, dist(p, g.center), tol);
      if (g?.kind === 'line') {
        consider({ pt: g.start, kind: 'endpoint' }, dist(p, g.start), tol / 2);
        consider({ pt: g.end, kind: 'endpoint' }, dist(p, g.end), tol / 2);
        const m: Pt = [(g.start[0] + g.end[0]) / 2, (g.start[1] + g.end[1]) / 2];
        consider({ pt: m, kind: 'midpoint' }, dist(p, m), tol / 3);
      }
      if (g?.kind === 'polygon') for (const v of g.vertices) consider({ pt: v, kind: 'vertex' }, dist(p, v), tol / 2);
      if (g?.kind === 'circle') {
        consider({ pt: g.center, kind: 'center' }, dist(p, g.center), tol / 2);
        if (o.path) {
          const n = nearestOnPath(p, o.path);
          if (n) consider({ pt: n.pt, kind: 'curve', curve: { id: o.id, type: 'circle' } }, n.d);
        }
      }
      if (!g && o.path && obj && geoType(obj, doc) === 'graph') {
        const n = nearestOnPath(p, o.path);
        if (n) consider({ pt: n.pt, kind: 'curve', curve: { id: o.id, type: 'graph' } }, n.d);
      }
    }
    for (const m of meetSnaps(doc, objects)) {
      if (exclude.has(m.a) || exclude.has(m.b)) continue;
      consider({ pt: m.pt, kind: 'intersection', meet: m }, dist(p, m.pt), tol * 0.75);
    }
    if (best) return best;
    return snap ? { pt: snapPt(p), kind: 'grid' } : { pt: [Math.round(p[0] * 100) / 100, Math.round(p[1] * 100) / 100], kind: 'free' };
  };

  const selIds = selectedObjectIds(selection);
  const [held, setHeld] = useState<string | null>(null); // the name of the held shape under the pointer
  const stepSel = new Set(selection?.kind === 'clips' ? selection.ids : []);
  // The part pointed at in Properties: where it was made, moved and scaled as its object has been since.
  const partBox = useStore((s) => s.partBox);
  const partOwner = partBox && visible.find((o) => o.id === partBox.object)?.box;
  const selectedId = selection?.kind === 'object' ? selection.id : null;
  const selInfo = visible.find((o) => o.id === selectedId);
  const selObj = selectedId ? objOf(selectedId) : undefined;
  // what the selected object is made of, to click into it
  const selectedPart = selection?.kind === 'object' ? selection.part : undefined;
  const looking = tool === 'select' && selObj && !playing && !isRedraw(selObj) && !/ValueTracker/.test(selObj.ctor) ? selObj.name : '';
  const top = usePartNow(looking ? selObj : undefined, looking);
  const partInside = usePartNow(selectedPart && looking ? selObj : undefined, selectedPart ?? looking);
  const inside = selectedPart ? partInside : top;
  const deeperRef = useRef(false);
  const chosen = selectedPart && partInside?.box && partInside.whole && selectedId ? { object: selectedId, box: partInside.box, whole: partInside.whole } : null;
  const timelineError = useStore((s) => s.timeline?.error);
  const error = frame?.error ?? timelineError; // a failure later in the scene shows even while the playhead is before it

  // ------------------------------------------------------------ creating shapes

  const placePoint = (s: Snap) => {
    if (s.meet) {
      const { a, b, which, axis } = s.meet;
      return void createLinked({ ctor: 'Dot', name: 'X', pos: [fmtN(s.pt[0]), fmtN(s.pt[1])], link: { kind: 'intersection', a, b, ...(which ? { which } : {}), ...(axis ? { axis } : {}) } });
    }
    if (s.curve?.type === 'graph') {
      const g = objOf(s.curve.id)!;
      const ax = graphAxes(g, doc);
      const a = ax && axesOf(ax.id);
      const x = a ? toAxes(a, s.pt)[0] : 0;
      return void createLinked({ ctor: 'Dot', name: 'P', link: { kind: 'on_graph', graph: g.id, x: fmt(x) } });
    }
    if (s.curve?.type === 'circle') {
      const c = infoOf(s.curve.id)?.geom;
      const ang = c?.kind === 'circle' ? Math.atan2(s.pt[1] - c.center[1], s.pt[0] - c.center[0]) : 0;
      return void createLinked({ ctor: 'Dot', name: 'P', link: { kind: 'on_circle', circle: s.curve.id, angle: fmt(ang) } });
    }
    void addObject('Dot', [...s.pt, level]);
  };

  const finishLine = (a: Snap, b: Snap, arrow: boolean) => {
    const ctor = arrow ? 'Arrow' : 'Line';
    if (a.obj && b.obj && a.obj !== b.obj)
      return void createLinked({ ctor, args: arrow ? { buff: '0' } : {}, name: `seg_${objOf(a.obj)!.name}${objOf(b.obj)!.name}`, link: { kind: 'segment', a: a.obj, b: b.obj } });
    if (dist(a.pt, b.pt) < 1e-3) return toast('The endpoints are the same point');
    void addObject(ctor, null, undefined, undefined, { start: fmtV(a.pt, level), end: fmtV(b.pt, level), ...(arrow ? { buff: '0' } : {}) });
  };

  const finishCircle = (c: Snap, r: Snap | number) => {
    if (typeof r !== 'number' && c.obj && r.obj && c.obj !== r.obj) return void createLinked({ ctor: 'Circle', name: 'circle', link: { kind: 'circle2', a: c.obj, b: r.obj } });
    const radius = typeof r === 'number' ? r : dist(c.pt, r.pt);
    if (radius < 1e-3) return toast('The radius is zero');
    if (c.obj) return void createLinked({ ctor: 'Circle', name: 'circle', args: { radius: fmt(radius) }, link: { kind: 'attach', to: c.obj, offset: [0, 0] } });
    void addObject('Circle', [...c.pt, level], undefined, undefined, { radius: fmt(radius) });
  };

  const finishRect = (a: Pt, b: Pt) => {
    const w = Math.abs(b[0] - a[0]), h = Math.abs(b[1] - a[1]);
    if (w < 1e-3 || h < 1e-3) return toast('The rectangle has no area');
    void addObject('Rectangle', [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2, level], undefined, undefined, { width: fmt(w), height: fmt(h) });
  };

  function finishPolygon(pts: Snap[]) {
    setDraft(null);
    if (pts.length < 3) return;
    const ids = pts.map((p) => p.obj);
    if (ids.every(Boolean) && new Set(ids).size === ids.length) return void createLinked({ ctor: 'Polygon', name: 'polygon', link: { kind: 'polygon', points: ids as string[] } });
    void addObject('Polygon', null, undefined, undefined, { '*': pts.map((p) => fmtV(p.pt, level)).join(', ') });
  }

  function finishCurve(pts: Pt[], byHand = false) {
    setDraft(null);
    const vs = pts.filter((p, i) => !i || dist(p, pts[i - 1]) > 1e-3);
    if (vs.length < 2) return;
    if (byHand && vs.length > 3 && dist(vs[0], vs[vs.length - 1]) < 14 * unit) vs[vs.length - 1] = vs[0]; // it came back to where it began
    const goes = drawPath && getState().doc.objects.find((o) => o.name === drawPath);
    if (goes) {
      const at = infoOf(goes.id)?.center; // it starts from where it is
      if (at && dist(at, vs[0]) > 1e-2) vs.unshift([Math.round(at[0] * 100) / 100, Math.round(at[1] * 100) / 100]);
      alongPath(goes.name, pathCode(vs, true, level));
      return setState({ tool: 'select', drawPath: null });
    }
    addShape({ ctor: 'VMobject', name: 'curve', args: { color: 'YELLOW' }, chain: pathCode(vs, true, level) });
  }

  /** Feed one click (or exact entry) to the active drawing tool. */
  const toolClick = (s: Snap, dbl = false) => {
    const draft = draftRef.current;
    const pts = [...(draft?.points ?? []), s];
    switch (tool) {
      case 'point':
        return placePoint(s);
      case 'line': case 'arrow':
        if (pts.length < 2) return setDraft({ tool, points: pts });
        setDraft(null);
        return finishLine(pts[0], pts[1], tool === 'arrow');
      case 'circle':
        if (pts.length < 2) return setDraft({ tool, points: pts });
        setDraft(null);
        return finishCircle(pts[0], pts[1]);
      case 'rect':
        if (pts.length < 2) return setDraft({ tool, points: pts });
        setDraft(null);
        return finishRect(pts[0].pt, pts[1].pt);
      case 'polygon': {
        const first = draft?.points[0];
        if (first && draft!.points.length >= 3 && (dist(first.pt, s.pt) < 10 * unit || dbl)) return finishPolygon(draft!.points);
        return setDraft({ tool, points: pts });
      }
      case 'curve': {
        const first = draft?.points[0];
        if (first && draft!.points.length >= 3 && dist(first.pt, s.pt) < 10 * unit) return finishCurve([...draft!.points.map((p) => p.pt), first.pt]);
        if (dbl && draft && draft.points.length >= 2) return finishCurve(draft.points.map((p) => p.pt));
        return setDraft({ tool, points: pts });
      }
    }
  };

  const submitEntry = () => {
    const draft = draftRef.current;
    const nums = entry.split(/[,\s]+/).filter(Boolean).map(Number);
    if (!nums.length || nums.some(Number.isNaN)) return toast('Type numbers, e.g. 1, 2');
    const step = draft?.points.length ?? 0;
    if (tool === 'circle' && step === 1) {
      setDraft(null);
      finishCircle(draft!.points[0], nums[0]);
    } else if (tool === 'rect' && step === 1 && nums.length >= 2) {
      const a = draft!.points[0].pt;
      setDraft(null);
      finishRect(a, [a[0] + nums[0], a[1] + nums[1]]);
    } else if (nums.length >= 2) {
      toolClick({ pt: [nums[0], nums[1]], kind: 'free' });
    } else return toast('Type x, y');
    setEntry('');
    (document.activeElement as HTMLElement | null)?.blur(); // back to the canvas, so tool keys work again
  };

  // ------------------------------------------------------------ whole-object transforms (existing)

  /** Drag the selected part: as it is from the start, or (recording) an animation of it. */
  const beginPartDrag = (e: React.PointerEvent, handle: Handle) => {
    if (!chosen || !selectedPart) return;
    e.stopPropagation();
    const svg = (e.currentTarget as Element).closest('svg')!;
    svg.setPointerCapture(e.pointerId);
    const b = chosen.box, c = partInside?.center;
    setDrag({ id: chosen.object, part: selectedPart, handle, start: localPoint(e, svg), center: c ? (Math.abs(c[2]) > 1e-3 ? c : [c[0], c[1]]) : [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2], box: b, delta: {}, moved: false });
  };

  const beginDrag = (e: React.PointerEvent, info: ObjInfo, handle: Handle) => {
    e.stopPropagation();
    const svg = (e.currentTarget as Element).closest('svg')!;
    svg.setPointerCapture(e.pointerId);
    const b = info.box!;
    const center: [number, number] = info.center ?? [(b[0] + b[2]) / 2, (b[1] + b[3]) / 2];
    const o = objOf(info.id);
    // Constructed objects: moving them edits their construction (offset, parameter…) instead.
    if (handle === 'move' && o && ownsPosition(o)) {
      if (!moveTarget(o)) return toast(redrawHint(o));
      const at = overLevel(localPoint(e, svg), info.id);
      if (at) setGeoDrag({ id: info.id, handle: 'move', start: at, moved: false, last: at });
      return;
    }
    setDrag({ id: info.id, handle, start: localPoint(e, svg), center: info.z ? [center[0], center[1], info.z] : center, box: b, delta: {}, moved: false,
      arranged: handle === 'move' && !getState().record && !view ? arrangedIn(info.id) : undefined });
  };

  /** Where a drag lines up with the edges or the centre of something else (or of the frame), when it is close to it. */
  const lineUp = (d: Drag, by: Pt, shift: boolean): TransformDelta | null => {
    const tol = 6 * unit;
    if (shift) by = Math.abs(by[0]) > Math.abs(by[1]) ? [by[0], 0] : [0, by[1]];
    const holds = objOf(d.id)?.name;
    const others: Box[] = visible.filter((o) => o.id !== d.id && !selIds.includes(o.id) && !(holds && new RegExp(`\\b${holds}\\b`).test(Object.values(objOf(o.id)?.args ?? {}).join(' ')))).slice(0, 60).flatMap((o) => (o.box ? [o.box] : []));
    const frameBox: Box = [cam.center[0] - cam.width / 2, cam.center[1] - cam.height / 2, cam.center[0] + cam.width / 2, cam.center[1] + cam.height / 2];
    const at = d.box, out: [number, number] = [...by], hit: (number | null)[] = [null, null];
    for (const axis of [0, 1] as const) {
      if (shift && !by[axis]) continue;
      const mine = [at[axis], (at[axis] + at[axis + 2]) / 2, at[axis + 2]].map((v) => v + by[axis]);
      let best = tol;
      const see = (line: number, which: number[]) => {
        for (const i of which) if (Math.abs(line - mine[i]) < best) { best = Math.abs(line - mine[i]); hit[axis] = line; out[axis] = by[axis] + line - mine[i]; }
      };
      see((frameBox[axis] + frameBox[axis + 2]) / 2, [1]);
      for (const b of others) { see((b[axis] + b[axis + 2]) / 2, [1]); see(b[axis], [0, 2]); see(b[axis + 2], [0, 2]); }
    }
    if (hit[0] === null && hit[1] === null) return null;
    const c = snapPt([d.center[0] + by[0], d.center[1] + by[1]]);
    const to = ([0, 1] as const).map((i) => (hit[i] !== null ? out[i] : shift && !by[i] ? 0 : c[i] - d.center[i])) as Pt;
    const now: Box = [at[0] + to[0], at[1] + to[1], at[2] + to[0], at[3] + to[1]];
    d.guides = ([0, 1] as const).flatMap((axis): Guide[] => {
      const line = hit[axis];
      if (line === null) return [];
      const cross = axis ? 0 : 1;
      const on = [...others, frameBox].filter((b, i) => (i === others.length ? Math.abs((b[axis] + b[axis + 2]) / 2 - line) < 1e-6 : [b[axis], b[axis + 2], (b[axis] + b[axis + 2]) / 2].some((v) => Math.abs(v - line) < 1e-6)));
      return [{ axis, at: line, from: Math.min(now[cross], ...on.map((b) => b[cross])), to: Math.max(now[cross + 2], ...on.map((b) => b[cross + 2])) }];
    });
    return { move: to, exact: true };
  };

  const computeDelta = (d: Drag, p: [number, number], shift: boolean, free = false): TransformDelta => {
    d.guides = undefined;
    const [cx, cy, cz = 0] = d.center;
    if (d.handle === 'move' && view) {
      // along the level it is on; with Shift (or when that is seen edge-on) up and down
      const a = onLevel(view, cam.center, d.start, cz), b = onLevel(view, cam.center, p, cz);
      if (shift || !a || !b) {
        const up = raised(view, [p[0] - d.start[0], p[1] - d.start[1]]);
        return { lift: snap ? Math.round((cz + up) * 4) / 4 - cz : Math.round(up * 100) / 100 };
      }
      const to = snapPt([cx + b[0] - a[0], cy + b[1] - a[1]]);
      return { move: [to[0] - cx, to[1] - cy] };
    }
    if (d.handle === 'move') {
      const near = !d.arranged && !free ? lineUp(d, [p[0] - d.start[0], p[1] - d.start[1]], shift) : null;
      if (near) return near;
      let dx = p[0] - d.start[0], dy = p[1] - d.start[1];
      if (shift) {
        if (Math.abs(dx) > Math.abs(dy)) dy = 0;
        else dx = 0;
      }
      if (snap) {
        const [sx, sy] = snapPt([cx + dx, cy + dy]);
        dx = sx - cx;
        dy = sy - cy;
      }
      return { move: [dx, dy] };
    }
    if (view) { // turned and sized on the level it is on
      const a = onLevel(view, cam.center, d.start, cz), b = onLevel(view, cam.center, p, cz);
      if (!a || !b) return {};
      p = b;
      d = { ...d, start: a };
    }
    if (d.handle === 'rot') {
      const a0 = Math.atan2(d.start[1] - cy, d.start[0] - cx), a1 = Math.atan2(p[1] - cy, p[0] - cx);
      let deg = ((a1 - a0) * 180) / Math.PI;
      if (deg > 180) deg -= 360;
      if (deg < -180) deg += 360;
      if (snap || shift) deg = Math.round(deg / 15) * 15;
      return { rotate: deg };
    }
    const r2 = (v: number) => Math.max(0.02, Math.round(v * 100) / 100);
    const fx = Math.abs(p[0] - cx) / Math.max(1e-3, Math.abs(d.start[0] - cx));
    const fy = Math.abs(p[1] - cy) / Math.max(1e-3, Math.abs(d.start[1] - cy));
    if (d.handle === 'e' || d.handle === 'w') return { stretch: [r2(fx), 1] };
    if (d.handle === 'n' || d.handle === 's') return { stretch: [1, r2(fy)] };
    const f = Math.hypot(p[0] - cx, p[1] - cy) / Math.max(1e-3, Math.hypot(d.start[0] - cx, d.start[1] - cy));
    return { scale: r2(f) };
  };

  const dragBox = (d: Drag): Box => {
    const [cx, cy] = d.center;
    const [x0, y0, x1, y1] = d.box;
    const t = d.delta;
    if (view && (t.move || t.lift)) {
      const z = d.center[2] ?? 0;
      const a = seen(view, cam.center, [cx, cy, z]), b = seen(view, cam.center, [cx + (t.move?.[0] ?? 0), cy + (t.move?.[1] ?? 0), z + (t.lift ?? 0)]);
      return [x0 + b[0] - a[0], y0 + b[1] - a[1], x1 + b[0] - a[0], y1 + b[1] - a[1]];
    }
    if (t.move) return [x0 + t.move[0], y0 + t.move[1], x1 + t.move[0], y1 + t.move[1]];
    const sx = (t.scale ?? 1) * (t.stretch?.[0] ?? 1), sy = (t.scale ?? 1) * (t.stretch?.[1] ?? 1);
    return [cx + (x0 - cx) * sx, cy + (y0 - cy) * sy, cx + (x1 - cx) * sx, cy + (y1 - cy) * sy];
  };

  const deltaLabel = (d: Drag) => {
    const t = d.delta;
    if (t.lift !== undefined) return `z = ${fmt((d.center[2] ?? 0) + t.lift)}`;
    if (t.move) return `(${fmt(d.center[0] + t.move[0])}, ${fmt(d.center[1] + t.move[1])})`;
    if (t.rotate !== undefined) return `${fmt(t.rotate)}°`;
    if (t.scale !== undefined) return `×${fmt(t.scale)}`;
    if (t.stretch) return `stretch ×${fmt(t.stretch[0] !== 1 ? t.stretch[0] : t.stretch[1])}`;
    return '';
  };

  // ------------------------------------------------------------ defining handles and constructed objects

  /** What moving a constructed object edits; null when it can't be dragged directly. */
  function moveTarget(o: SceneObject): string | null {
    const l = o.link!;
    if (l.kind === 'attach' || l.kind === 'measure') return l.kind === 'measure' && !l.of ? null : 'offset';
    if (l.kind === 'on_graph') return editable(l.x) ? 'x' : null;
    if (l.kind === 'on_circle') return editable(l.angle) ? 'angle' : null;
    if (l.kind === 'coords') return editable(l.x) && (editable(l.y) || geoType(objOf(l.axes), doc) === 'numberline') ? 'xy' : null;
    return null;
  }
  const editable = (src: string) => literal(src) !== null || !!soleParam(src, doc);

  function redrawHint(o: SceneObject): string {
    const l = o.link!;
    if (l.kind === 'midpoint' || l.kind === 'intersection' || l.kind === 'projection') return `${l.kind === 'midpoint' ? 'A midpoint' : l.kind === 'intersection' ? 'An intersection' : 'A foot of a perpendicular'} is placed by its sources: move them instead`;
    if (FOLLOW_KINDS.has(l.kind)) return 'This position is an expression: edit it in the inspector';
    return 'This shape is defined by its construction: drag its handles or its sources';
  }

  /**
   * Set a link expression field: a literal changes the link; a sole parameter changes that parameter.
   * With `rec` (Record mode), parameter changes are reported instead, to become animation clips.
   */
  const setExpr = (d: SceneDoc, o: SceneObject, field: string, v: number, rec: Rec): boolean => {
    const link = d.objects.find((x) => x.id === o.id)!.link as Record<string, unknown>;
    const src = String(link[field] ?? '');
    const prm = soleParam(src, d);
    const val = Math.round(v * 1000) / 1000;
    if (prm) {
      if (rec) {
        rec(prm.name, val);
        return true;
      }
      const meta = prm.param;
      const clamped = meta ? Math.min(meta.max, Math.max(meta.min, val)) : val;
      d.objects.find((x) => x.id === prm.id)!.args['*'] = String(clamped);
      return true;
    }
    if (literal(src) !== null || src.trim() === '') {
      link[field] = String(val);
      return true;
    }
    return false;
  };

  /** Apply a drag of a constructed object (or a defining handle) to a document. Returns false when nothing applies. */
  const applyGeoDrag = (d: SceneDoc, g: GeoDrag, p: Pt, rec: Rec): boolean => {
    const o = d.objects.find((x) => x.id === g.id);
    if (!o) return false;
    const delta: Pt = [p[0] - g.start[0], p[1] - g.start[1]];
    if (!o.link || standsAlone(o)) {
      // Free shape: edit the defining parameter behind the handle.
      const shape = freeShape(o);
      if (!shape) return false;
      const hs = handlesOf(shape).find((h) => h.id === g.handle);
      if (!hs) return false;
      const target = snapHandle([hs.pt[0] + delta[0], hs.pt[1] + delta[1]], o.id);
      writeShape(o, dragHandle(shape, g.handle, target));
      return true;
    }
    const l = o.link;
    if (g.handle === 'move') {
      const info = infoOf(o.id);
      if (l.kind === 'attach' || l.kind === 'measure') {
        const off = (l as { offset?: [number, number] }).offset ?? [0, 0];
        const base = original(o.id)?.link as { offset?: [number, number] } | undefined;
        const b0 = base?.offset ?? off;
        (l as { offset?: [number, number] }).offset = [Math.round((b0[0] + delta[0]) * 100) / 100, Math.round((b0[1] + delta[1]) * 100) / 100];
        return true;
      }
      if (l.kind === 'on_graph') {
        const gr = d.objects.find((x) => x.id === l.graph);
        const ax = gr && graphAxes(gr, d);
        const a = ax && axesOf(ax.id);
        if (!a) return false;
        return setExpr(d, o, 'x', toAxes(a, p)[0], rec);
      }
      if (l.kind === 'on_circle') {
        const c = geomOf(l.circle);
        if (c?.kind !== 'circle') return false;
        return setExpr(d, o, 'angle', Math.atan2(p[1] - c.center[1], p[0] - c.center[0]), rec);
      }
      if (l.kind === 'coords') {
        const a = axesOf(l.axes);
        if (!a) return false;
        const [x, y] = toAxes(a, snap ? snapPt(p) : p);
        const okX = setExpr(d, o, 'x', x, rec);
        const okY = a.uy[0] || a.uy[1] ? setExpr(d, o, 'y', y, rec) : true;
        return okX || okY;
      }
      void info;
      return false;
    }
    // Handles of constructions: move a free source point, or edit an interval / x value.
    const h = g.handle;
    if (h.startsWith('src:')) {
      const src = d.objects.find((x) => x.id === h.slice(4));
      const shape = src && freeShape(src);
      if (!src || shape?.kind !== 'point') return false;
      const orig = original(src.id);
      const c0 = (orig && freeShape(orig)?.kind === 'point' ? (freeShape(orig) as { center: Pt }).center : shape.center);
      writeShape(src, { kind: 'point', center: snapHandle([c0[0] + delta[0], c0[1] + delta[1]], src.id) });
      return true;
    }
    if (h === 'a' || h === 'b' || h === 'x') {
      const gid = (l as { graph?: string }).graph;
      const gr = gid ? d.objects.find((x) => x.id === gid) : undefined;
      const ax = gr && graphAxes(gr, d);
      const a = ax && axesOf(ax.id);
      if (!a) return false;
      let x = toAxes(a, p)[0];
      if (snap) x = Math.round(x * 4) / 4;
      return setExpr(d, o, h, x, rec);
    }
    return false;
  };

  const original = (id: string) => getState().doc.objects.find((o) => o.id === id);
  /** The point of an object's own level (its height) under the pointer; as it is, seen from the front. */
  const overLevel = (p: Pt, id: string): Pt | null => (view ? onLevel(view, cam.center, p, infoOf(id)?.z ?? 0) : p);
  const snapHandle = (p: Pt, self: string): Pt => {
    const s = snapTo(p, new Set([self]));
    return s.pt;
  };

  /** Handles shown for the selected object: its defining parameters or its construction's inputs. */
  const geoHandles = (o: SceneObject | undefined, info: ObjInfo | undefined): { id: string; pt: Pt; title: string; from?: Pt; kind: 'geo' | 'src' | 'bound' }[] => {
    if (!o || !info) return [];
    if (view) info = { ...info, ...info.flat }; // (where it is, not where it is seen)
    if (!o.link || standsAlone(o)) {
      const shape = freeShape(o);
      if (!shape || shape.kind === 'point') return [];
      const off = frameOffset(shape, info);
      return handlesOf(shape).map((h) => ({ ...h, pt: [h.pt[0] + off[0], h.pt[1] + off[1]] as Pt, from: h.from && ([h.from[0] + off[0], h.from[1] + off[1]] as Pt), kind: 'geo' as const }));
    }
    const l = o.link;
    const out: { id: string; pt: Pt; title: string; kind: 'geo' | 'src' | 'bound' }[] = [];
    const srcPoint = (id: string | undefined, title: string) => {
      const s = id && objOf(id);
      const si = id ? infoOf(id) : undefined;
      if (s && freeShape(s)?.kind === 'point' && si?.center) out.push({ id: `src:${id}`, pt: si.center, title, kind: 'src' });
    };
    if (l.kind === 'segment' || l.kind === 'circle2') {
      srcPoint(l.a, `Move ${objOf(l.a)?.name}`);
      srcPoint(l.b, `Move ${objOf(l.b)?.name}`);
    }
    if (l.kind === 'polygon') l.points.forEach((p) => srcPoint(p, `Move ${objOf(p)?.name}`));
    if (l.kind === 'perpendicular' || l.kind === 'parallel') srcPoint(l.through, `Move ${objOf(l.through)?.name}`);
    if (l.kind === 'area' || l.kind === 'riemann' || l.kind === 'tangent' || l.kind === 'secant') {
      const gr = objOf(l.graph);
      const ax = gr && graphAxes(gr, doc);
      const a = ax && axesOf(ax.id);
      if (a) {
        const bounds: [string, string][] = l.kind === 'area' || l.kind === 'riemann' ? [['a', l.a], ['b', l.b]] : [['x', l.x]];
        for (const [f, src] of bounds) {
          const v = valueOf(src);
          if (v === null || !editable(src)) continue;
          out.push({ id: f, pt: fromAxes(a, [v, a.y_range[0]]), title: `${f} = ${src} (drag along the x-axis)`, kind: 'bound' });
        }
      }
    }
    return out;
  };

  /** Numeric value of a literal or a single parameter (at the current frame). */
  const valueOf = (src: string): number | null => {
    const lit = literal(src);
    if (lit !== null) return lit;
    const p = soleParam(src, doc);
    return p ? frame?.values?.[p.name] ?? literal(p.args['*']) : null;
  };

  // ------------------------------------------------------------ pointer handling

  const onDown = (e: React.PointerEvent<SVGSVGElement>) => {
    if (e.button === 2) return;
    setMenu(null);
    const svg = e.currentTarget;
    const p = localPoint(e, svg);
    if (tool === 'orbit') {
      svg.setPointerCapture(e.pointerId);
      const now = cameraAt(getState().doc, getState().time).values, at = frame?.camera?.view;
      orbitRef.current = { x: e.clientX, y: e.clientY, phi: now.phi ?? at?.phi ?? 0, theta: now.theta ?? at?.theta ?? -90, to: null };
      return;
    }
    if (tool === 'frame') {
      svg.setPointerCapture(e.pointerId);
      const inside = Math.abs(p[0] - picture.center[0]) < picture.width / 2 - 6 * unit && Math.abs(p[1] - picture.center[1]) < picture.width / aspect / 2 - 6 * unit;
      frameRef.current = { start: p, resize: !inside, from: picture };
      return;
    }
    if (tool !== 'select') {
      svg.setPointerCapture(e.pointerId);
      const at = floorPoint(p);
      if (!at) return toast('The x–y plane is seen edge-on here: turn the view to draw on it');
      if (tool === 'curve' && !draftRef.current) strokeRef.current = [at];
      return toolClick(snapTo(at), e.detail >= 2);
    }
    const hit = hitTest(p);
    const held = !hit && !e.shiftKey ? madeAt(p) : undefined;
    if (held) return selectClips([held.step]);
    if (!hit) {
      if (!e.shiftKey) setState({ selection: null });
      svg.setPointerCapture(e.pointerId);
      return setMarquee({ a: p, b: p, base: e.shiftKey ? selIds : [] });
    }
    if (e.shiftKey) return toggleObjectSelection(hit.id);
    // A second click on a selected equation picks a term.
    if (selectedId === hit.id && hit.parts?.length) {
      const part = hit.parts.find((pt) => pt.box && p[0] >= pt.box[0] - 0.05 && p[0] <= pt.box[2] + 0.05 && p[1] >= pt.box[1] - 0.05 && p[1] <= pt.box[3] + 0.05);
      if (part) {
        const cur = selection?.kind === 'object' ? selection.terms ?? [] : [];
        const terms = e.altKey || e.metaKey ? (cur.includes(part.id) ? cur.filter((t) => t !== part.id) : [...cur, part.id]) : [part.id];
        setState({ selection: { kind: 'object', id: hit.id, terms } });
        return;
      }
    }
    deeperRef.current = selectedId === hit.id && !hit.parts?.length;
    if (!selIds.includes(hit.id) || selIds.length > 1) selectObjects([hit.id]);
    beginDrag(e, hit, 'move');
  };

  const onMove = (e: React.PointerEvent<SVGSVGElement>) => {
    const p = localPoint(e, e.currentTarget);
    if (tool === 'orbit') {
      const o = orbitRef.current;
      if (!o) return;
      const to = { phi: Math.round(Math.max(0, Math.min(180, o.phi - (e.clientY - o.y) * 0.4))), theta: Math.round(o.theta - (e.clientX - o.x) * 0.4) };
      if (to.phi === (o.to ?? o).phi && to.theta === (o.to ?? o).theta) return;
      o.to = to;
      return previewEdit((d) => setCamera(d, getState().time, to));
    }
    if (tool === 'frame') {
      const f = frameRef.current;
      if (!f) return;
      const { center: c, width } = f.from;
      if (f.resize) {
        const far = (q: Pt) => Math.max(Math.abs(q[0] - c[0]), Math.abs(q[1] - c[1]) * aspect);
        setFraming({ center: c, width: Math.max(0.5, Math.round(width * (far(p) / Math.max(0.01, far(f.start))) * 100) / 100) });
      } else setFraming({ width, center: snapPt([c[0] + p[0] - f.start[0], c[1] + p[1] - f.start[1]]) });
      return;
    }
    if (tool !== 'select') {
      const at = floorPoint(p);
      if (!at) return setCursor(null);
      const line = strokeRef.current;
      if (line && e.buttons & 1) {
        if (dist(line[line.length - 1], at) > 3 * unit) {
          strokeRef.current = [...line, at];
          setStroke(strokeRef.current);
        }
        return;
      }
      return setCursor(snapTo(at));
    }
    if (marquee) {
      const box: Box = [Math.min(marquee.a[0], p[0]), Math.min(marquee.a[1], p[1]), Math.max(marquee.a[0], p[0]), Math.max(marquee.a[1], p[1])];
      const inside = visible.filter((o) => o.box![0] >= box[0] && o.box![2] <= box[2] && o.box![1] >= box[1] && o.box![3] <= box[3]).map((o) => o.id);
      selectObjects([...new Set([...marquee.base, ...inside])]);
      return setMarquee({ ...marquee, b: p });
    }
    if (geoDrag) {
      const p = overLevel(localPoint(e, e.currentTarget), geoDrag.id);
      if (!p) return;
      const moved = geoDrag.moved || dist(p, geoDrag.start) > 2 * unit;
      if (moved) previewEdit((d) => void applyGeoDrag(d, geoDrag, p, null));
      return setGeoDrag({ ...geoDrag, moved, last: p });
    }
    if (!drag) {
      const over = hitTest(p);
      setHeld(over ? null : madeAt(p)?.name ?? null);
      return setHover(over?.id ?? null);
    }
    const next = { ...drag };
    const delta = computeDelta(next, p, e.shiftKey, e.altKey);
    const moved = drag.moved || Math.hypot(p[0] - drag.start[0], p[1] - drag.start[1]) > 0.03;
    if (moved && JSON.stringify(delta) !== JSON.stringify(drag.delta)) {
      if (drag.part) previewPart(drag.id, drag.part, delta);
      else if (drag.arranged) previewEdit((d) => void rearrange(d, drag.arranged!, delta.move ?? [0, 0]));
      else previewTransform(drag.id, delta, drag.center);
    }
    setDrag({ ...drag, delta, moved, guides: next.guides });
  };

  const onUp = (e: React.PointerEvent<SVGSVGElement>) => {
    if (orbitRef.current) {
      const { to } = orbitRef.current;
      orbitRef.current = null;
      if (!to) return;
      setState({ previewDoc: null });
      if (getState().record) moveCamera(to);
      else commitEdit((d) => setCamera(d, getState().time, to));
      return;
    }
    if (frameRef.current) {
      frameRef.current = null;
      if (framing) framePicture(framing.center, framing.width);
      return;
    }
    if (strokeRef.current) {
      const line = strokeRef.current;
      strokeRef.current = null;
      setStroke(null);
      // one press and a long enough way: drawn by hand (else it was a click, the first point)
      if (line.reduce((t, p, i) => (i ? t + dist(p, line[i - 1]) : 0), 0) > 24 * unit) return finishCurve(simplify(line, 2.5 * unit).map((p) => [Math.round(p[0] * 100) / 100, Math.round(p[1] * 100) / 100]), true);
      return;
    }
    if (marquee) setMarquee(null);
    if (geoDrag) {
      if (geoDrag.moved) {
        // Record mode: parameter drags become .animate.set_value clips at the playhead.
        const recorded: [string, number][] = [];
        const scratch = structuredClone(getState().doc);
        const ok = applyGeoDrag(scratch, geoDrag, geoDrag.last, getState().record ? (name, v) => recorded.push([name, v]) : null);
        setState({ previewDoc: null });
        if (recorded.length) recorded.forEach(([name, v]) => animateParam(name, v));
        else if (getState().record && ok) toast('Only parameters can be recorded; this edit changes the starting state');
        if (ok && !recorded.length) commitEdit((d) => void applyGeoDrag(d, geoDrag, geoDrag.last, null));
      } else {
        setState({ previewDoc: null });
        // A click (no drag) on a construction's source handle selects that source object.
        if (geoDrag.handle.startsWith('src:')) selectObjects([geoDrag.handle.slice(4)]);
      }
      setGeoDrag(null);
    }
    if (drag?.moved && drag.part) commitPart(drag.id, drag.part, drag.delta, drag.center);
    else if (drag?.moved && drag.arranged) {
      setState({ previewDoc: null });
      const { arranged, delta } = drag;
      if (!rearrange(structuredClone(getState().doc), arranged, delta.move ?? [0, 0])) toast(`${objOf(drag.id)?.name} is arranged by ${arranged.by}: drag it past another to change places, or along the row to change the gaps`);
      else updateDoc((d) => void rearrange(d, arranged, delta.move ?? [0, 0]));
    } else if (drag?.moved) commitTransform(drag.id, drag.delta, drag.center);
    else if (drag) {
      setState({ previewDoc: null });
      if (deeperRef.current) goInto(localPoint(e, e.currentTarget));
    }
    deeperRef.current = false;
    setDrag(null);
  };

  /** Another click on the selected object: the part of it under the pointer, then the part of that one. */
  const goInto = (p: Pt) => {
    if (!selObj || !selInfo?.box) return;
    const under = (info: typeof inside) => {
      if (!info?.whole) return undefined;
      const from = info.whole, to = selInfo.box!;
      const at = (v: number, i: 0 | 1) => (from[i + 2] - from[i] > 1e-6 ? from[i] + ((v - to[i]) / Math.max(1e-6, to[i + 2] - to[i])) * (from[i + 2] - from[i]) : from[i]);
      const q: Pt = [at(p[0], 0), at(p[1], 1)];
      const tol = 5 * unit;
      return info.parts.filter((x) => x.box && q[0] >= x.box[0] - tol && q[0] <= x.box[2] + tol && q[1] >= x.box[1] - tol && q[1] <= x.box[3] + tol).sort((a, b) => area(a.box!) - area(b.box!))[0];
    };
    const part = under(inside) ?? (selectedPart ? under(top) : undefined);
    if (!part) return selectedPart ? selectObjects([selObj.id]) : undefined;
    const own = part.object && doc.objects.find((x) => x.name === part.object);
    if (own) return selectObjects([own.id]);
    setState({ selection: { kind: 'object', id: selObj.id, part: part.expr }, partBox: null });
  };

  const startHandleDrag = (e: React.PointerEvent, id: string, handle: string) => {
    e.stopPropagation();
    const svg = (e.currentTarget as Element).closest('svg')!;
    svg.setPointerCapture(e.pointerId);
    const o = objOf(id);
    // Alt-click a polygon vertex removes it.
    if (e.altKey && o && handle.startsWith('v')) {
      const shape = freeShape(o);
      if (shape?.kind === 'polygon' && shape.vertices.length > 3) {
        commitEdit((d) => writeShape(d.objects.find((x) => x.id === id)!, { ...shape, vertices: shape.vertices.filter((_, i) => `v${i}` !== handle) }));
      }
      if (shape?.kind === 'path') {
        const closed = isClosed(shape.vertices);
        const rest = (closed ? shape.vertices.slice(0, -1) : shape.vertices).filter((_, i) => `v${i}` !== handle);
        if (rest.length >= 2) commitEdit((d) => writeShape(d.objects.find((x) => x.id === id)!, { ...shape, vertices: closed && rest.length > 2 ? [...rest, rest[0]] : rest }));
      }
      return;
    }
    if (getState().record && o && (!o.link || standsAlone(o))) return toast('Handles edit the starting shape; turn off Record to use them');
    const p = overLevel(localPoint(e, svg), id);
    if (!p) return toast('The level it is on is seen edge-on here: turn the view to change it');
    setGeoDrag({ id, handle, start: p, moved: false, last: p });
  };

  const onContext = (e: React.MouseEvent<SVGSVGElement>) => {
    e.preventDefault();
    const p = localPoint(e, e.currentTarget);
    const hit = hitTest(p);
    if (hit && !selIds.includes(hit.id)) selectObjects([hit.id]);
    if (!hit && !selIds.length) return;
    const r = e.currentTarget.getBoundingClientRect();
    setMenu({ x: e.clientX - r.left, y: e.clientY - r.top });
  };

  // ------------------------------------------------------------ render

  const handles = tool === 'select' && !chosen ? geoHandles(selObj, selInfo) : [];
  const draftPts = draft?.points.map((s) => s.pt) ?? [];
  const live = cursor?.pt;
  const diag = frame?.diagnostics?.find((d) => d.id === selectedId && d.kind === 'object');

  return (
    <div className="monitor">
      <div className="monitor-title">
        <span className="tab-btn on">Program: {doc.scene.name}</span>
        <button className="ghost small tab-btn" title="The same scene as manim code" onClick={() => setState({ centerTab: 'code' })}>Code</button>
        {record && <span className="rec-badge">● REC</span>}
        <div className="tools" role="toolbar" aria-label="Drawing tools" data-tour="tools">
          {toolsOf(doc).map((t) => (
            <button key={t.tool} className={`tool-btn ${tool === t.tool ? 'on' : ''}`} title={t.hint} aria-label={t.label} onClick={() => setState({ tool: t.tool })}>{t.icon}</button>
          ))}
        </div>
        {view && tool !== 'select' && tool !== 'orbit' && (
          <label className="entry" title="The height (z) things are drawn at">z <ScrubNumber value={level} step={0.05} precision={2} onChange={(v) => setState({ drawLevel: v })} /></label>
        )}
        {drawPath && <span className="small">The path of <b className="mono">{drawPath}</b>: hold the button and draw, or click points</span>}
        {tool !== 'select' && tool !== 'orbit' && tool !== 'frame' && (
          <form className="entry" onSubmit={(e) => { e.preventDefault(); submitEntry(); }}>
            <input className="field mono" value={entry} placeholder={ENTRY_HINT[tool][Math.min(draft?.points.length ?? 0, ENTRY_HINT[tool].length - 1)] ?? ''} onChange={(e) => setEntry(e.target.value)} title="Exact entry: type and press Enter" />
          </form>
        )}
        <span className="spacer" />
        {cursor && tool !== 'select' && <span className="muted small mono">{cursor.kind !== 'grid' && cursor.kind !== 'free' ? `${cursor.kind} ` : ''}({fmt(cursor.pt[0])}, {fmt(cursor.pt[1])})</span>}
        {showVideo && <span className="muted small">Smooth preview (manim render)</span>}
      </div>
      <div className="viewport" ref={wrapRef}>
        <div
          data-tour="canvas"
          className={`stage ${tool === 'orbit' ? 'orbiting' : tool !== 'select' ? 'drawing' : ''}`}
          style={{ width: size.w, height: size.h, background: doc.config.background_color }}
          onDragOver={(e) => {
            if (!e.dataTransfer.types.includes(DND_TYPE)) return;
            e.preventDefault();
            setDropPoint(snapPt(localPoint(e, e.currentTarget)));
          }}
          onDragLeave={() => setDropPoint(null)}
          onDrop={(e) => {
            setDropPoint(null);
            const raw = e.dataTransfer.getData(DND_TYPE);
            if (!raw) return;
            e.preventDefault();
            const payload = JSON.parse(raw) as DragPayload;
            const p = localPoint(e, e.currentTarget);
            const under = hitTest(p);
            const sel = getState().doc.objects.find((o) => o.id === selectedId);
            if (payload.kind === 'mobject') addObject(payload.name, snapPt(p), under?.name ?? sel?.name);
            else {
              const target = under?.name ?? sel?.name;
              if (!target) return setState({ toast: 'Drop animations onto an object' });
              addAnimation(payload.name, target);
            }
          }}
        >
          {frame?.image && <img className={`frame ${error ? 'stale' : ''}`} src={frame.image} draggable={false} alt="" style={tool === 'frame' ? { transform: 'scale(0.5)' } : undefined} />}
          <FrameStatus />
          {video?.url && <video ref={videoRef} className={`frame ${showVideo ? '' : 'hidden'}`} src={video.url} preload="auto" muted playsInline />}
          <svg className="overlay" width={size.w} height={size.h} onPointerDown={onDown} onPointerMove={onMove} onPointerUp={onUp}
            onPointerLeave={() => setCursor(null)}
            onPointerCancel={() => { setState({ previewDoc: null }); setDrag(null); setGeoDrag(null); setMarquee(null); }}
            onContextMenu={onContext}
            onDoubleClick={() => tool === 'select' && (document.querySelector('.inspector .scroll') as HTMLElement | null)?.focus()}
          >
            {tool === 'frame' && (() => {
              const h = picture.width / aspect;
              const [x0, y0] = toPx(picture.center[0] - picture.width / 2, picture.center[1] + h / 2), [x1, y1] = toPx(picture.center[0] + picture.width / 2, picture.center[1] - h / 2);
              return (
                <g className="framing">
                  {visible.map((o) => { const [a, b] = toPx(o.box![0], o.box![3]), [c, d] = toPx(o.box![2], o.box![1]); return <rect key={o.id} className="outline" x={a} y={b} width={Math.max(1, c - a)} height={Math.max(1, d - b)} />; })}
                  <rect className="picture" x={x0} y={y0} width={x1 - x0} height={y1 - y0} />
                  {[[x0, y0], [x1, y0], [x0, y1], [x1, y1]].map(([x, y], i) => <rect key={i} className="handle" x={x - 5} y={y - 5} width={10} height={10} style={{ cursor: i === 0 || i === 3 ? 'nwse-resize' : 'nesw-resize' }} />)}
                  <text className="box-label" x={x0} y={y0 - 8}>{fmt(picture.width)} wide at ({fmt(picture.center[0])}, {fmt(picture.center[1])})</text>
                </g>
              );
            })()}
            {(drag?.moved || dropPoint || (tool !== 'select' && tool !== 'frame' && snap)) && !view && <Grid toPx={toPx} cam={cam} />}
            {visible.map((o) => {
              if (selIds.includes(o.id) || o.id !== hover) return null;
              const [x0, y0] = toPx(o.box![0], o.box![3]);
              const [x1, y1] = toPx(o.box![2], o.box![1]);
              return <rect key={o.id} x={x0 - 4} y={y0 - 4} width={x1 - x0 + 8} height={y1 - y0 + 8} className="hover-box" />;
            })}
            {selIds.length > 1 && visible.filter((o) => selIds.includes(o.id)).map((o) => {
              const [x0, y0] = toPx(o.box![0], o.box![3]);
              const [x1, y1] = toPx(o.box![2], o.box![1]);
              return (
                <g key={o.id}>
                  <rect x={x0 - 4} y={y0 - 4} width={x1 - x0 + 8} height={y1 - y0 + 8} className="sel-box multi" />
                  <text x={x0 - 4} y={y0 - 8} className="box-label">{selIds.indexOf(o.id) + 1}. {o.name}</text>
                </g>
              );
            })}
            {/* Drawing tools own every click: no handles to grab while drawing. */}
            {tool === 'select' && selInfo && selIds.length === 1 && (
              selObj && isRedraw(selObj) ? (
                <ConstructedBox name={selInfo.name} box={selInfo.box!} toPx={toPx} />
              ) : (
                <Handles
                  name={selInfo.name}
                  bare={!!chosen}
                  box={drag?.id === selInfo.id && !drag.part ? dragBox(drag) : selInfo.box!}
                  rotation={drag?.id === selInfo.id && !drag.part ? drag.delta.rotate ?? 0 : 0}
                  toPx={toPx}
                  moveOnly={!!selObj && isFollow(selObj)}
                  turned={!!view}
                  point={selInfo.geom?.kind === 'point'}
                  onDown={(e, h) => { deeperRef.current = h === 'move' && !selInfo.parts?.length; beginDrag(e, selInfo, h); }}
                />
              )
            )}
            {tool === 'select' && chosen && selectedPart && selIds.length === 1 && (
              <Handles name={selectedPart} box={drag?.part ? dragBox(drag) : chosen.box} rotation={drag?.part ? drag.delta.rotate ?? 0 : 0} toPx={toPx}
                moveOnly={false} turned={!!view} point={false} onDown={(e, h) => { deeperRef.current = h === 'move'; beginPartDrag(e, h); }} />
            )}
            {tool === 'select' && selInfo?.parts && selIds.length === 1 && selInfo.parts.map((pt) => {
              if (!pt.box) return null;
              const [x0, y0] = toPx(pt.box[0], pt.box[3]);
              const [x1, y1] = toPx(pt.box[2], pt.box[1]);
              const on = selection?.kind === 'object' && selection.terms?.includes(pt.id);
              return <rect key={pt.id} x={x0 - 2} y={y0 - 2} width={x1 - x0 + 4} height={y1 - y0 + 4} className={`term-box ${on ? 'on' : ''}`}><title>Click to select this term (Alt-click to add)</title></rect>;
            })}
            {(frame?.made ?? []).filter((o) => o.name === held || stepSel.has(o.step)).map((o) => {
              const [x0, y0] = toPx(o.box[0], o.box[3]), [x1, y1] = toPx(o.box[2], o.box[1]);
              return (
                <g key={o.name} pointerEvents="none">
                  <rect className="part-box" x={x0 - 3} y={y0 - 3} width={x1 - x0 + 6} height={y1 - y0 + 6} />
                  {(o.name === held) && <text className="made-name" x={x0 - 3} y={y0 - 8}>{o.name}</text>}
                </g>
              );
            })}
            {([[partBox, partOwner, 'part-box']] as const).map(([part, owner, look]) => {
              if (!part || !owner) return null;
              const now = inside?.parts.find((x) => x.expr === part.expr)?.box; // where it is by now
              if (now) {
                const [x0, y0] = toPx(now[0], now[3]), [x1, y1] = toPx(now[2], now[1]);
                return <rect key={look} x={x0 - 4} y={y0 - 4} width={x1 - x0 + 8} height={y1 - y0 + 8} className={look} />;
              }
              if (view) return null;
              const from = part.whole;
              const at = (v: number, i: 0 | 1) => {
                const span = from[i + 2] - from[i];
                return span > 1e-6 ? owner[i] + ((v - from[i]) / span) * (owner[i + 2] - owner[i]) : (owner[i] + owner[i + 2]) / 2;
              };
              const [x0, y0] = toPx(at(part.box[0], 0), at(part.box[3], 1));
              const [x1, y1] = toPx(at(part.box[2], 0), at(part.box[1], 1));
              return <rect key={look} x={x0 - 4} y={y0 - 4} width={x1 - x0 + 8} height={y1 - y0 + 8} className={look} />;
            })}
            {handles.map((h) => {
              const [x, y] = levelPx(h.pt, selInfo?.z);
              if (h.kind === 'bound') {
                return (
                  <g key={h.id} className="bound-handle" onPointerDown={(e) => startHandleDrag(e, selInfo!.id, h.id)}>
                    <line x1={x} x2={x} y1={y} y2={y - 60} />
                    <rect x={x - 6} y={y - 6} width={12} height={12} rx={2}><title>{h.title}</title></rect>
                  </g>
                );
              }
              if (h.from) {
                const [fx, fy] = levelPx(h.from, selInfo?.z);
                return (
                  <g key={h.id}>
                    <line className="pull" x1={fx} y1={fy} x2={x} y2={y} />
                    <rect x={x - 4.5} y={y - 4.5} width={9} height={9} transform={`rotate(45 ${x} ${y})`} className="geo-handle pull-handle" onPointerDown={(e) => startHandleDrag(e, selInfo!.id, h.id)}><title>{h.title}</title></rect>
                  </g>
                );
              }
              return (
                <circle key={h.id} cx={x} cy={y} r={6} className={`geo-handle ${h.kind}`} onPointerDown={(e) => startHandleDrag(e, selInfo!.id, h.id)}>
                  <title>{h.title}</title>
                </circle>
              );
            })}
            {drag?.moved && drag.guides?.map((g) => {
              const [x0, y0] = g.axis ? toPx(g.from, g.at) : toPx(g.at, g.to), [x1, y1] = g.axis ? toPx(g.to, g.at) : toPx(g.at, g.from);
              return <line key={g.axis} className="guide" x1={x0} y1={y0} x2={x1} y2={y1} />;
            })}
            {drag?.moved && (
              <text className="coord" x={toPx(dragBox(drag)[2], 0)[0] + 10} y={toPx(0, dragBox(drag)[3])[1] - 10}>
                {record ? '● ' : ''}{deltaLabel(drag)}
              </text>
            )}
            {marquee && (() => {
              const [x0, y0] = toPx(Math.min(marquee.a[0], marquee.b[0]), Math.max(marquee.a[1], marquee.b[1]));
              const [x1, y1] = toPx(Math.max(marquee.a[0], marquee.b[0]), Math.min(marquee.a[1], marquee.b[1]));
              return <rect className="canvas-marquee" x={x0} y={y0} width={x1 - x0} height={y1 - y0} />;
            })()}
            {tool !== 'select' && tool !== 'frame' && <DraftPreview tool={tool} pts={stroke ?? draftPts} live={stroke ? undefined : live} toPx={floorPx} />}
            {tool !== 'select' && cursor && (
              <g className={`snap-mark ${cursor.kind}`}>
                <circle cx={floorPx(...cursor.pt)[0]} cy={floorPx(...cursor.pt)[1]} r={cursor.obj || cursor.curve || cursor.meet ? 7 : 4} />
              </g>
            )}
            {dropPoint && (
              <g>
                <circle cx={toPx(...dropPoint)[0]} cy={toPx(...dropPoint)[1]} r={5} className="drop-dot" />
                <text className="coord" x={toPx(...dropPoint)[0] + 8} y={toPx(...dropPoint)[1] - 8}>({fmt(dropPoint[0])}, {fmt(dropPoint[1])})</text>
              </g>
            )}
          </svg>
          {menu && <CanvasMenu x={menu.x} y={menu.y} onClose={() => setMenu(null)} />}
          {doc.objects.length === 0 && !dropPoint && tool === 'select' && (
            <div className="empty-hint">Draw with the tools above, or drag a manim object here<br /><span className="muted">or double-click one in the library (press / to search it): Circle, MathTex, Axes</span></div>
          )}
        </div>
        {(error || diag) && (
          <div className={`error-bar ${!error ? 'warn' : ''}`} onClick={() => {
            if (!error) return;
            if (error.kind === 'object' && error.id) setState({ selection: { kind: 'object', id: error.id } });
            if ((error.kind === 'step' || error.kind === 'anim') && error.id) setState({ selection: { kind: 'clips', ids: [error.id] } });
            if (error.kind === 'header') setState({ centerTab: 'code' });
          }}>
            {error ? <><b>Error</b> {error.message}</> : <><b>{diag!.level === 'error' ? 'Construction error' : 'Note'}</b> {diag!.message}</>}
          </div>
        )}
      </div>
      <Transport />
    </div>
  );
}

type Rec = ((param: string, value: number) => void) | null;
const fmtN = (v: number) => Math.round(v * 1000) / 1000;
const fmtV = (p: Pt, z = 0) => `np.array([${fmt(p[0])}, ${fmt(p[1])}, ${fmt(z)}])`;

/** Offset between where a free shape's arguments say it is and where it is drawn now (animations may have moved it). */
function frameOffset(shape: Shape, info: ObjInfo): Pt {
  const g = info.geom;
  let c: Pt | null = null;
  if (g?.kind === 'line') c = [(g.start[0] + g.end[0]) / 2, (g.start[1] + g.end[1]) / 2];
  else if (g?.kind === 'circle') c = g.center;
  else if (info.box) c = [(info.box[0] + info.box[2]) / 2, (info.box[1] + info.box[3]) / 2];
  if (shape.kind === 'path' || shape.kind === 'curve') { // (a curve’s box isn’t its points’: where it starts says how far it has moved)
    const at = info.path?.[0];
    if (!at) return [0, 0];
    const first = shape.kind === 'curve' ? shape.points[0].pt : shape.vertices[0];
    const by: Pt = [at[0] - first[0], at[1] - first[1]];
    return Math.hypot(...by) < 0.02 ? [0, 0] : by;
  }
  if (!c || shape.kind === 'line' && g?.kind !== 'line') return [0, 0];
  const s = shapeCenter(shape);
  const off: Pt = [c[0] - s[0], c[1] - s[1]];
  return Math.hypot(off[0], off[1]) < 0.02 ? [0, 0] : off; // arrow tips etc. shift the box slightly
}

type AxesInfo = NonNullable<ObjInfo['axes']>;
/** Scene point → axes coordinates (affine inverse; number lines use x only). */
export function toAxes(a: AxesInfo, p: Pt): Pt {
  const dx = p[0] - a.origin[0], dy = p[1] - a.origin[1];
  const det = a.ux[0] * a.uy[1] - a.ux[1] * a.uy[0];
  if (Math.abs(det) < 1e-12) {
    const l2 = a.ux[0] ** 2 + a.ux[1] ** 2 || 1;
    return [(dx * a.ux[0] + dy * a.ux[1]) / l2, 0];
  }
  return [(dx * a.uy[1] - dy * a.uy[0]) / det, (a.ux[0] * dy - a.ux[1] * dx) / det];
}
export const fromAxes = (a: AxesInfo, c: Pt): Pt => [a.origin[0] + c[0] * a.ux[0] + c[1] * a.uy[0], a.origin[1] + c[0] * a.ux[1] + c[1] * a.uy[1]];

function DraftPreview({ tool, pts, live, toPx }: { tool: Tool; pts: Pt[]; live?: Pt; toPx: (x: number, y: number) => [number, number] }) {
  if (!pts.length) return null;
  const all = live ? [...pts, live] : pts;
  const px = all.map((p) => toPx(...p));
  if (tool === 'circle' && px.length >= 2) {
    const r = Math.hypot(px[1][0] - px[0][0], px[1][1] - px[0][1]);
    return <g className="draft"><circle cx={px[0][0]} cy={px[0][1]} r={r} /><line x1={px[0][0]} y1={px[0][1]} x2={px[1][0]} y2={px[1][1]} /><text className="coord" x={px[1][0] + 8} y={px[1][1] - 8}>r = {fmt(Math.hypot(all[1][0] - all[0][0], all[1][1] - all[0][1]))}</text></g>;
  }
  if (tool === 'rect' && px.length >= 2) {
    const [a, b] = px;
    return <g className="draft"><rect x={Math.min(a[0], b[0])} y={Math.min(a[1], b[1])} width={Math.abs(b[0] - a[0])} height={Math.abs(b[1] - a[1])} /><text className="coord" x={b[0] + 8} y={b[1] - 8}>{fmt(Math.abs(all[1][0] - all[0][0]))} × {fmt(Math.abs(all[1][1] - all[0][1]))}</text></g>;
  }
  const d = px.map((p, i) => `${i ? 'L' : 'M'}${p[0]},${p[1]}`).join(' ');
  const len = all.length >= 2 ? Math.hypot(all[all.length - 1][0] - all[all.length - 2][0], all[all.length - 1][1] - all[all.length - 2][1]) : 0;
  return (
    <g className="draft">
      <path d={d} />
      {px.slice(0, pts.length).map((p, i) => <circle key={i} cx={p[0]} cy={p[1]} r={3.5} />)}
      {all.length >= 2 && <text className="coord" x={px[px.length - 1][0] + 8} y={px[px.length - 1][1] - 8}>{fmt(len)}</text>}
    </g>
  );
}

function CanvasMenu({ x, y, onClose }: { x: number; y: number; onClose: () => void }) {
  useEffect(() => {
    const close = () => onClose();
    window.addEventListener('pointerdown', close);
    return () => window.removeEventListener('pointerdown', close);
  }, [onClose]);
  const s = getState();
  const ids = selectedObjectIds();
  const actions = currentActions();
  const groups = ['Arrange', 'Couple', 'Connect', 'Measure', 'Annotate', 'Camera', 'Terms'] as const;
  const objs = ids.map((id) => s.doc.objects.find((o) => o.id === id)).filter(Boolean) as SceneObject[];
  const coupled = objs.filter(isCoupled).map((o) => o.id);
  const uncoupled = objs.filter((o) => o.link && !isCoupled(o)).map((o) => o.id);
  const item = (label: string, fn: () => void, hint?: string, key?: string) => (
    <div key={key ?? label} className="menu-item" title={hint} onPointerDown={(e) => { e.stopPropagation(); fn(); onClose(); }}>
      <span>{label}</span>
    </div>
  );
  return (
    <div className="menu canvas-menu" style={{ left: x, top: y }} onPointerDown={(e) => e.stopPropagation()}>
      {groups.map((g) => {
        const list = actions.filter((a: Action) => a.group === g);
        if (!list.length) return null;
        return (
          <div key={g}>
            <div className="menu-head">{g}</div>
            {list.map((a) => item(a.label, a.run, a.hint, a.id))}
          </div>
        );
      })}
      <div className="menu-sep" />
      {item('Duplicate', () => duplicateObjects(ids), undefined, 'dup')}
      {coupled.length > 0 && item('Uncouple', () => uncoupleObjects(coupled), 'Pause the relationship: it stays where it is and can be edited freely; Couple again restores it', 'unc')}
      {uncoupled.length > 0 && item('Couple again', () => coupleObjects(uncoupled), 'Restore the paused relationship', 'cpl')}
      {objs.some((o) => o.link) && item('Forget relationship', () => detachObjects(ids), 'Make it an independent object for good (keeps its current place)', 'det')}
      {item('Save as construction…', () => setState({ panel: 'save-construction', panelData: ids }), 'Reuse these objects (with what they are built from) later', 'save')}
      {item('Delete', () => deleteSelection(), undefined, 'del')}
    </div>
  );
}

function ConstructedBox({ name, box, toPx }: { name: string; box: Box; toPx: (x: number, y: number) => [number, number] }) {
  const [x0, y0] = toPx(box[0], box[3]);
  const [x1, y1] = toPx(box[2], box[1]);
  return (
    <g>
      <rect x={x0 - 5} y={y0 - 5} width={x1 - x0 + 10} height={y1 - y0 + 10} className="sel-box constructed" />
      <text x={x0 - 5} y={y0 - 9} className="box-label">{name} · constructed</text>
    </g>
  );
}

function Handles({ name, box, rotation, toPx, onDown, moveOnly, point, turned, bare }: {
  name: string;
  bare?: boolean; // only its outline: a part of it is selected
  box: Box;
  rotation: number;
  toPx: (x: number, y: number) => [number, number];
  onDown: (e: React.PointerEvent, h: Handle) => void;
  moveOnly?: boolean;
  point?: boolean;
  turned?: boolean;
}) {
  const [x0, y0] = toPx(box[0], box[3]);
  const [x1, y1] = toPx(box[2], box[1]);
  const pad = 5;
  const L = x0 - pad, T = y0 - pad, R = x1 + pad, B = y1 + pad;
  const mx = (L + R) / 2, my = (T + B) / 2;
  const small = R - L < 28 || B - T < 28;
  const pts: [Handle, number, number, string][] = [
    ['nw', L, T, 'nwse-resize'], ['ne', R, T, 'nesw-resize'], ['sw', L, B, 'nesw-resize'], ['se', R, B, 'nwse-resize'],
  ];
  if (!small && !turned) pts.push(['n', mx, T, 'ns-resize'], ['s', mx, B, 'ns-resize'], ['w', L, my, 'ew-resize'], ['e', R, my, 'ew-resize']);
  const showScale = !moveOnly && !point && !bare;
  return (
    <g transform={rotation ? `rotate(${-rotation} ${mx} ${my})` : undefined}>
      <rect x={L} y={T} width={R - L} height={B - T} className={`sel-box ${bare ? 'multi' : ''}`} onPointerDown={(e) => onDown(e, 'move')} />
      {!bare && <text x={L} y={T - 8} className="box-label">{name}{moveOnly ? ' · attached' : turned ? ' · Shift-drag: up and down' : ''}</text>}
      {showScale && (
        <>
          <line x1={mx} y1={T} x2={mx} y2={T - 22} className="rot-stem" />
          <circle cx={mx} cy={T - 26} r={5.5} className="handle rot" onPointerDown={(e) => onDown(e, 'rot')}>
            <title>Rotate (snaps to 15°)</title>
          </circle>
          {pts.map(([h, x, y, cursor]) => (
            <rect key={h} x={x - 4.5} y={y - 4.5} width={9} height={9} className="handle" style={{ cursor }} onPointerDown={(e) => onDown(e, h)}>
              <title>{h.length === 2 ? 'Scale' : 'Stretch'}</title>
            </rect>
          ))}
        </>
      )}
    </g>
  );
}

/**
 * Whether the picture is the frame at the playhead: a note while a new one is on its way (after a moment, so quick
 * answers don't flash it), and Retry when the backend didn't answer.
 */
function FrameStatus() {
  const failed = useStore((s) => s.frameFailed);
  const behind = useStore((s) => !s.playing && !s.showVideo && !!s.frameAt && (s.frameAt.doc !== (s.previewDoc ?? s.doc) || Math.abs(s.frameAt.time - s.time) > 1e-6));
  if (failed) {
    return (
      <div className="frame-status failed" role="alert">
        This frame couldn’t be drawn: {failed}
        <button className="small" onClick={() => { setState({ frameFailed: null }); requestFrame(); }}>Retry</button>
      </div>
    );
  }
  return behind ? <div className="frame-status updating" role="status">Updating this frame…</div> : null;
}

/** Premiere-style transport under the program monitor. */
function Transport() {
  const time = useStore((s) => s.time);
  const playing = useStore((s) => s.playing);
  const doc = useStore((s) => s.doc);
  const timeline = useStore((s) => s.timeline);
  const range = useStore((s) => s.range);
  const loop = useStore((s) => s.loop);
  const playingRange = useStore((s) => s.playingRange);
  const end = sequenceEnd(doc, timeline);
  const pts = editPoints(doc, timeline);
  const go = (t: number) => setState({ time: frameSnap(Math.max(0, Math.min(end, t))), showVideo: false });
  const area = workArea();
  const len = area.end - area.start;
  const frames = Math.round(len * fps());
  const readout = !area.set
    ? 'No range: playback and export use the whole scene'
    : `${range.in === null ? 'Start' : `In ${timecode(area.start)}`} → ${range.out === null ? 'end' : `Out ${timecode(area.end)}`}: ${Math.round(len * 100) / 100} s, ${frames} frame${frames === 1 ? '' : 's'} (the frame at Out is not included; export still renders the whole scene)`;
  return (
    <div className="transport">
      <span className="tc blue">{timecode(time)}</span>
      <div className="transport-btns">
        <button className="icon" title="Go to start (Home)" onClick={() => go(0)}>⏮</button>
        <button className="icon" title="Previous edit point (↑)" onClick={() => go([...pts].reverse().find((p) => p < time - 1e-6) ?? 0)}>⇤</button>
        <button className="icon" title="Step back one frame (←)" onClick={() => go(time - 1 / fps())}>◀︎</button>
        <button className="icon play" title="Play / pause (Space)" onClick={() => setPlaying(!playing)}>{playing ? '❚❚' : '▶'}</button>
        <button className="icon" title="Step forward one frame (→)" onClick={() => go(time + 1 / fps())}>▶︎</button>
        <button className="icon" title="Next edit point (↓)" onClick={() => go(pts.find((p) => p > time + 1e-6) ?? end)}>⇥</button>
        <button className="icon" title="Go to end (End)" onClick={() => go(end)}>⏭</button>
        <span className="sep" />
        <button className={`icon ${range.in !== null ? 'on' : ''}`} aria-label="Set In (I)" title="Set In at the playhead (I); Shift+I goes to it" onClick={() => setRangePoint('in')}>{'{'}</button>
        <button className={`icon ${range.out !== null ? 'on' : ''}`} aria-label="Set Out (O)" title="Set Out at the playhead (O); Shift+O goes to it" onClick={() => setRangePoint('out')}>{'}'}</button>
        <button className={`icon ${playingRange ? 'on' : ''}`} aria-label="Play In to Out" title={`Play In to Out (Shift+Space)${area.set ? '' : ': set In (I) or Out (O) first'}`} disabled={!area.set} onClick={() => (playingRange ? setPlaying(false) : playRange())}>{'{▶}'}</button>
        <button className={`icon ${loop ? 'on' : ''}`} aria-label="Loop" aria-pressed={loop} title={loop ? 'Loop is on: playback starts over at the end (at In, when there is a range)' : 'Loop playback'} onClick={() => setState({ loop: !loop })}>⟲</button>
        <button className="icon" aria-label="Clear In and Out" title="Clear In and Out" disabled={!area.set} onClick={clearRange}>{'{×}'}</button>
      </div>
      <span className={`muted small range-readout ${area.set ? 'set' : ''}`} role="status" title={readout}>{area.set ? readout : ''}</span>
      <span className="tc">{timecode(end)}</span>
    </div>
  );
}

function Grid({ toPx, cam }: { toPx: (x: number, y: number) => [number, number]; cam: { center: [number, number]; width: number; height: number } }) {
  const lines = [];
  const x0 = Math.floor(cam.center[0] - cam.width / 2), x1 = Math.ceil(cam.center[0] + cam.width / 2);
  const y0 = Math.floor(cam.center[1] - cam.height / 2), y1 = Math.ceil(cam.center[1] + cam.height / 2);
  for (let x = x0; x <= x1; x++) {
    const [px] = toPx(x, 0);
    lines.push(<line key={'x' + x} x1={px} x2={px} y1={0} y2="100%" className={x === 0 ? 'grid axis' : 'grid'} />);
  }
  for (let y = y0; y <= y1; y++) {
    const [, py] = toPx(0, y);
    lines.push(<line key={'y' + y} y1={py} y2={py} x1={0} x2="100%" className={y === 0 ? 'grid axis' : 'grid'} />);
  }
  return <g>{lines}</g>;
}

const area = (b: number[]) => (b[2] - b[0]) * (b[3] - b[1]);
