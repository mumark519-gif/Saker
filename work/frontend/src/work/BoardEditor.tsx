import { useRef, useState, type PointerEvent as ReactPointerEvent } from "react";
import { ArrowRight, Maximize, Minus, Plus, Square, StickyNote, Trash2, Type } from "lucide-react";
import type { EditableArtifact } from "./api";
import { saveLabel, useLiveSave } from "./liveSave";

type Shape = { id: string; type: "note" | "box" | "text"; x: number; y: number; w: number; h: number; text: string; color: string };
type Arrow = { id: string; type: "arrow"; from: string; to: string; text: string };
type Item = Shape | Arrow;
type Board = { items: Item[] };
const parse = (text: string): Board => { try { const d = JSON.parse(text); return { items: Array.isArray(d?.items) ? d.items : [] }; } catch { return { items: [] }; } };
const COLORS: Record<string, string> = { yellow: "#f4d35e", green: "#7bd389", blue: "#7cb4f2", pink: "#f2a7c3", purple: "#b9a3f2", orange: "#f5a65b", gray: "#c9c7c0", white: "#fafaf7" };
const isShape = (i: Item): i is Shape => i.type !== "arrow";

function edge(a: Shape, b: Shape): [number, number, number, number] {
  const toward = (box: Shape, tx: number, ty: number): [number, number] => {
    const cx = box.x + box.w / 2, cy = box.y + box.h / 2, dx = tx - cx, dy = ty - cy;
    if (!dx && !dy) return [cx, cy];
    const s = Math.min(dx ? box.w / 2 / Math.abs(dx) : Infinity, dy ? box.h / 2 / Math.abs(dy) : Infinity);
    return [cx + dx * s, cy + dy * s];
  };
  const [sx, sy] = toward(a, b.x + b.w / 2, b.y + b.h / 2);
  const [ex, ey] = toward(b, a.x + a.w / 2, a.y + a.h / 2);
  return [sx, sy, ex, ey];
}

