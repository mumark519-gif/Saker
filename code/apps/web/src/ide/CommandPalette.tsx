import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronRight, Code2 } from "lucide-react";
import { FileIcon } from "./FileTreeView";

export type PaletteItem = { id: string; label: string; detail?: string; keys?: string; run: () => void };

/** How well `q` matches: the start of a name beats the middle, and letters may be skipped ("srvts" finds server.ts). */
export function score(label: string, q: string): number {
  const l = label.toLowerCase();
  if (!q) return 1;
  const name = l.split("/").pop() || l;
  if (name === q) return 100;
  if (name.startsWith(q)) return 90 - name.length / 100;
  if (l.startsWith(q)) return 80;
  if (name.includes(q)) return 70 - name.length / 100;
  if (q.split(/\s+/).every((w) => l.includes(w))) return 60 - l.length / 1000;
  let i = 0, run = 0, best = 0, pos = -1;
  for (let k = 0; k < l.length && i < q.length; k++) if (l[k] === q[i]) { run = pos === k - 1 ? run + 1 : 1; best = Math.max(best, run); pos = k; i++; }
  return i === q.length ? 10 + best - l.length / 1000 : 0;
}

type Mode = "" | ">" | "@" | ":" | "#";

/**
 * One box for everything, as in VS Code: a file name, `>` for commands, `@` for symbols in this file, `:` for a line,
 * and `#` to search in files.
 */
