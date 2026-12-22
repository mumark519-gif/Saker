import { useEffect, useMemo, useState } from "react";
import { Clapperboard, Download, FileArchive, FileCode2, FileSpreadsheet, FileText, FileVideo, Globe, Image as ImageIcon, LayoutGrid, List, Loader2, Music, PenTool, Presentation, Search, Sheet, X } from "lucide-react";
import { when, workApi, type EditableArtifact, type Job } from "./api";
import { openArtifact } from "./ArtifactViewer";
import { queueTask } from "../lib/arrival";

type Row =
  | { key: string; kind: "editable"; title: string; type: string; at: string; item: EditableArtifact }
  | { key: string; kind: "file"; title: string; type: string; at: string; url: string; jobId: string; task: string };

type Tab = "recents" | "artifacts" | "files" | "tasks";
const TABS: { id: Tab; label: string }[] = [
  { id: "recents", label: "Recents" }, { id: "artifacts", label: "Artifacts" }, { id: "files", label: "Files" }, { id: "tasks", label: "Tasks" },
];

// What each kind looks like: an icon on a coloured tile, like Claude's library.
export const LOOK: Record<string, { icon: typeof FileText; label: string; tone: string }> = {
  document: { icon: FileText, label: "Doc", tone: "doc" }, report: { icon: FileText, label: "Report", tone: "doc" },
  memo: { icon: FileText, label: "Memo", tone: "doc" }, code: { icon: FileCode2, label: "Code", tone: "code" },
  website: { icon: Globe, label: "Page", tone: "site" }, sheet: { icon: Sheet, label: "Sheet", tone: "sheet" },
  spreadsheet: { icon: Sheet, label: "Sheet", tone: "sheet" }, slides: { icon: Presentation, label: "Slides", tone: "slides" },
  presentation: { icon: Presentation, label: "Slides", tone: "slides" }, board: { icon: PenTool, label: "Whiteboard", tone: "board" },
  image: { icon: ImageIcon, label: "Image", tone: "image" },
  motion: { icon: Clapperboard, label: "Video", tone: "slides" }, video: { icon: Clapperboard, label: "Video", tone: "slides" },
};
// Like Claude's Inspiration: ideas that put a ready-to-edit task in the message box. Nothing runs until you send it.
const IDEAS: { title: string; hint: string; task: string }[] = [
  { title: "Flashcards", hint: "Study any topic with cards you can flip", task: "Make an interactive set of 20 flashcards to help me learn " },
  { title: "Monthly budget", hint: "A sheet that totals itself", task: "Make a monthly budget sheet with income, fixed costs, spending categories and totals that add up automatically" },
  { title: "Pitch deck", hint: "10 slides for an idea", task: "Make a 10-slide pitch deck for this idea: " },
  { title: "Trip plan", hint: "Day by day, with costs", task: "Plan a trip day by day with places, travel times and a cost estimate: " },
  { title: "Research brief", hint: "A cited report on any question", task: "Research this and write a short cited brief: " },
  { title: "Landing page", hint: "A one-page site you can share", task: "Make a clean one-page landing page for " },
  { title: "Weekly planner", hint: "A tracker for habits and tasks", task: "Make a weekly planner sheet for habits and tasks, with a checkbox for each day" },
  { title: "Quiz", hint: "Test yourself, with scores", task: "Make an interactive 10-question quiz about " },
  { title: "Explainer video", hint: "A short animated video, saved as MP4", task: "Make a 30-second animated explainer video about " },
  { title: "Social clip", hint: "A vertical clip for Reels or TikTok", task: "Make a 15-second vertical (9:16) animated promo clip for " },
];

const NEW: { kind: "document" | "sheet" | "slides" | "board"; label: string; title: string; content?: string }[] = [
  { kind: "document", label: "Doc", title: "Untitled document", content: "# Untitled document\n\n" },
  { kind: "slides", label: "Slides", title: "Untitled deck" },
  { kind: "sheet", label: "Sheet", title: "Untitled spreadsheet" },
  { kind: "board", label: "Whiteboard", title: "Untitled whiteboard" },
];