/** A whiteboard: sticky notes, boxes and text you drag around, arrows between them. Drag empty space to pan, wheel to zoom. */
export default function BoardEditor({ item, onSaved }: { item: EditableArtifact; onSaved?: (a: EditableArtifact) => void }) {
  const { doc, change, state, reload } = useLiveSave<Board>(item, parse, onSaved);
  const [view, setView] = useState(() => {
    const shapes = doc.items.filter(isShape);
    return { x: shapes.length ? Math.min(...shapes.map(s => s.x)) - 60 : -40, y: shapes.length ? Math.min(...shapes.map(s => s.y)) - 60 : -40, z: 1 };
  });
  const [selected, setSelected] = useState<string[]>([]);
  const [editing, setEditing] = useState<string | null>(null);
  const [connecting, setConnecting] = useState(false);
  const drag = useRef<{ kind: "pan" | "move" | "resize"; id?: string; sx: number; sy: number; ox: number; oy: number; ow?: number; oh?: number } | null>(null);
  const svg = useRef<SVGSVGElement>(null);
  const shapes = doc.items.filter(isShape);
  const byId = new Map(shapes.map(s => [s.id, s]));

  const point = (e: { clientX: number; clientY: number }) => {
    const r = svg.current!.getBoundingClientRect();
    return { x: view.x + (e.clientX - r.left) / view.z, y: view.y + (e.clientY - r.top) / view.z };
  };
  const update = (id: string, patch: Partial<Shape> | Partial<Arrow>) =>
    change(d => ({ items: d.items.map(i => (i.id === id ? ({ ...i, ...patch } as Item) : i)) }));
  const newId = () => `i${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`;

  function add(type: Shape["type"]) {
    const r = svg.current?.getBoundingClientRect();
    const cx = view.x + (r ? r.width / 2 / view.z : 300), cy = view.y + (r ? r.height / 2 / view.z : 200);
    const w = type === "text" ? 240 : 180, h = type === "text" ? 60 : 110;
    // The first free spot near the middle of the view, walking outward on a grid, so new things never cover old ones.
    const free = (x: number, y: number) => shapes.every(o => x + w + 20 <= o.x || o.x + o.w + 20 <= x || y + h + 20 <= o.y || o.y + o.h + 20 <= y);
    let spot = { x: Math.round(cx - w / 2), y: Math.round(cy - h / 2) };
    search: for (let ring = 0; ring < 12; ring++) {
      for (let dy = -ring; dy <= ring; dy++) for (let dx = -ring; dx <= ring; dx++) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) !== ring) continue;
        const x = Math.round(cx - w / 2 + dx * (w + 40)), y = Math.round(cy - h / 2 + dy * (h + 40));
        if (free(x, y)) { spot = { x, y }; break search; }
      }
    }
    const shape: Shape = { id: newId(), type, x: spot.x, y: spot.y, w, h, text: "", color: type === "note" ? "yellow" : "white" };
    change(d => ({ items: [...d.items, shape] }));
    setSelected([shape.id]); setEditing(shape.id);
  }
  function remove() {
    const gone = new Set(selected);
    change(d => ({ items: d.items.filter(i => !gone.has(i.id) && !(i.type === "arrow" && (gone.has(i.from) || gone.has(i.to)))) }));
    setSelected([]);
  }
  function pick(id: string, additive: boolean) {
    if (connecting && selected.length === 1 && selected[0] !== id && byId.has(selected[0])) {
      const arrow: Arrow = { id: newId(), type: "arrow", from: selected[0], to: id, text: "" };
      change(d => ({ items: [...d.items, arrow] }));
      setConnecting(false); setSelected([id]);
      return;
    }
    setSelected(s => (additive ? (s.includes(id) ? s.filter(x => x !== id) : [...s, id]) : [id]));
  }

  function down(e: ReactPointerEvent, id?: string, resize = false) {
    if (editing && editing !== id) setEditing(null);
    e.stopPropagation();
    (e.currentTarget as Element).setPointerCapture?.(e.pointerId);
    if (!id) { setSelected([]); drag.current = { kind: "pan", sx: e.clientX, sy: e.clientY, ox: view.x, oy: view.y }; return; }
    pick(id, e.shiftKey);
    const s = byId.get(id);
    if (s) drag.current = { kind: resize ? "resize" : "move", id, sx: e.clientX, sy: e.clientY, ox: s.x, oy: s.y, ow: s.w, oh: s.h };
  }
  function moveEv(e: ReactPointerEvent) {
    const d = drag.current;
    if (!d) return;
    const dx = (e.clientX - d.sx) / view.z, dy = (e.clientY - d.sy) / view.z;
    if (d.kind === "pan") setView(v => ({ ...v, x: d.ox - dx, y: d.oy - dy }));
    else if (d.kind === "move" && d.id && (Math.abs(dx) + Math.abs(dy) > 2)) update(d.id, { x: Math.round(d.ox + dx), y: Math.round(d.oy + dy) });
    else if (d.kind === "resize" && d.id) update(d.id, { w: Math.max(60, Math.round((d.ow ?? 0) + dx)), h: Math.max(40, Math.round((d.oh ?? 0) + dy)) });
  }
  function zoom(factor: number, at?: { x: number; y: number }) {
    setView(v => {
      const z = Math.min(3, Math.max(0.25, v.z * factor));
      const r = svg.current?.getBoundingClientRect();
      const c = at ?? { x: v.x + (r ? r.width / 2 / v.z : 0), y: v.y + (r ? r.height / 2 / v.z : 0) };
      return { z, x: c.x - (c.x - v.x) * (v.z / z), y: c.y - (c.y - v.y) * (v.z / z) };
    });
  }
  function fit() {
    if (!shapes.length || !svg.current) { setView({ x: -40, y: -40, z: 1 }); return; }
    const r = svg.current.getBoundingClientRect();
    const x0 = Math.min(...shapes.map(s => s.x)) - 40, y0 = Math.min(...shapes.map(s => s.y)) - 40;
    const x1 = Math.max(...shapes.map(s => s.x + s.w)) + 40, y1 = Math.max(...shapes.map(s => s.y + s.h)) + 40;
    const z = Math.min(2, Math.max(0.25, Math.min(r.width / (x1 - x0), r.height / (y1 - y0))));
    setView({ x: x0, y: y0, z });
  }

  const one = selected.length === 1 ? doc.items.find(i => i.id === selected[0]) : undefined;
  const r = svg.current?.getBoundingClientRect();
  const vb = `${view.x} ${view.y} ${(r?.width ?? 800) / view.z} ${(r?.height ?? 500) / view.z}`;

  return (
    <div className="sk-board" tabIndex={0} onKeyDown={e => {
      if (editing) return;
      if ((e.key === "Delete" || e.key === "Backspace") && selected.length) { e.preventDefault(); remove(); }
      if (e.key === "Escape") { setSelected([]); setConnecting(false); }
      if (e.key === "Enter" && one && isShape(one)) { e.preventDefault(); setEditing(one.id); }
    }}>
      <div className="sk-board-bar">
        <button type="button" className="fw-btn fw-btn-quiet" onClick={() => add("note")}><StickyNote size={14} />Note</button>
        <button type="button" className="fw-btn fw-btn-quiet" onClick={() => add("box")}><Square size={14} />Box</button>
        <button type="button" className="fw-btn fw-btn-quiet" onClick={() => add("text")}><Type size={14} />Text</button>
        <button type="button" className="fw-btn fw-btn-quiet" aria-pressed={connecting} disabled={!one || !isShape(one)}
                title="Select a shape, press Connect, then click another shape" onClick={() => setConnecting(c => !c)}><ArrowRight size={14} />{connecting ? "Click the target" : "Connect"}</button>
        {one && isShape(one) && (
          <span className="sk-board-colors" role="radiogroup" aria-label="Color">
            {Object.entries(COLORS).map(([name, hex]) => (
              <button key={name} type="button" role="radio" aria-checked={one.color === name} aria-label={name} style={{ background: hex }} onClick={() => update(one.id, { color: name })} />
            ))}
          </span>
        )}
        {selected.length > 0 && <button type="button" className="sk-icon-btn" aria-label="Delete" onClick={remove}><Trash2 size={15} /></button>}
        <span className="sk-live-state" data-state={state}>{saveLabel(state)}{state === "conflict" && <button type="button" onClick={() => void reload()}>Reload</button>}</span>
        <span className="sk-board-zoom">
          <button type="button" className="sk-icon-btn" aria-label="Zoom out" onClick={() => zoom(1 / 1.2)}><Minus size={15} /></button>
          <span>{Math.round(view.z * 100)}%</span>
          <button type="button" className="sk-icon-btn" aria-label="Zoom in" onClick={() => zoom(1.2)}><Plus size={15} /></button>
          <button type="button" className="sk-icon-btn" aria-label="Fit everything" onClick={fit}><Maximize size={15} /></button>
        </span>
      </div>
      <svg ref={svg} className="sk-board-canvas" viewBox={vb} onPointerDown={e => down(e)} onPointerMove={moveEv} onPointerUp={() => { drag.current = null; }}
           onWheel={e => { if (e.ctrlKey || e.metaKey || Math.abs(e.deltaY) > 0) zoom(e.deltaY > 0 ? 1 / 1.1 : 1.1, point(e)); }} role="img" aria-label={`Whiteboard with ${shapes.length} items`}>
        <defs>
          <pattern id="sk-dots" width="24" height="24" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r="1" className="sk-board-dot" /></pattern>
          <marker id="sk-head" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L10,5 L0,10 z" className="sk-board-arrowhead" /></marker>
        </defs>
        <rect x={view.x - 5000} y={view.y - 5000} width={20000} height={20000} fill="url(#sk-dots)" />
        {doc.items.filter((i): i is Arrow => i.type === "arrow").map(a => {
          const s = byId.get(a.from), t = byId.get(a.to);
          if (!s || !t) return null;
          const [x1, y1, x2, y2] = edge(s, t);
          return (
            <g key={a.id} className="sk-board-arrow" data-on={selected.includes(a.id) || undefined} onPointerDown={e => { e.stopPropagation(); pick(a.id, e.shiftKey); }}>
              <line x1={x1} y1={y1} x2={x2} y2={y2} className="sk-board-hit" />
              <line x1={x1} y1={y1} x2={x2} y2={y2} markerEnd="url(#sk-head)" />
            </g>
          );
        })}
        {shapes.map(s => {
          const on = selected.includes(s.id);
          return (
            <g key={s.id} className={`sk-board-shape sk-board-kind-${s.type}`} data-on={on || undefined}
               onPointerDown={e => down(e, s.id)} onDoubleClick={e => { e.stopPropagation(); setEditing(s.id); }}>
              {s.type !== "text" && <rect x={s.x} y={s.y} width={s.w} height={s.h} rx={s.type === "note" ? 4 : 10} fill={COLORS[s.color] ?? COLORS.white} />}
              {s.type === "text" && on && <rect x={s.x} y={s.y} width={s.w} height={s.h} className="sk-board-textframe" />}
              <foreignObject x={s.x} y={s.y} width={s.w} height={s.h}>
                {editing === s.id
                  ? <textarea autoFocus className="sk-board-input" defaultValue={s.text} aria-label="Text"
                              onPointerDown={e => e.stopPropagation()}
                              onBlur={e => { update(s.id, { text: e.target.value }); setEditing(null); }}
                              onKeyDown={e => { if (e.key === "Escape" || (e.key === "Enter" && (e.metaKey || e.ctrlKey))) e.currentTarget.blur(); }} />
                  : <div className="sk-board-text">{s.text || (on ? "Double-click to write" : "")}</div>}
              </foreignObject>
              {on && <rect x={s.x + s.w - 7} y={s.y + s.h - 7} width={12} height={12} rx={2} className="sk-board-handle" onPointerDown={e => down(e, s.id, true)} />}
            </g>
          );
        })}
      </svg>
      {!shapes.length && <p className="sk-board-empty">Add a note to start. Double-click to write, drag to move, Connect to draw an arrow.</p>}
    </div>
  );
}
