import { useMemo, useState } from "react";
import { ChevronRight, Loader2, Search } from "lucide-react";
import { api } from "../../lib/api";
import { FileIcon } from "../FileTreeView";

type Hit = { path: string; line: number; snippet: string };

function Highlight({ text, q }: { text: string; q: string }) {
  if (!q) return <>{text}</>;
  const i = text.toLowerCase().indexOf(q.toLowerCase());
  if (i < 0) return <>{text}</>;
  return <>{text.slice(0, i)}<mark>{text.slice(i, i + q.length)}</mark>{text.slice(i + q.length)}</>;
}

export default function SearchView({ projectId, onOpen }: { projectId: string; onOpen: (path: string, line: number) => void }) {
  const [q, setQ] = useState("");
  const [ran, setRan] = useState("");
  const [hits, setHits] = useState<Hit[]>([]);
  const [busy, setBusy] = useState(false);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());

  async function run(e?: React.FormEvent) {
    e?.preventDefault();
    const query = q.trim();
    if (!query) return;
    setBusy(true);
    try {
      const r = await api.searchFiles(projectId, query);
      setHits(r.hits);
      setRan(query);
    } finally {
      setBusy(false);
    }
  }

  const byFile = useMemo(() => {
    const m = new Map<string, Hit[]>();
    for (const h of hits) m.set(h.path, [...(m.get(h.path) || []), h]);
    return [...m.entries()];
  }, [hits]);

  return (
    <div className="ks">
      <form className="kx-search" onSubmit={run}>
        <Search size={14} aria-hidden />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search in files" aria-label="Search in files" autoFocus />
        {busy && <Loader2 size={13} className="kx-spin" />}
      </form>
      {ran && <p className="ks-summary">{hits.length === 0 ? `No results for “${ran}”.` : `${hits.length} result${hits.length === 1 ? "" : "s"} in ${byFile.length} file${byFile.length === 1 ? "" : "s"}`}</p>}
      {!ran && <p className="ks-summary">Press Enter to search every file in this project.</p>}
      {byFile.map(([path, list]) => {
        const name = path.split("/").pop() || path;
        const open = !collapsed.has(path);
        return (
          <div key={path} className="ks-file">
            <button type="button" className="ks-file-head" aria-expanded={open}
                    onClick={() => setCollapsed((s) => { const n = new Set(s); if (n.has(path)) n.delete(path); else n.add(path); return n; })}>
              <ChevronRight size={13} className={open ? "open" : ""} />
              <FileIcon name={name} />
              <span className="ks-name">{name}</span>
              <span className="ks-dir">{path.slice(0, -name.length).replace(/\/$/, "")}</span>
              <span className="ksc-count">{list.length}</span>
            </button>
            {open && list.map((h, i) => (
              <button key={`${h.line}-${i}`} type="button" className="ks-hit" onClick={() => onOpen(h.path, h.line)} title={`Line ${h.line}`}>
                <span className="ks-line">{h.line}</span>
                <span className="ks-snippet"><Highlight text={h.snippet.trim()} q={ran} /></span>
              </button>
            ))}
          </div>
        );
      })}
    </div>
  );
}
