import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronRight } from "lucide-react";
import { FileIcon } from "./FileTreeView";

export type PaletteAction = {
  id: string;
  label: string;
  hint?: string;
  run: () => void;
};

// Files are matched by name first, then path; commands by any word in the label.
function score(label: string, q: string) {
  const l = label.toLowerCase();
  if (l.startsWith(q)) return 3;
  const name = l.split("/").pop() || l;
  if (name.startsWith(q)) return 2.5;
  if (name.includes(q)) return 2;
  if (l.includes(q)) return 1;
  // loose subsequence match, e.g. "srvts" -> "server.ts"
  let i = 0;
  for (const ch of l) if (ch === q[i]) i++;
  return i === q.length ? 0.5 : 0;
}

export default function CommandPalette({ open, onClose, actions }: { open: boolean; onClose: () => void; actions: PaletteAction[] }) {
  const [q, setQ] = useState("");
  const [sel, setSel] = useState(0);
  const list = useRef<HTMLDivElement>(null);

  const commandMode = q.startsWith(">");
  const query = (commandMode ? q.slice(1) : q).trim().toLowerCase();

  const { files, commands } = useMemo(() => {
    const isFile = (a: PaletteAction) => a.id.startsWith("open:");
    const rank = (src: PaletteAction[], key: (a: PaletteAction) => string, limit: number) =>
      (query ? src.map((a) => ({ a, s: score(key(a), query) })).filter((x) => x.s > 0).sort((x, y) => y.s - x.s).map((x) => x.a) : src).slice(0, limit);
    return {
      files: commandMode ? [] : rank(actions.filter(isFile), (a) => a.id.slice(5), query ? 12 : 8),
      commands: rank(actions.filter((a) => !isFile(a)), (a) => a.label, query ? 12 : 10),
    };
  }, [actions, query, commandMode]);
  const flat = [...files, ...commands];

  useEffect(() => { if (!open) { setQ(""); setSel(0); } }, [open]);
  useEffect(() => { setSel(0); }, [q]);
  useEffect(() => {
    list.current?.querySelector<HTMLElement>(`[data-i="${sel}"]`)?.scrollIntoView({ block: "nearest" });
  }, [sel]);

  if (!open) return null;
  const run = (a?: PaletteAction) => { if (!a) return; a.run(); onClose(); };
  const row = (a: PaletteAction, i: number, file: boolean) => {
    const path = a.id.slice(5);
    const name = path.split("/").pop() || path;
    return (
      <button key={a.id} type="button" data-i={i} className={i === sel ? "active" : ""} onMouseEnter={() => setSel(i)} onClick={() => run(a)}>
        {file ? (
          <span className="kpal-label"><FileIcon name={name} /><span>{name}</span><em>{path.slice(0, -name.length).replace(/\/$/, "")}</em></span>
        ) : (
          <span className="kpal-label"><ChevronRight size={13} style={{ opacity: 0.5 }} /><span>{a.label}</span></span>
        )}
        {a.hint && <span className="muted">{a.hint.replace("Ctrl/Cmd", /Mac/.test(navigator.platform) ? "⌘" : "Ctrl")}</span>}
      </button>
    );
  };

  return (
    <div className="kide-palette-backdrop" onMouseDown={onClose}>
      <div className="kide-palette" role="dialog" aria-label="Go to a file or command" onMouseDown={(e) => e.stopPropagation()}>
        <input autoFocus value={q} onChange={(e) => setQ(e.target.value)} placeholder="Go to a file, or type > for commands" aria-label="Search files and commands"
               onKeyDown={(e) => {
                 if (e.key === "Escape") onClose();
                 if (e.key === "ArrowDown") { e.preventDefault(); setSel((s) => Math.min(flat.length - 1, s + 1)); }
                 if (e.key === "ArrowUp") { e.preventDefault(); setSel((s) => Math.max(0, s - 1)); }
                 if (e.key === "Enter") run(flat[sel]);
               }} />
        <div className="kide-palette-list" ref={list}>
          {files.length > 0 && <div className="kpal-group">Files</div>}
          {files.map((a, i) => row(a, i, true))}
          {commands.length > 0 && <div className="kpal-group">Commands</div>}
          {commands.map((a, i) => row(a, files.length + i, false))}
          {flat.length === 0 && <div className="kpal-group">No matches</div>}
        </div>
        <div className="kpal-foot"><span>↑↓ to move</span><span>Enter to open</span><span>&gt; for commands</span><span>Esc to close</span></div>
      </div>
    </div>
  );
}
