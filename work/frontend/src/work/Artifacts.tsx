import { useEffect, useState } from "react";
import { Copy, Download, FileText, Presentation, Sheet } from "lucide-react";
import { when, workApi, type EditableArtifact, type Job } from "./api";

type Row =
  | { key: string; kind: "editable"; title: string; type: string; at: string; item: EditableArtifact }
  | { key: string; kind: "file"; title: string; type: string; at: string; url: string; jobId: string };

const ICONS: Record<string, typeof FileText> = { presentation: Presentation, spreadsheet: Sheet };

// Everything Saker has made for you: documents, decks, sheets and files from tasks.
export default function Artifacts() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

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

  return (
    <div className="fw-page sk-artifacts">
      <header className="fw-page-head">
        <h1>Artifacts</h1>
        <p>Documents, decks, sheets and files Saker made for you.</p>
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
                      ? <button type="button" aria-pressed={open === row.key} onClick={() => { setOpen(row.key); setCopied(false); }}>
                          <Icon size={17} aria-hidden /><span><strong>{row.title}</strong><small>{when(row.at)}</small></span>
                        </button>
                      : <a href={row.url} target="_blank" rel="noreferrer">
                          <Icon size={17} aria-hidden /><span><strong>{row.title}</strong><small>From a task, {when(row.at)}</small></span>
                          <Download size={15} aria-hidden className="sk-trail" />
                        </a>}
                  </li>
                );
              })}
            </ul>
            {current?.kind === "editable" && (
              <article className="fw-card sk-artifact-view">
                <header>
                  <h2>{current.title}</h2>
                  <button className="fw-btn fw-btn-quiet" onClick={async () => {
                    try { await navigator.clipboard.writeText(current.item.content); setCopied(true); } catch { /* clipboard blocked */ }
                  }}><Copy size={14} aria-hidden />{copied ? "Copied" : "Copy"}</button>
                </header>
                <div className="sk-artifact-body">{current.item.content}</div>
              </article>
            )}
          </div>
        )}
    </div>
  );
}
