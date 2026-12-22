import { useEffect, useMemo, useRef, useState } from "react";
import { CaseSensitive, ChevronRight, Ellipsis, Loader2, Regex, Replace, ReplaceAll, WholeWord, X } from "lucide-react";
import { api, type FindHit, type FindQuery } from "../../lib/api";
import { FileIcon } from "../FileTreeView";
import type { useIdeDialog } from "../useIdeDialog";

type Props = {
  projectId: string;
  seed?: { text: string; n: number } | null;
  dialog: ReturnType<typeof useIdeDialog>;
  onOpen: (path: string, line: number, col?: number, length?: number) => void;
  /** Save open files first, so search and replace see what's on screen. */
  beforeReplace: (paths: string[]) => Promise<void>;
  afterReplace: (paths: string[]) => Promise<void>;
  onError: (m: string) => void;
};

export default function SearchView(p: Props) {
  const [q, setQ] = useState(p.seed?.text || "");
  const [replacement, setReplacement] = useState("");
  const [replacing, setReplacing] = useState(false);
  const [filters, setFilters] = useState(false);
  const [opts, setOpts] = useState({ case: false, word: false, regex: false });
  const [include, setInclude] = useState("");
  const [exclude, setExclude] = useState("");
  const [result, setResult] = useState<{ hits: FindHit[]; truncated: boolean; first_only: boolean; query: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const run = useRef(0);
  const box = useRef<HTMLInputElement>(null);

  useEffect(() => { if (p.seed) { if (p.seed.text) setQ(p.seed.text); box.current?.focus(); box.current?.select(); } }, [p.seed]);

  // "Search in this folder" from the file list.
  useEffect(() => {
    const on = (e: Event) => { setInclude((e as CustomEvent<string>).detail); setFilters(true); };
    window.addEventListener("saker:search-in", on);
    return () => window.removeEventListener("saker:search-in", on);
  }, []);

  const body: FindQuery = { query: q, ...opts, include, exclude };
  async function search() {
    const n = ++run.current;
    if (!q) { setResult(null); setError(""); return; }
    setBusy(true);
    try {
      const r = await api.findInFiles(p.projectId, body);
      if (n === run.current) { setResult({ ...r, query: q }); setError(""); }
    } catch (e) { if (n === run.current) setError(e instanceof Error ? e.message : "Search didn't work."); }
    finally { if (n === run.current) setBusy(false); }
  }
  // Results follow what's typed.
  useEffect(() => {
    const t = window.setTimeout(() => void search(), q.length < 3 ? 500 : 250);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q, opts, include, exclude]);

  const files = useMemo(() => {
    const m = new Map<string, FindHit[]>();
    for (const h of result?.hits || []) m.set(h.path, [...(m.get(h.path) || []), h]);
    return [...m.entries()];
  }, [result]);
  const total = result?.hits.length || 0;

  async function replace(paths: string[], ask: boolean) {
    if (!q || !paths.length) return;
    const n = paths.reduce((s, f) => s + (files.find(([x]) => x === f)?.[1].length || 0), 0);
    if (ask && !(await p.dialog.confirm({ title: `Replace ${n} match${n === 1 ? "" : "es"} in ${paths.length} file${paths.length === 1 ? "" : "s"}?`,
      description: replacement ? `“${q}” becomes “${replacement}”.` : `“${q}” will be removed.`, confirmLabel: "Replace" }))) return;
    setBusy(true);
    try {
      await p.beforeReplace(paths);
      const r = await api.replaceInFiles(p.projectId, { ...body, replacement, paths });
      await p.afterReplace(r.files);
      await search();
    } catch (e) { p.onError(e instanceof Error ? e.message : "Couldn't replace."); }
    finally { setBusy(false); }
  }

  const Opt = ({ k, label, icon: Icon }: { k: keyof typeof opts; label: string; icon: typeof Regex }) => (
    <button type="button" className={`ks-opt ${opts[k] ? "on" : ""}`} aria-pressed={opts[k]} aria-label={label} title={label} onClick={() => setOpts((o) => ({ ...o, [k]: !o[k] }))}><Icon size={14} /></button>
  );

  return (
    <div className="ks">
      <div className="ks-form">
        <button type="button" className="ks-expand" aria-expanded={replacing} aria-label="Show replace" title="Show replace" onClick={() => setReplacing((v) => !v)}><ChevronRight size={14} className={replacing ? "open" : ""} /></button>
        <div className="ks-fields">
          <div className="ks-input">
            <input ref={box} value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search" aria-label="Search in files" spellCheck={false} autoFocus onKeyDown={(e) => { if (e.key === "Enter") void search(); }} />
            {busy && <Loader2 size={13} className="kx-spin" />}
            <Opt k="case" label="Match case" icon={CaseSensitive} /><Opt k="word" label="Whole word" icon={WholeWord} /><Opt k="regex" label="Regular expression" icon={Regex} />
          </div>
          {replacing && (
            <div className="ks-input">
              <input value={replacement} onChange={(e) => setReplacement(e.target.value)} placeholder="Replace" aria-label="Replace with" spellCheck={false} />
              <button type="button" className="ks-opt" disabled={!total || busy} aria-label="Replace all" title="Replace all" onClick={() => void replace(files.map(([f]) => f), true)}><ReplaceAll size={14} /></button>
            </div>
          )}
          {filters && (<>
            <label className="ks-filter">Files to include<input value={include} onChange={(e) => setInclude(e.target.value)} placeholder="src, *.ts" spellCheck={false} /></label>
            <label className="ks-filter">Files to exclude<input value={exclude} onChange={(e) => setExclude(e.target.value)} placeholder="*.test.ts, docs" spellCheck={false} /></label>
          </>)}
        </div>
        <button type="button" className={`ks-opt ${filters || include || exclude ? "on" : ""}`} aria-expanded={filters} aria-label="Choose files" title="Choose files" onClick={() => setFilters((v) => !v)}><Ellipsis size={14} /></button>
      </div>
      {error ? <p className="ks-summary ks-error">{error}</p>
        : result && q ? <p className="ks-summary">{total === 0 ? `No results for “${result.query}”.` : `${total}${result.truncated ? "+" : ""} result${total === 1 ? "" : "s"} in ${files.length} file${files.length === 1 ? "" : "s"}`}{result.first_only && " · update Saker for desktop to see every match"}</p>
        : !q && <p className="ks-summary">Search every file in this project.</p>}
      <div className="ks-results">
        {files.map(([path, list]) => {
          const name = path.split("/").pop() || path;
          const open = !collapsed.has(path);
          return (
            <div key={path} className="ks-file">
              <div className="ks-file-row">
                <button type="button" className="ks-file-head" aria-expanded={open} title={path}
                        onClick={() => setCollapsed((s) => { const n = new Set(s); if (n.has(path)) n.delete(path); else n.add(path); return n; })}>
                  <ChevronRight size={13} className={open ? "open" : ""} /><FileIcon name={name} /><span className="ks-name">{name}</span>
                  <span className="ks-dir">{path.slice(0, -name.length).replace(/\/$/, "")}</span><span className="ksc-count">{list.length}</span>
                </button>
                {replacing && <button type="button" className="ks-opt" aria-label={`Replace in ${name}`} title="Replace in this file" onClick={() => void replace([path], false)}><Replace size={13} /></button>}
                <button type="button" className="ks-opt" aria-label={`Hide ${name}`} title="Hide" onClick={() => setResult((r) => r && { ...r, hits: r.hits.filter((h) => h.path !== path) })}><X size={13} /></button>
              </div>
              {open && list.slice(0, 200).map((h, i) => {
                const at = h.at ?? -1, len = h.length || 0;
                const lead = at >= 0 ? h.snippet.slice(0, at).replace(/^\s+/, "") : "";
                return (
                  <button key={i} type="button" className="ks-hit" onClick={() => p.onOpen(h.path, h.line, h.col, h.length)}>
                    <span className="ks-line">{h.line}</span>
                    {at < 0 ? <span className="ks-snippet">{h.snippet.trim()}</span> : (
                      <span className="ks-snippet">{lead.length > 26 ? `…${lead.slice(-24)}` : lead}<mark data-old={(replacing && replacement !== "") || undefined}>{h.snippet.slice(at, at + len)}</mark>
                        {replacing && replacement && !opts.regex && <ins>{replacement}</ins>}{h.snippet.slice(at + len)}</span>
                    )}
                  </button>
                );
              })}
            </div>
          );
        })}
      </div>
    </div>
  );
}