/** A file a task made, by its name: what kind it is. */
function fileLook(title: string, kind: string) {
  const ext = (title.split(".").pop() || "").toLowerCase();
  if (LOOK[kind] && kind !== "file") return LOOK[kind];
  if (["png", "jpg", "jpeg", "gif", "webp", "svg"].includes(ext)) return LOOK.image;
  if (["xlsx", "xls", "csv", "tsv"].includes(ext)) return { icon: FileSpreadsheet, label: ext.toUpperCase(), tone: "sheet" };
  if (["pptx", "ppt", "key"].includes(ext)) return { icon: Presentation, label: ext.toUpperCase(), tone: "slides" };
  if (["pdf", "docx", "doc", "md", "txt", "rtf"].includes(ext)) return { icon: FileText, label: ext.toUpperCase(), tone: "doc" };
  if (["mp4", "mov", "webm", "mkv"].includes(ext)) return { icon: FileVideo, label: ext.toUpperCase(), tone: "image" };
  if (["mp3", "wav", "m4a"].includes(ext)) return { icon: Music, label: ext.toUpperCase(), tone: "image" };
  if (["zip", "tar", "gz"].includes(ext)) return { icon: FileArchive, label: ext.toUpperCase(), tone: "code" };
  if (["html", "htm"].includes(ext)) return LOOK.website;
  if (["py", "js", "ts", "tsx", "json", "sql", "sh"].includes(ext)) return { icon: FileCode2, label: ext.toUpperCase(), tone: "code" };
  return { icon: FileText, label: ext ? ext.toUpperCase() : "File", tone: "doc" };
}

/** Build leftovers that aren't things a person made (compiled Python, caches, system files). */
const JUNK = /(\.pyc|\.pyo|\.ds_store|thumbs\.db|\.log|\.tmp)$|__pycache__|(^|\/)\.[^/]+$/i;