export default function CommandPalette({ open, start = "", onClose, files, recent, commands, symbols, onOpenFile, onLine, onSearch, pick }: {
  open: boolean; start?: string; onClose: () => void; files: string[]; recent: string[]; commands: PaletteItem[]; symbols: () => Promise<{ name: string; detail: string; line: number; depth: number }[]>;
  onOpenFile: (path: string, line?: number) => void; onLine: (line: number, col?: number) => void; onSearch: (q: string) => void;
  /** Choose from a list instead (branches, tasks, languages). */
  pick?: { title: string; items: PaletteItem[]; create?: (text: string) => PaletteItem | null } | null;
}) {
  const [q, setQ] = useState(start);
  const [sel, setSel] = useState(0);
  const [syms, setSyms] = useState<{ name: string; detail: string; line: number; depth: number }[] | null>(null);
  const list = useRef<HTMLDivElement>(null);
  const back = useRef(document.activeElement as HTMLElement | null);
  const mode: Mode = pick ? "" : (/^[>@:#]/.test(q) ? (q[0] as Mode) : "");
  const query = (mode ? q.slice(1) : q).trim().toLowerCase();
  useEffect(() => { if (open && mode === "@" && !syms) void symbols().then(setSyms); }, [open, mode, syms, symbols]);

  const groups = useMemo((): { title: string; items: (PaletteItem & { file?: string })[] }[] => {
    if (!open) return [];
    const rank = <T,>(src: T[], text: (t: T) => string, limit: number) => (query ? src.map((a) => ({ a, s: score(text(a), query) })).filter((x) => x.s > 0).sort((x, y) => y.s - x.s).map((x) => x.a) : src).slice(0, limit);
    if (pick) {
      const items = rank(pick.items, (i) => `${i.label} ${i.detail || ""}`, 200);
      const extra = q.trim() ? pick.create?.(q.trim()) : null;
      return [{ title: pick.title, items: extra ? [...items, extra] : items }];
    }
    if (mode === ":") {
      const [l, c] = query.split(/[:,]/).map(Number);
      return [{ title: l ? "" : "Type a line number", items: l ? [{ id: "line", label: `Go to line ${l}${c ? `, column ${c}` : ""}`, run: () => onLine(l, c || undefined) }] : [] }];
    }
    if (mode === "#") return [{ title: "", items: query ? [{ id: "search", label: `Search every file for “${q.slice(1).trim()}”`, run: () => onSearch(q.slice(1).trim()) }] : [] }];
    if (mode === "@") return [{ title: syms ? "Symbols in this file" : "Looking for symbols…", items: rank(syms || [], (s) => s.name, 200).map((s, i) => ({ id: `s${i}`, label: s.name, detail: s.detail || `line ${s.line}`, run: () => onLine(s.line) })) }];
    const cmds = { title: "Commands", items: rank(commands, (c) => c.label, mode === ">" ? 200 : 6) };
    if (mode === ">") return [cmds];
    // "server.ts:40" opens the file at that line.
    const line = /:(\d+)$/.exec(query);
    const fq = line ? query.slice(0, line.index) : query;
    const pool = fq ? files.map((f) => ({ f, s: score(f, fq) + (recent.includes(f) ? 5 : 0) })).filter((x) => x.s > (recent.includes(x.f) ? 5 : 0)).sort((a, b) => b.s - a.s).slice(0, 50).map((x) => x.f) : [...recent, ...files.filter((f) => !recent.includes(f))].slice(0, 30);
    return [{ title: fq ? "Files" : "Recent files", items: pool.map((f) => ({ id: `open:${f}`, label: f, file: f, run: () => onOpenFile(f, line ? Number(line[1]) : undefined) })) }, ...(fq ? [cmds] : [])];
  }, [open, pick, q, query, mode, files, recent, commands, syms, onOpenFile, onLine, onSearch]);
  const flat = groups.flatMap((g) => g.items);

  useEffect(() => { list.current?.querySelector<HTMLElement>(`[data-i="${sel}"]`)?.scrollIntoView({ block: "nearest" }); }, [sel]);
  if (!open) return null;
  const close = () => { onClose(); back.current?.focus?.(); };
  const run = (a?: PaletteItem) => { if (!a) return; onClose(); a.run(); };
  let n = -1;
  return (
    <div className="kide-palette-backdrop" onMouseDown={close}>
      <div className="kide-palette" role="dialog" aria-label={pick?.title || "Go to a file or command"} onMouseDown={(e) => e.stopPropagation()}>
        <input autoFocus value={q} onChange={(e) => { setQ(e.target.value); setSel(0); }} placeholder={pick?.title || "Go to a file, or type > for commands"} aria-label="Search files and commands" spellCheck={false}
               role="combobox" aria-expanded aria-controls="kpal-list" aria-activedescendant={flat[sel] ? `kpal-${sel}` : undefined}
               onKeyDown={(e) => {
                 if (e.key === "Escape") { e.stopPropagation(); close(); }
                 if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => (flat.length ? (s + 1) % flat.length : 0)); }
                 if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => (flat.length ? (s - 1 + flat.length) % flat.length : 0)); }
                 if (e.key === "Enter") { e.preventDefault(); run(flat[sel]); }
               }} />
        <div className="kide-palette-list" ref={list} id="kpal-list" role="listbox">
          {groups.map((g) => (g.items.length > 0 || (g.title && !flat.length)) && (
            <div key={g.title}>
              {g.title && <div className="kpal-group">{g.title}</div>}
              {g.items.map((a) => {
                const i = ++n;
                const name = a.file?.split("/").pop();
                return (
                  <button key={a.id} id={`kpal-${i}`} type="button" role="option" aria-selected={i === sel} data-i={i} className={i === sel ? "active" : ""} onMouseMove={() => setSel(i)} onClick={() => run(a)}>
                    <span className="kpal-label">{a.file ? <><FileIcon name={name!} /><span>{name}</span><em>{a.file.slice(0, -name!.length).replace(/\/$/, "")}</em></> : <>{mode === "@" ? <Code2 size={13} /> : <ChevronRight size={13} style={{ opacity: 0.5 }} />}<span>{a.label}</span>{a.detail && <em>{a.detail}</em>}</>}</span>
                    {a.keys && <kbd>{a.keys}</kbd>}
                  </button>
                );
              })}
            </div>
          ))}
          {flat.length === 0 && query && <div className="kpal-group">No matches</div>}
        </div>
        {!pick && <div className="kpal-foot"><span><b>&gt;</b> commands</span><span><b>@</b> symbols</span><span><b>:</b> line</span><span><b>#</b> search in files</span></div>}
      </div>
    </div>
  );
}
