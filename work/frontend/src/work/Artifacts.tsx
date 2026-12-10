import { useEffect, useState } from "react";
import { Download, FileText, Globe, Image as ImageIcon, Loader2, PenTool, Presentation, Sheet } from "lucide-react";
import { when, workApi, type EditableArtifact, type Job } from "./api";
import ArtifactViewer from "./ArtifactViewer";

type Row =
  | { key: string; kind: "editable"; title: string; type: string; at: string; item: EditableArtifact }
  | { key: string; kind: "file"; title: string; type: string; at: string; url: string; jobId: string };

const ICONS: Record<string, typeof FileText> = { presentation: Presentation, slides: Presentation, spreadsheet: Sheet, sheet: Sheet, board: PenTool, image: ImageIcon, website: Globe };
const NEW: { kind: "sheet" | "slides" | "board"; label: string; title: string }[] = [
  { kind: "sheet", label: "Spreadsheet", title: "Untitled spreadsheet" }, { kind: "slides", label: "Slides", title: "Untitled deck" }, { kind: "board", label: "Whiteboard", title: "Untitled whiteboard" },
];

// Everything Saker has made for you: documents, decks, sheets and files from tasks.
export default function Artifacts() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    Promise.all([workApi.editableArtifacts().catch(() => []), workApi.jobs().catch(() => [] as Job[])]).then(([editable, jobs]) => {
      const fromJobs: Row[] = jobs.flatMap(job => (job.artifacts || []).filter(a => !a.superseded).map(a => ({
        key: `${job.id}-${a.id}`, kind: "file" as const, title: a.title, type: a.kind, url: a.url, jobId: job.id,
        at: job.completed_at || job.updated_at || job.created_at || "",
      })));
      const own: Row[] = editable.map(item => ({ key: item.id, kind: "editable" as const, title: item.title, type: item.kind, at: item.updated_at, item }));
      setRows([...own, ...fromJobs].sort((a, b) => (b.at || "").localeCompare(a.at || "")));
    });
  }, []);

  const current = rows?.find(r => r.key === open);
  const [making, setMaking] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function make(kind: (typeof NEW)[number]["kind"], title: string) {
    setMaking(kind); setError(null);
    try {
      const item = await workApi.createArtifact({ title, kind });
      setRows(r => [{ key: item.id, kind: "editable", title: item.title, type: item.kind, at: item.updated_at, item }, ...(r ?? [])]);
      setOpen(item.id);
    } catch (e) { setError(e instanceof Error ? e.message : "Couldn't make it."); }
    finally { setMaking(null); }
  }

  return (
    <div className="fw-page sk-artifacts">
      <header className="fw-page-head">
        <h1>Artifacts</h1>
        <p>Documents, decks, sheets and files Saker made for you. Make your own too.</p>
        <div className="sk-artifacts-new" role="group" aria-label="New">
          {NEW.map(n => (
            <button key={n.kind} type="button" className="fw-btn fw-btn-quiet" disabled={making !== null} onClick={() => void make(n.kind, n.title)}>
              {making === n.kind ? <Loader2 size={14} className="sk-spin" /> : (() => { const I = ICONS[n.kind]; return <I size={14} />; })()}New {n.label.toLowerCase()}
            </button>
          ))}
        </div>
        {error && <p className="fw-banner fw-banner-error" role="alert">{error}</p>}
      </header>
      {rows === null ? <p className="fw-empty">Loading…</p> : rows.length === 0
        ? <p className="fw-empty">Nothing here yet. Ask Saker to write a report, a deck or a sheet and it lands here.</p>
        : (
          <div className="sk-artifacts-layout" data-open={current ? "" : undefined}>
            <ul className="sk-artifact-list">
              {rows.map(row => {
                const Icon = ICONS[row.type] || FileText;
                return (
                  <li key={row.key}>
                    {row.kind === "editable"
                      ? <button type="button" aria-pressed={open === row.key} onClick={() => setOpen(row.key)}>
                          <Icon size={17} aria-hidden /><span><strong>{row.title}</strong><small>{when(row.at)}</small></span>
                        </button>
                      : <button type="button" onClick={() => void workApi.downloadFile(row.url, row.title)} title={`Download ${row.title}`}>
                          <Icon size={17} aria-hidden /><span><strong>{row.title}</strong><small>From a task, {when(row.at)}</small></span>
                          <Download size={15} aria-hidden className="sk-trail" />
                        </button>}
                  </li>
                );
              })}
            </ul>
            {current?.kind === "editable" && (
              <article className="fw-card sk-artifact-view sk-artifact-view-live">
                <ArtifactViewer artifactId={current.item.id} inline />
              </article>
            )}
          </div>
        )}
    </div>
  );
}
