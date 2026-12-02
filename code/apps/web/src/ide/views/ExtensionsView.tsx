import { useEffect, useMemo, useState } from "react";
import { ArrowLeft, Check, Code2, Languages, Loader2, Palette, Puzzle, Search, ShieldCheck } from "lucide-react";
import {
  fetchExtensionCatalog,
  fetchInstalledExtensions,
  installExtension,
  setExtensionEnabled,
  uninstallExtension,
  type ExtensionRuntime,
  type SakerExtension,
} from "../extensions";

// The Saker Code extension marketplace: first-party themes, snippets and
// language packs that run in this editor.
const CATEGORY_ICON: Record<string, typeof Palette> = { Themes: Palette, Snippets: Code2, Languages: Languages };
const CATEGORY_ORDER = ["Themes", "Languages", "Snippets", "Other"];

type Tab = "browse" | "installed";

export default function ExtensionsView({ onRuntime, onError }: { onRuntime: (r: ExtensionRuntime) => void; onError: (msg: string) => void }) {
  const [catalog, setCatalog] = useState<SakerExtension[] | null>(null);
  const [installed, setInstalled] = useState<SakerExtension[]>([]);
  const [q, setQ] = useState("");
  const [tab, setTab] = useState<Tab>("browse");
  const [busy, setBusy] = useState<string | null>(null);
  const [detail, setDetail] = useState<SakerExtension | null>(null);

  async function refresh() {
    const res = await fetchInstalledExtensions();
    setInstalled(res.extensions);
    onRuntime(res.runtime as ExtensionRuntime);
  }

  useEffect(() => {
    void fetchExtensionCatalog().then(setCatalog).catch(() => setCatalog([]));
    void refresh().catch(() => undefined);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const installedById = useMemo(() => new Map(installed.map((e) => [e.id, e])), [installed]);
  const list = useMemo(() => {
    const src = tab === "installed" ? (catalog || []).filter((e) => installedById.has(e.id)) : catalog || [];
    const query = q.trim().toLowerCase();
    return query
      ? src.filter((e) => `${e.name} ${e.description} ${e.category}`.toLowerCase().includes(query))
      : src;
  }, [catalog, tab, q, installedById]);
  const groups = useMemo(() => {
    const g = new Map<string, SakerExtension[]>();
    for (const e of list) g.set(e.category || "Other", [...(g.get(e.category || "Other") || []), e]);
    return [...g.entries()].sort((a, b) => CATEGORY_ORDER.indexOf(a[0]) - CATEGORY_ORDER.indexOf(b[0]));
  }, [list]);

  async function act(id: string, fn: () => Promise<unknown>) {
    setBusy(id);
    try {
      await fn();
      await refresh();
    } catch (e) {
      onError(e instanceof Error ? e.message : "Extension action failed");
    } finally {
      setBusy(null);
    }
  }

  const controls = (e: SakerExtension) => {
    const inst = installedById.get(e.id);
    if (busy === e.id) return <span className="kx-busy"><Loader2 size={13} className="kx-spin" /></span>;
    if (!inst) return <button type="button" className="kbtn kbtn-primary kbtn-sm" onClick={(ev) => { ev.stopPropagation(); void act(e.id, () => installExtension(e.id)); }}>Install</button>;
    return (
      <div className="kx-controls" onClick={(ev) => ev.stopPropagation()}>
        <label className="kswitch" title={inst.enabled ? "Turn off" : "Turn on"}>
          <input type="checkbox" checked={inst.enabled !== false} onChange={() => void act(e.id, () => setExtensionEnabled(e.id, inst.enabled === false))} />
          <span />
        </label>
      </div>
    );
  };

  if (detail) {
    const inst = installedById.get(detail.id);
    const Icon = CATEGORY_ICON[detail.category || ""] || Puzzle;
    const contributes = detail.contributes || {};
    const themes = (contributes.themes as { label: string; cssVariables?: Record<string, string> }[]) || [];
    const snippets = (contributes.snippets as { languages: string[]; items: { prefix: string; label: string }[] }[]) || [];
    const lsp = (contributes.lsp as { languageId: string; fileExtensions?: string[] }[]) || [];
    return (
      <div className="kx-detail">
        <button type="button" className="kx-back" onClick={() => setDetail(null)}><ArrowLeft size={14} />Extensions</button>
        <div className="kx-detail-head">
          <span className={`kx-icon kx-${(detail.category || "other").toLowerCase()}`}><Icon size={22} /></span>
          <div>
            <h3>{detail.name}</h3>
            <p className="kx-pub"><ShieldCheck size={12} /> Saker · v{detail.version}</p>
          </div>
        </div>
        <p className="kx-desc">{detail.description}</p>
        <div className="kx-detail-actions">
          {!inst ? (
            <button type="button" className="kbtn kbtn-primary" disabled={busy === detail.id} onClick={() => void act(detail.id, () => installExtension(detail.id))}>Install</button>
          ) : (
            <>
              <button type="button" className="kbtn" disabled={busy === detail.id} onClick={() => void act(detail.id, () => setExtensionEnabled(detail.id, inst.enabled === false))}>
                {inst.enabled === false ? "Turn on" : "Turn off"}
              </button>
              <button type="button" className="kbtn kbtn-ghost-danger" disabled={busy === detail.id} onClick={() => void act(detail.id, () => uninstallExtension(detail.id))}>Uninstall</button>
            </>
          )}
        </div>
        {detail.requires && <p className="kx-note">Needs {detail.requires}. Without it, the editor still works but this language has no completions or diagnostics.</p>}
        {themes.length > 0 && (
          <section className="kx-section">
            <h4>Colours</h4>
            {themes.map((t) => (
              <div key={t.label} className="kx-swatches">
                {["--bg", "--bg-panel", "--accent", "--text", "--muted"].map((k) => (
                  <span key={k} style={{ background: t.cssVariables?.[k] }} title={k} />
                ))}
              </div>
            ))}
            <p className="kx-hint">After installing, choose it in Settings → Colour theme.</p>
          </section>
        )}
        {snippets.length > 0 && (
          <section className="kx-section">
            <h4>Snippets</h4>
            <ul className="kx-snips">
              {snippets.flatMap((g) => g.items.map((s) => (
                <li key={`${g.languages[0]}-${s.prefix}`}><code>{s.prefix}</code><span>{s.label}</span><em>{g.languages.join(", ")}</em></li>
              )))}
            </ul>
            <p className="kx-hint">Type the prefix in a file and pick it from the suggestions.</p>
          </section>
        )}
        {lsp.length > 0 && (
          <section className="kx-section">
            <h4>Languages</h4>
            {lsp.map((l) => <p key={l.languageId} className="kx-lang"><strong>{l.languageId}</strong> {(l.fileExtensions || []).join(" ")}</p>)}
          </section>
        )}
      </div>
    );
  }

  return (
    <div className="kx">
      <div className="kx-search">
        <Search size={14} aria-hidden />
        <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Search extensions" aria-label="Search extensions" />
      </div>
      <div className="kx-tabs" role="tablist">
        <button type="button" role="tab" aria-selected={tab === "browse"} onClick={() => setTab("browse")}>Browse</button>
        <button type="button" role="tab" aria-selected={tab === "installed"} onClick={() => setTab("installed")}>
          Installed{installed.length ? <span className="kx-count">{installed.length}</span> : null}
        </button>
      </div>
      {catalog === null ? (
        <p className="kx-empty"><Loader2 size={14} className="kx-spin" /> Loading extensions…</p>
      ) : groups.length === 0 ? (
        <p className="kx-empty">{tab === "installed" ? "Nothing installed yet. Browse to add themes, snippets and language packs." : "No extensions match your search."}</p>
      ) : (
        groups.map(([cat, items]) => {
          const Icon = CATEGORY_ICON[cat] || Puzzle;
          return (
            <section key={cat} className="kx-group">
              <h4>{cat}</h4>
              {items.map((e) => {
                const inst = installedById.get(e.id);
                return (
                  <div key={e.id} className="kx-item" role="button" tabIndex={0} onClick={() => setDetail(e)} onKeyDown={(ev) => ev.key === "Enter" && setDetail(e)}>
                    <span className={`kx-icon kx-${cat.toLowerCase()}`}><Icon size={16} /></span>
                    <div className="kx-body">
                      <div className="kx-title">
                        <strong>{e.name}</strong>
                        {inst && inst.enabled !== false && <Check size={12} className="kx-on" aria-label="On" />}
                      </div>
                      <p>{e.description}</p>
                      <span className="kx-meta">Saker{e.requires ? ` · needs ${e.requires.split(" on ")[0]}` : ""}</span>
                    </div>
                    {controls(e)}
                  </div>
                );
              })}
            </section>
          );
        })
      )}
    </div>
  );
}
