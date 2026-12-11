import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Plus } from "lucide-react";
import type { EditableArtifact } from "./api";
import { colName, computeAll, literal, type SheetData } from "./sheetFormula";
import { saveLabel, useLiveSave } from "./liveSave";

type Book = { sheets: SheetData[] };
const parse = (text: string): Book => { try { const d = JSON.parse(text); return d?.sheets?.length ? d : { sheets: [{ name: "Sheet1", cells: [[""]] }] }; } catch { return { sheets: [{ name: "Sheet1", cells: [[""]] }] }; } };
const MIN_ROWS = 30, MIN_COLS = 10;

/** A spreadsheet you edit yourself: click a cell and type, = starts a formula, arrows and Enter move, values compute live. */
export default function SheetEditor({ item, onSaved }: { item: EditableArtifact; onSaved?: (a: EditableArtifact) => void }) {
  const { doc, change, state, reload } = useLiveSave<Book>(item, parse, onSaved);
  const [tab, setTab] = useState(0);
  const [sel, setSel] = useState<[number, number]>([0, 0]);
  const [editing, setEditing] = useState<string | null>(null);
  const grid = useRef<HTMLDivElement>(null);
  const sheet = doc.sheets[Math.min(tab, doc.sheets.length - 1)];
  const values = useMemo(() => computeAll(doc.sheets), [doc]);
  const shown = values[sheet.name] ?? [];
  const rows = Math.max(MIN_ROWS, sheet.cells.length + 5);
  const cols = Math.max(MIN_COLS, ...sheet.cells.map(r => r.length + 2));
  const raw = (r: number, c: number) => sheet.cells[r]?.[c] ?? "";

  useEffect(() => { grid.current?.querySelector<HTMLElement>(`[data-cell="${sel[0]}-${sel[1]}"]`)?.scrollIntoView({ block: "nearest", inline: "nearest" }); }, [sel]);

  function setCell(r: number, c: number, value: string) {
    change(d => ({
      sheets: d.sheets.map((s, i) => {
        if (i !== Math.min(tab, d.sheets.length - 1)) return s;
        const cells = s.cells.map(row => [...row]);
        while (cells.length <= r) cells.push([]);
        while (cells[r].length <= c) cells[r].push("");
        cells[r][c] = value;
        // Trim empty rows at the end so the file stays small.
        while (cells.length > 1 && cells[cells.length - 1].every(v => v === "")) cells.pop();
        return { ...s, cells };
      }),
    }));
  }
  function commit(move: [number, number] = [1, 0]) {
    if (editing !== null) setCell(sel[0], sel[1], editing);
    setEditing(null);
    setSel(([r, c]) => [Math.max(0, r + move[0]), Math.max(0, c + move[1])]);
    grid.current?.focus();
  }
  function onKey(e: KeyboardEvent<HTMLDivElement>) {
    if (editing !== null) return;
    const [r, c] = sel;
    const moves: Record<string, [number, number]> = { ArrowDown: [1, 0], ArrowUp: [-1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1], Enter: [1, 0], Tab: [0, e.shiftKey ? -1 : 1] };
    if (moves[e.key]) { e.preventDefault(); setSel([Math.max(0, r + moves[e.key][0]), Math.max(0, c + moves[e.key][1])]); return; }
    if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); setCell(r, c, ""); return; }
    if (e.key === "F2") { e.preventDefault(); setEditing(raw(r, c)); return; }
    if (e.key.length === 1 && !e.metaKey && !e.ctrlKey && !e.altKey) { e.preventDefault(); setEditing(e.key); }
  }
  async function onCopy(e: React.ClipboardEvent) { if (editing === null) { e.preventDefault(); e.clipboardData.setData("text/plain", raw(...sel)); } }
  function onPaste(e: React.ClipboardEvent) {
    if (editing !== null) return;
    e.preventDefault();
    const text = e.clipboardData.getData("text/plain");
    const block = text.replace(/\r/g, "").replace(/\n$/, "").split("\n").map(line => line.split("\t"));
    change(d => ({
      sheets: d.sheets.map((s, i) => {
        if (i !== Math.min(tab, d.sheets.length - 1)) return s;
        const cells = s.cells.map(row => [...row]);
        block.forEach((line, dr) => line.forEach((v, dc) => {
          const r = sel[0] + dr, c = sel[1] + dc;
          while (cells.length <= r) cells.push([]);
          while (cells[r].length <= c) cells[r].push("");
          cells[r][c] = v;
        }));
        return { ...s, cells };
      }),
    }));
  }
  function addSheet() {
    const names = new Set(doc.sheets.map(s => s.name.toLowerCase()));
    let n = doc.sheets.length + 1; while (names.has(`sheet${n}`)) n++;
    change(d => ({ sheets: [...d.sheets, { name: `Sheet${n}`, cells: [[""]] }] }));
    setTab(doc.sheets.length); setSel([0, 0]);
  }
  const [renaming, setRenaming] = useState<number | null>(null); // sheets are renamed inline (no browser prompts)
  const renameSheet = (i: number) => setRenaming(i);

  const ref = `${colName(sel[1])}${sel[0] + 1}`;
  return (
    <div className="sk-sheet">
      <div className="sk-sheet-bar">
        <span className="sk-sheet-ref" aria-label="Selected cell">{ref}</span>
        <input className="sk-sheet-formula" aria-label={`Contents of ${ref}`} value={editing ?? raw(...sel)}
               onFocus={() => { if (editing === null) setEditing(raw(...sel)); }}
               onChange={e => setEditing(e.target.value)}
               onKeyDown={e => { if (e.key === "Enter") { e.preventDefault(); commit(); } if (e.key === "Escape") { setEditing(null); grid.current?.focus(); } }} />
        <span className="sk-live-state" data-state={state}>{saveLabel(state)}{state === "conflict" && <button type="button" onClick={() => void reload()}>Reload</button>}</span>
      </div>
      <div className="sk-sheet-grid" ref={grid} tabIndex={0} role="grid" aria-label={sheet.name} aria-rowcount={rows} aria-colcount={cols}
           onKeyDown={onKey} onCopy={onCopy} onPaste={onPaste}>
        <table>
          <thead><tr><th className="sk-sheet-corner" />{Array.from({ length: cols }, (_, c) => (
            <th key={c} style={sheet.widths?.[c] ? { width: sheet.widths[c], minWidth: sheet.widths[c] } : undefined} data-on={c === sel[1] || undefined}>{colName(c)}</th>))}</tr></thead>
          <tbody>
            {Array.from({ length: rows }, (_, r) => (
              <tr key={r}>
                <th data-on={r === sel[0] || undefined}>{r + 1}</th>
                {Array.from({ length: cols }, (_, c) => {
                  const on = r === sel[0] && c === sel[1];
                  const text = shown[r]?.[c] ?? "";
                  const isNum = text !== "" && typeof literal(text) === "number";
                  const isErr = text.startsWith("#") && text.endsWith("!") || text === "#NAME?";
                  return (
                    <td key={c} role="gridcell" data-cell={`${r}-${c}`} aria-selected={on} data-on={on || undefined}
                        className={`${isNum ? "n" : ""}${isErr ? " err" : ""}${r === 0 && text ? " head" : ""}`}
                        onMouseDown={() => { if (editing !== null && !on) commit([0, 0]); setSel([r, c]); }}
                        onDoubleClick={() => setEditing(raw(r, c))}>
                      {on && editing !== null
                        ? <input autoFocus className="sk-sheet-input" value={editing} onChange={e => setEditing(e.target.value)}
                                 onKeyDown={e => {
                                   if (e.key === "Enter") { e.preventDefault(); commit([e.shiftKey ? -1 : 1, 0]); }
                                   else if (e.key === "Tab") { e.preventDefault(); commit([0, e.shiftKey ? -1 : 1]); }
                                   else if (e.key === "Escape") { setEditing(null); grid.current?.focus(); }
                                 }} onBlur={() => commit([0, 0])} />
                        : text}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="sk-sheet-tabs" role="tablist" aria-label="Sheets">
        {doc.sheets.map((s, i) => renaming === i ? (
          <input key={i} autoFocus className="sk-sheet-tabname" defaultValue={s.name} aria-label="Sheet name"
                 onBlur={e => {
                   const name = e.target.value.replace(/[!'[\]]/g, "").trim().slice(0, 40);
                   if (name && !doc.sheets.some((o, j) => j !== i && o.name.toLowerCase() === name.toLowerCase()))
                     change(d => ({ sheets: d.sheets.map((o, j) => (j === i ? { ...o, name } : o)) }));
                   setRenaming(null);
                 }}
                 onKeyDown={e => { if (e.key === "Enter") e.currentTarget.blur(); if (e.key === "Escape") setRenaming(null); }} />
        ) : (
          <button key={i} type="button" role="tab" aria-selected={i === tab} onClick={() => { setTab(i); setSel([0, 0]); setEditing(null); }}
                  onDoubleClick={() => renameSheet(i)} title="Double-click to rename">{s.name}</button>
        ))}
        <button type="button" className="sk-sheet-add" aria-label="Add a sheet" onClick={addSheet}><Plus size={14} /></button>
      </div>
    </div>
  );
}