// Your library: everything you and Saker made, like Claude's. Artifacts you can edit, files from tasks and the tasks.
export default function Artifacts() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [jobs, setJobs] = useState<Job[]>([]);
  // What's open shows in the side panel (the whole screen on a phone), the same one tasks use.
  const [open, setOpen] = useState("");
  const [fresh, setFresh] = useState(0);
  useEffect(() => {
    // #/artifacts/<id> (from "Recent artifacts" on the home screen) opens that one.
    const fromLink = () => window.setTimeout(() => { const id = window.location.hash.match(/^#\/artifacts\/([\w-]+)/)?.[1]; if (id) openArtifact(id); }, 0);
    const shown = (e: Event) => { const id = String((e as CustomEvent).detail || ""); setOpen(id); if (!id) setFresh(n => n + 1); };
    fromLink();
    window.addEventListener("hashchange", fromLink);
    window.addEventListener("saker:artifact-shown", shown);
    return () => { window.removeEventListener("hashchange", fromLink); window.removeEventListener("saker:artifact-shown", shown); };
  }, []);
  const [tab, setTab] = useState<Tab>("recents");
  const [query, setQuery] = useState("");
  const [view, setView] = useState<"grid" | "list">(() => (localStorage.getItem("saker_library_view") as "grid" | "list") || "grid");
  useEffect(() => { try { localStorage.setItem("saker_library_view", view); } catch { /* fine */ } }, [view]);

  useEffect(() => {
    Promise.all([workApi.editableArtifacts().catch(() => []), workApi.jobs().catch(() => [] as Job[])]).then(([editable, allJobs]) => {
      setJobs(allJobs);
      // One row per file name (the newest), without build leftovers.
      const seen = new Set<string>();
      const fromJobs: Row[] = [];
      const ordered = [...allJobs].sort((a, b) => (b.completed_at || b.updated_at || "").localeCompare(a.completed_at || a.updated_at || ""));
      for (const job of ordered) {
        for (const a of job.artifacts || []) {
          if (a.superseded || JUNK.test(a.title) || seen.has(a.title.toLowerCase())) continue;
          seen.add(a.title.toLowerCase());
          fromJobs.push({ key: `${job.id}-${a.id}`, kind: "file", title: a.title, type: a.kind, url: a.url, jobId: job.id,
            task: job.title || job.goal, at: job.completed_at || job.updated_at || job.created_at || "" });
        }
      }
      const own: Row[] = editable.map(item => ({ key: item.id, kind: "editable", title: item.title, type: item.kind, at: item.updated_at, item }));
      setRows([...own, ...fromJobs].sort((a, b) => (b.at || "").localeCompare(a.at || "")));
    });
  }, [fresh]);

  const q = query.trim().toLowerCase();
  const shown = useMemo(() => {
    const list = (rows ?? []).filter(r => !q || r.title.toLowerCase().includes(q) || (r.kind === "file" && r.task.toLowerCase().includes(q)));
    if (tab === "artifacts") return list.filter(r => r.kind === "editable");
    if (tab === "files") return list.filter(r => r.kind === "file");
    return list.slice(0, 24);
  }, [rows, tab, q]);
  const tasks = useMemo(() => jobs
    .filter(j => !q || (j.title || j.goal).toLowerCase().includes(q))
    .sort((a, b) => (b.updated_at || "").localeCompare(a.updated_at || "")), [jobs, q]);

  const [making, setMaking] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function make(n: (typeof NEW)[number]) {
    setMaking(n.kind); setError(null);
    try {
      const item = await workApi.createArtifact({ title: n.title, kind: n.kind, ...(n.content ? { content: n.content } : {}) });
      setRows(r => [{ key: item.id, kind: "editable", title: item.title, type: item.kind, at: item.updated_at, item }, ...(r ?? [])]);
      openArtifact(item.id);
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't make it."); }
    finally { setMaking(null); }
  }

  const card = (row: Row) => {
    const look = row.kind === "editable" ? (LOOK[row.type] || LOOK.document) : fileLook(row.title, row.type);
    const Icon = look.icon;
    const meta = row.kind === "editable" ? `${look.label} · ${when(row.at)}` : `${look.label} · from a task · ${when(row.at)}`;
    const act = () => row.kind === "editable" ? openArtifact(row.key) : void workApi.downloadFile(row.url, row.title);
    return (
      <li key={row.key}>
        <button type="button" className="sk-lib-card" aria-pressed={open === row.key} onClick={act}
                title={row.kind === "editable" ? `Open ${row.title}` : `Download ${row.title}`}>
          <span className="sk-lib-thumb" data-tone={look.tone} aria-hidden><Icon size={view === "grid" ? 30 : 17} strokeWidth={1.6} /></span>
          <span className="sk-lib-text"><strong>{row.title}</strong><small>{meta}</small></span>
          {row.kind === "file" && <Download size={15} aria-hidden className="sk-lib-dl" />}
        </button>
      </li>
    );
  };

  return (
    <div className="fw-page sk-library">
      <header className="sk-lib-head">
        <h1>Your library</h1>
        <label className="sk-lib-search">
          <Search size={15} aria-hidden />
          <input value={query} onChange={e => setQuery(e.target.value)} placeholder="Search" aria-label="Search your library" />
          {query && <button type="button" aria-label="Clear search" onClick={() => setQuery("")}><X size={14} /></button>}
        </label>
      </header>
      <div className="sk-lib-bar">
        <nav className="sk-lib-tabs" role="tablist" aria-label="Library">
          {TABS.map(t => (
            <button key={t.id} type="button" role="tab" aria-selected={tab === t.id} onClick={() => { setTab(t.id); }}>{t.label}</button>
          ))}
        </nav>
        {tab !== "tasks" && (
          <div className="sk-lib-view" role="group" aria-label="View">
            <button type="button" aria-pressed={view === "grid"} aria-label="Grid" onClick={() => setView("grid")}><LayoutGrid size={15} /></button>
            <button type="button" aria-pressed={view === "list"} aria-label="List" onClick={() => setView("list")}><List size={15} /></button>
          </div>
        )}
      </div>

      {(tab === "recents" || tab === "artifacts") && !q && (
        <section className="sk-lib-new" aria-label="Make something new">
          <h2>Make something new</h2>
          <div className="sk-lib-new-row">
            {NEW.map(n => {
              const look = LOOK[n.kind]; const Icon = look.icon;
              return (
                <button key={n.kind} type="button" className="sk-lib-new-card" data-tone={look.tone} disabled={making !== null} onClick={() => void make(n)}>
                  <span aria-hidden>{making === n.kind ? <Loader2 size={26} className="sk-spin" /> : <Icon size={26} strokeWidth={1.6} />}</span>
                  <b>{n.label}</b>
                </button>
              );
            })}
          </div>
          {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
          <h2>Ideas to try</h2>
          <div className="sk-lib-ideas">
            {IDEAS.map(i => (
              <button key={i.title} type="button" className="sk-lib-idea" onClick={() => { queueTask(i.task); window.location.hash = "#/"; }}>
                <b>{i.title}</b><small>{i.hint}</small>
              </button>
            ))}
          </div>
        </section>
      )}

      {tab === "tasks" ? (
        tasks.length === 0 ? <p className="fw-empty">{q ? "No tasks match." : "No tasks yet."}</p> : (
          <ul className="sk-lib-tasks">
            {tasks.map(j => (
              <li key={j.id}>
                <a href={`#/run/${j.id}`}><strong>{j.title || j.goal}</strong>
                  <small>{j.status === "completed" ? "Done" : j.status === "failed" ? "Couldn't finish" : j.status === "cancelled" ? "Stopped" : "In progress"} · {when(j.updated_at || j.created_at || "")}</small></a>
              </li>
            ))}
          </ul>
        )
      ) : rows === null ? <p className="fw-empty">Loading…</p> : shown.length === 0 ? (
        <p className="fw-empty">{q ? "Nothing matches your search." : tab === "files" ? "Files Saker makes in tasks show up here." : "Nothing here yet. Ask Saker for a report, a deck or a sheet, or make one above."}</p>
      ) : (
        <div className="sk-lib-layout">
          <ul className="sk-lib-items" data-view={view}>{shown.map(card)}</ul>
        </div>
      )}
    </div>
  );
}

/** The home screen's "Recent artifacts", like Claude's: the last three things made, and a link to the library. */
export function RecentArtifacts() {
  const [items, setItems] = useState<EditableArtifact[] | null>(null);
  useEffect(() => { workApi.editableArtifacts().then(list => setItems([...list].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).slice(0, 3))).catch(() => setItems([])); }, []);
  if (!items || items.length === 0) return null;
  return (
    <section className="sk-recent-art" aria-labelledby="sk-recent-art-title">
      <div className="sk-recent-art-head">
        <h2 id="sk-recent-art-title">Recent artifacts</h2>
        <a href="#/artifacts">View all</a>
      </div>
      <ul>
        {items.map(item => {
          const look = LOOK[item.kind] || LOOK.document; const Icon = look.icon;
          return (
            <li key={item.id}>
              <a href={`#/artifacts/${item.id}`} className="sk-lib-card">
                <span className="sk-lib-thumb" data-tone={look.tone} aria-hidden><Icon size={26} strokeWidth={1.6} /></span>
                <span className="sk-lib-text"><strong>{item.title}</strong><small>{look.label} · {when(item.updated_at)}</small></span>
              </a>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
