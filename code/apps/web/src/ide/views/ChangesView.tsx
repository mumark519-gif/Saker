import { useState } from "react";
import { DiffEditor } from "@monaco-editor/react";
import { Check, ChevronRight, FileDiff, Undo2 } from "lucide-react";
import { api } from "../../lib/api";
import { FileIcon } from "../FileTreeView";

export type FileChange = {
  path: string;
  diff: string;
  tool?: string;
  ok?: boolean;
  checkpoint_task_id?: string;
  before?: string;
  after?: string;
  hunks?: Array<{ index: number; tag: string; before: string; after: string }>;
  rejectedHunks?: number[];
};

type Props = {
  projectId: string;
  changes: FileChange[];
  setChanges: React.Dispatch<React.SetStateAction<FileChange[]>>;
  activeCheckpointId: string | null;
  monacoTheme: string;
  openFile: (path: string) => Promise<void>;
  reload: () => Promise<void>;
  onError: (msg: string) => void;
  onLog: (msg: string) => void;
};

function stats(diff: string) {
  let add = 0, del = 0;
  for (const l of diff.split("\n")) {
    if (l.startsWith("+++") || l.startsWith("---")) continue;
    if (l.startsWith("+")) add++;
    else if (l.startsWith("-")) del++;
  }
  return { add, del };
}

type HunkResult = { before?: string; content: string; diff: string; remaining_hunks?: { index: number; tag: string; before: string; after: string }[] };

export default function ChangesView(p: Props) {
  const [open, setOpen] = useState<Set<string>>(new Set(p.changes.slice(0, 1).map((c) => c.path)));

  if (p.changes.length === 0) {
    return (
      <div className="ksc-start">
        <FileDiff size={22} />
        <strong>No changes to review</strong>
        <p>When the agent or an inline edit changes a file, you review it here and keep or undo each change.</p>
      </div>
    );
  }

  const idFor = (c: FileChange) => c.checkpoint_task_id || p.activeCheckpointId;
  const remove = (path: string) => p.setChanges((prev) => prev.filter((c) => c.path !== path));

  async function keep(c: FileChange) {
    const id = idFor(c);
    if (!id) { p.onError("This change has no checkpoint, so it can't be kept or undone here."); return; }
    try { await api.acceptCheckpoint(p.projectId, id, c.path); remove(c.path); }
    catch (e) { p.onError(e instanceof Error ? e.message : "Couldn't keep the change"); }
  }
  async function undo(c: FileChange) {
    const id = idFor(c);
    if (!id) { p.onError("This change has no checkpoint, so it can't be kept or undone here."); return; }
    try {
      await api.restoreCheckpoint(p.projectId, id, c.path);
      remove(c.path);
      await p.reload();
      await p.openFile(c.path);
      p.onLog(`Undid the change to ${c.path}`);
    } catch (e) { p.onError(e instanceof Error ? e.message : "Couldn't undo the change"); }
  }
  async function hunk(c: FileChange, index: number, action: "keep" | "reject") {
    try {
      const res = (await api.applyHunk(p.projectId, {
        path: c.path, before: c.before!, after: c.after!, hunk_index: index, action, checkpoint_task_id: idFor(c) || undefined,
      })) as HunkResult;
      p.setChanges((prev) => prev.map((fc) => fc.path !== c.path ? fc : {
        ...fc,
        before: action === "keep" ? res.before : res.before ?? fc.before,
        after: res.content,
        diff: res.diff,
        rejectedHunks: [],
        hunks: (res.remaining_hunks || []).map((h) => ({ index: h.index, tag: h.tag, before: h.before, after: h.after })),
      }));
      await p.openFile(c.path);
    } catch (e) { p.onError(e instanceof Error ? e.message : "Couldn't apply the change"); }
  }

  const total = p.changes.reduce((acc, c) => { const s = stats(c.diff || ""); return { add: acc.add + s.add, del: acc.del + s.del }; }, { add: 0, del: 0 });

  return (
    <div className="kch">
      <div className="kch-summary">
        <div>
          <strong>{p.changes.length} file{p.changes.length === 1 ? "" : "s"} changed</strong>
          <span><em className="kch-add">+{total.add}</em> <em className="kch-del">−{total.del}</em></span>
        </div>
        <div className="kch-all">
          <button type="button" className="kbtn kbtn-sm" onClick={() => void (async () => { for (const c of [...p.changes]) await undo(c); })()}><Undo2 size={12} />Undo all</button>
          <button type="button" className="kbtn kbtn-primary kbtn-sm" onClick={() => void (async () => { for (const c of [...p.changes]) await keep(c); })()}><Check size={12} />Keep all</button>
        </div>
      </div>
      {p.changes.map((c) => {
        const name = c.path.split("/").pop() || c.path;
        const s = stats(c.diff || "");
        const isOpen = open.has(c.path);
        const hunks = (c.hunks || []).filter((h) => !(c.rejectedHunks || []).includes(h.index));
        return (
          <div key={c.path} className="kch-file">
            <div className="kch-head">
              <button type="button" className="kch-toggle" aria-expanded={isOpen}
                      onClick={() => setOpen((o) => { const n = new Set(o); if (n.has(c.path)) n.delete(c.path); else n.add(c.path); return n; })}>
                <ChevronRight size={13} className={isOpen ? "open" : ""} />
                <FileIcon name={name} />
                <span className="ks-name" title={c.path}>{name}</span>
                <em className="kch-add">+{s.add}</em><em className="kch-del">−{s.del}</em>
              </button>
              <button type="button" className="kicon" title="Undo this file" aria-label={`Undo ${c.path}`} onClick={() => void undo(c)}><Undo2 size={13} /></button>
              <button type="button" className="kicon kicon-ok" title="Keep this file" aria-label={`Keep ${c.path}`} onClick={() => void keep(c)}><Check size={14} /></button>
            </div>
            {isOpen && (
              <div className="kch-body">
                {typeof c.before === "string" && typeof c.after === "string" ? (
                  <div className="kch-diff">
                    <DiffEditor height="260px" theme={p.monacoTheme} original={c.before} modified={c.after}
                                options={{ readOnly: true, renderSideBySide: false, minimap: { enabled: false }, scrollBeyondLastLine: false, fontSize: 12, lineNumbers: "off", renderOverviewRuler: false }} />
                  </div>
                ) : (
                  <pre className="kide-diff">{c.diff || "No line changes."}</pre>
                )}
                {hunks.length > 1 && typeof c.before === "string" && typeof c.after === "string" && (
                  <div className="kch-hunks">
                    {hunks.map((h) => (
                      <div key={h.index} className="kch-hunk">
                        <span>Change {h.index + 1}</span>
                        <button type="button" className="ksc-link" onClick={() => void hunk(c, h.index, "reject")}>Undo</button>
                        <button type="button" className="ksc-link" onClick={() => void hunk(c, h.index, "keep")}>Keep</button>
                      </div>
                    ))}
                  </div>
                )}
                <button type="button" className="ksc-link" onClick={() => void p.openFile(c.path)}>Open file</button>
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
