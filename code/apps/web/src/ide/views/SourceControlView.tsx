import { useEffect, useState } from "react";
import {
  ArrowDownToLine, ArrowUpFromLine, Check, ChevronDown, ChevronRight, CircleDot, Ellipsis, ExternalLink, FileDiff, GitBranch, GitCommitHorizontal, GitPullRequest, Loader2, Minus, Plus, RefreshCw, RotateCcw, Sparkles, Undo2,
} from "lucide-react";
import { api, type GitChange, type GitCommit, type GitStatus, type Project } from "../../lib/api";
import { FileIcon } from "../FileTreeView";
import type { useIdeDialog } from "../useIdeDialog";

type Checkpoint = { task_id: string; files?: string[]; updated_at?: string };

type Props = {
  projectId: string;
  project: Project | null;
  status: GitStatus | null;
  log: GitCommit[];
  checkpoints: Checkpoint[];
  dialog: ReturnType<typeof useIdeDialog>;
  onRefresh: () => Promise<void>;
  onOpen: (path: string) => void;
  onDiff: (c: GitChange) => void;
  onCommitDiff: (sha: string, path: string, subject: string) => void;
  onPickBranch: () => void;
  onFilesChanged: () => Promise<void>;
  /** Save open files, so what's committed is what's on screen. */
  saveAll: () => Promise<boolean>;
  onError: (msg: string) => void;
  onLog: (msg: string) => void;
  onRestoreCheckpoint: (taskId: string) => Promise<void>;
};

const LABEL: Record<string, string> = { M: "Modified", A: "Added", D: "Deleted", R: "Renamed", C: "Copied", U: "New", "!": "Conflict", T: "Type changed" };

function Section({ title, count, children, action, defaultOpen = true, onOpen }: { title: string; count?: number; children: React.ReactNode; action?: React.ReactNode; defaultOpen?: boolean; onOpen?: () => void }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className="ksc-section">
      <div className="ksc-section-head">
        <button type="button" aria-expanded={open} onClick={() => { if (!open) onOpen?.(); setOpen((v) => !v); }}>
          <ChevronRight size={13} className={open ? "open" : ""} /><span>{title}</span>{count != null && <span className="ksc-count">{count}</span>}
        </button>
        {action}
      </div>
      {open && <div className="ksc-section-body">{children}</div>}
    </section>
  );
}

function FileRow({ c, onClick, children }: { c: { path: string; status: string }; onClick: () => void; children?: React.ReactNode }) {
  const path = c.path.replace(/\/$/, "");
  const name = path.split("/").pop() || path, dir = path.slice(0, -name.length).replace(/\/$/, "");
  return (
    <div className="ksc-file" role="button" tabIndex={0} onClick={onClick} onKeyDown={(e) => { if (e.key === "Enter" && e.target === e.currentTarget) onClick(); }} title={`${path} · ${LABEL[c.status] || "Changed"}`}>
      <FileIcon name={name} /><span className={`ksc-name ${c.status === "D" ? "ksc-gone" : ""}`}>{name}</span>{dir && <span className="ksc-dir">{dir}</span>}
      <span className="ksc-actions" onClick={(e) => e.stopPropagation()}>{children}</span>
      <span className={`ksc-letter ksc-${c.status === "!" ? "conflict" : c.status}`}>{c.status}</span>
    </div>
  );
}

function History({ projectId, log, onCommitDiff, onError }: { projectId: string; log: GitCommit[]; onCommitDiff: Props["onCommitDiff"]; onError: (m: string) => void }) {
  const [open, setOpen] = useState<string | null>(null);
  const [files, setFiles] = useState<Record<string, { path: string; status: string }[]>>({});
  return (
    <ol className="ksc-history">
      {log.map((c) => (
        <li key={c.sha}>
          <button type="button" aria-expanded={open === c.sha} onClick={() => {
            setOpen((o) => (o === c.sha ? null : c.sha));
            if (!files[c.sha]) void api.gitCommitFiles(projectId, c.sha).then((r) => setFiles((f) => ({ ...f, [c.sha]: r.files }))).catch((e) => onError(e.message));
          }}>
            <span className="ksc-dot" aria-hidden /><div><strong>{c.subject}</strong><span>{c.author} · {c.when} · <code>{c.sha.slice(0, 7)}</code></span></div>
          </button>
          {open === c.sha && (files[c.sha] ? files[c.sha].map((f) => <FileRow key={f.path} c={f} onClick={() => onCommitDiff(c.sha, f.path, c.subject)} />) : <p className="ksc-none">Loading…</p>)}
        </li>
      ))}
    </ol>
  );
}

export default function SourceControlView(p: Props) {
  const draftKey = `saker_commit:${p.projectId}`;
  const [message, setMessageState] = useState(() => { try { return localStorage.getItem(draftKey) || ""; } catch { return ""; } });
  const setMessage = (m: string) => { setMessageState(m); try { if (m) localStorage.setItem(draftKey, m); else localStorage.removeItem(draftKey); } catch { /* not kept */ } };
  const [busy, setBusy] = useState<string | null>(null);
  const [menu, setMenu] = useState<"commit" | "more" | null>(null);
  const [issues, setIssues] = useState<{ number: number; title: string; state: string }[] | null>(null);
  const s = p.status, id = p.projectId;
  const onGitHub = p.project?.github_repo;
  useEffect(() => {
    if (!menu) return;
    const close = () => setMenu(null);
    window.addEventListener("click", close);
    return () => window.removeEventListener("click", close);
  }, [menu]);

  async function run(label: string, fn: () => Promise<unknown>) {
    setBusy(label);
    try { await fn(); return true; }
    catch (e) { p.onError(e instanceof Error ? e.message : "That didn't work."); return false; }
    finally { await p.onRefresh().catch(() => undefined); setBusy(null); }
  }

  if (!s) return <p className="ksc-empty"><Loader2 size={14} className="kx-spin" /> Checking source control…</p>;
  if (!s.is_repo) {
    return (
      <div className="ksc-start">
        <GitBranch size={22} /><strong>Track changes with Git</strong>
        <p>Start a repository to commit your work, review history and push to GitHub.</p>
        <button type="button" className="kbtn kbtn-primary" disabled={busy !== null} onClick={() => void run("init", () => api.gitInit(id))}>Start a repository</button>
      </div>
    );
  }

  const staged = s.changes.filter((c) => c.staged), conflicts = s.changes.filter((c) => c.status === "!"), changes = s.changes.filter((c) => !c.staged && c.status !== "!");
  const nothing = s.changes.length === 0;
  const branch = !s.branch || s.branch === "HEAD" ? (p.log.length ? "No branch" : "New repository") : s.branch;

  async function commit(then?: "push" | "sync", amend = false) {
    if (!(await p.saveAll())) return;
    const text = message.trim() || (amend ? p.log[0]?.subject || "" : "");
    if (!text) { p.onError("Write a commit message first, or let Saker write one."); return; }
    // Like VS Code: with nothing staged, commit everything.
    const ok = await run("commit", () => api.gitCommit(id, text, { all: staged.length === 0 && !amend, amend }));
    if (!ok) return;
    setMessage("");
    if (then) await sync(then);
  }
  const sync = (how: "push" | "pull" | "fetch" | "sync") => run(how === "fetch" ? "refresh" : "sync", async () => {
    if (how === "sync" || how === "pull") { await api.gitSync(id, "pull"); await p.onFilesChanged(); }
    if (how === "sync" || how === "push") await api.gitSync(id, "push");
    if (how === "fetch") await api.gitSync(id, "fetch");
    p.onLog(how === "fetch" ? "Checked the remote for new commits." : how === "pull" ? "Pulled the latest commits." : `Pushed ${s!.branch}.`);
  });
  async function discard(list: GitChange[]) {
    const fresh = list.filter((c) => c.status === "U").length;
    const one = list.length === 1 ? list[0].path.replace(/\/$/, "").split("/").pop() : null;
    if (!(await p.dialog.confirm({ title: one ? `Discard changes to ${one}?` : `Discard changes to ${list.length} files?`, danger: true, confirmLabel: "Discard",
      description: fresh === list.length ? `${one ? "This new file" : "These new files"} will be deleted. This can't be undone.` : `Your edits since the last commit will be lost${fresh ? `, and ${fresh} new file${fresh === 1 ? "" : "s"} deleted` : ""}. This can't be undone.` }))) return;
    await run("discard", async () => { await api.gitPaths(id, "discard", list.map((c) => c.path)); await p.onFilesChanged(); });
  }
  const write = () => run("write", async () => setMessage((await api.commitMessage(id)).message));
  const row = (c: GitChange) => (
    <FileRow key={`${c.staged}-${c.path}`} c={c} onClick={() => (c.path.endsWith("/") ? undefined : c.status === "!" ? p.onOpen(c.path) : p.onDiff(c))}>
      {c.staged ? (
        <button type="button" className="kicon" title="Unstage" aria-label={`Unstage ${c.path}`} onClick={() => void run("stage", () => api.gitPaths(id, "unstage", [c.path]))}><Minus size={13} /></button>
      ) : (<>
        {c.status !== "!" && <button type="button" className="kicon" title="Discard changes" aria-label={`Discard ${c.path}`} onClick={() => void discard([c])}><Undo2 size={13} /></button>}
        <button type="button" className="kicon" title={c.status === "!" ? "Mark as resolved" : "Stage"} aria-label={`Stage ${c.path}`} onClick={() => void run("stage", () => api.gitPaths(id, "add", [c.path]))}>{c.status === "!" ? <Check size={13} /> : <Plus size={13} />}</button>
      </>)}
    </FileRow>
  );
  const waiting = s.ahead + s.behind > 0 || (!s.upstream && s.remote && s.branch !== "HEAD" && p.log.length > 0);

  return (
    <div className="ksc">
      <div className="ksc-branch">
        <button type="button" className="ksc-branch-name" onClick={p.onPickBranch} title="Switch or create a branch"><GitBranch size={13} /><span>{branch}</span><ChevronDown size={12} /></button>
        <button type="button" className="kicon" title="Check the remote and refresh" aria-label="Refresh" disabled={busy !== null} onClick={() => void (s.remote ? sync("fetch") : run("refresh", async () => undefined))}><RefreshCw size={13} className={busy === "refresh" ? "kx-spin" : ""} /></button>
        <span className="ksc-pop">
          <button type="button" className="kicon" title="More" aria-label="More" aria-expanded={menu === "more"} onClick={(e) => { e.stopPropagation(); setMenu((m) => (m === "more" ? null : "more")); }}><Ellipsis size={14} /></button>
          {menu === "more" && (
            <div className="ksc-menu" role="menu">
              <button role="menuitem" disabled={!s.upstream} onClick={() => void sync("pull")}>Pull</button>
              <button role="menuitem" disabled={!s.remote} onClick={() => void sync("push")}>{s.upstream ? "Push" : "Publish branch"}</button>
              <hr />
              <button role="menuitem" disabled={nothing} onClick={() => void run("stash", async () => { if (await p.saveAll()) { await api.gitStash(id, "push"); await p.onFilesChanged(); } })}>Stash changes</button>
              <button role="menuitem" onClick={() => void run("stash", async () => { await api.gitStash(id, "pop"); await p.onFilesChanged(); })}>Bring back stashed changes</button>
              <hr />
              <button role="menuitem" disabled={!changes.length} onClick={() => void discard(changes)}>Discard all changes…</button>
            </div>
          )}
        </span>
      </div>

      <div className="ksc-commit">
        <div className="ksc-message">
          <textarea rows={3} value={message} onChange={(e) => setMessage(e.target.value)} aria-label="Commit message" placeholder={`Message (${/Mac/.test(navigator.platform) ? "⌘" : "Ctrl"}+Enter to commit)`}
                    onKeyDown={(e) => { if ((e.metaKey || e.ctrlKey) && e.key === "Enter") { e.preventDefault(); void commit(); } }} />
          <button type="button" className="kicon" title="Write the message with AI" aria-label="Write the message with AI" disabled={nothing || busy !== null} onClick={() => void write()}>{busy === "write" ? <Loader2 size={14} className="kx-spin" /> : <Sparkles size={14} />}</button>
        </div>
        {nothing && waiting ? (
          <button type="button" className="kbtn kbtn-primary ksc-wide" disabled={busy !== null} onClick={() => void sync(s.upstream ? "sync" : "push")}>
            {busy === "sync" ? <Loader2 size={13} className="kx-spin" /> : <ArrowUpFromLine size={14} />}{s.upstream ? "Sync changes" : "Publish branch"}
            {s.behind > 0 && <span>{s.behind}<ArrowDownToLine size={11} /></span>}{s.ahead > 0 && <span>{s.ahead}<ArrowUpFromLine size={11} /></span>}
          </button>
        ) : (
          <div className="ksc-split ksc-pop">
            <button type="button" className="kbtn kbtn-primary" disabled={(nothing && !message.trim()) || conflicts.length > 0 || busy !== null} onClick={() => void commit()}>
              {busy === "commit" || busy === "sync" ? <Loader2 size={13} className="kx-spin" /> : <GitCommitHorizontal size={14} />}{staged.length || nothing ? "Commit" : "Commit all"}
            </button>
            <button type="button" className="kbtn kbtn-primary" aria-label="More ways to commit" aria-expanded={menu === "commit"} disabled={busy !== null} onClick={(e) => { e.stopPropagation(); setMenu((m) => (m === "commit" ? null : "commit")); }}><ChevronDown size={13} /></button>
            {menu === "commit" && (
              <div className="ksc-menu" role="menu">
                <button role="menuitem" disabled={!s.remote || nothing} onClick={() => void commit("push")}>Commit and push</button>
                <button role="menuitem" disabled={!s.upstream || nothing} onClick={() => void commit("sync")}>Commit and sync</button>
                <button role="menuitem" disabled={!p.log.length} onClick={() => void commit(undefined, true)}>Add to the last commit</button>
              </div>
            )}
          </div>
        )}
      </div>

      {conflicts.length > 0 && <Section title="Conflicts" count={conflicts.length}><p className="ksc-tip">Open each file, choose what to keep, save it, then mark it as resolved.</p>{conflicts.map(row)}</Section>}
      {staged.length > 0 && (
        <Section title="Staged changes" count={staged.length} action={<button type="button" className="kicon" title="Unstage all" aria-label="Unstage all" onClick={() => void run("stage", () => api.gitPaths(id, "unstage"))}><Minus size={14} /></button>}>{staged.map(row)}</Section>
      )}
      <Section title="Changes" count={changes.length} action={changes.length > 0 ? (<>
        <button type="button" className="kicon" title="Discard all" aria-label="Discard all" onClick={() => void discard(changes)}><Undo2 size={13} /></button>
        <button type="button" className="kicon" title="Stage all" aria-label="Stage all changes" onClick={() => void run("stage", () => api.gitPaths(id, "add"))}><Plus size={14} /></button></>) : undefined}>
        {changes.length === 0 ? <p className="ksc-none">{nothing ? "Everything is committed." : "No other changes."}</p> : changes.map(row)}
      </Section>

      {onGitHub && (
        <Section title="GitHub" defaultOpen={false}>
          <a className="ksc-remote" href={`https://github.com/${onGitHub}`} target="_blank" rel="noreferrer"><ExternalLink size={12} />{onGitHub}</a>
          <div className="ksc-gh-actions">
            <button type="button" className="kbtn kbtn-sm" onClick={async () => {
              const v = await p.dialog.prompt({ title: "Create a pull request", fields: [
                { name: "title", label: "Title", value: p.log[0]?.subject || "" }, { name: "head", label: "From branch", value: s.branch || "" },
                { name: "body", label: "Description", multiline: true, placeholder: "What changed and why" }], confirmLabel: "Create pull request" });
              if (v) void run("pr", async () => { const r = await api.githubCreatePr(id, v.title, v.body, v.head); p.onLog(`Opened pull request #${r.number}${r.url ? ` ${r.url}` : ""}`); if (r.url) window.open(r.url, "_blank", "noopener"); });
            }}><GitPullRequest size={13} />Pull request</button>
            <button type="button" className="kbtn kbtn-sm" onClick={async () => {
              const v = await p.dialog.prompt({ title: "Open an issue", fields: [{ name: "title", label: "Title" }, { name: "body", label: "Details", multiline: true }], confirmLabel: "Open issue" });
              if (v) void run("issue", async () => { const r = await api.githubCreateIssue(id, v.title, v.body); p.onLog(`Opened issue #${r.number}`); });
            }}><CircleDot size={13} />Issue</button>
          </div>
          <button type="button" className="ksc-link" onClick={() => void api.githubIssues(id).then((r) => setIssues(r.issues || [])).catch((e) => p.onError(e.message))}>Show issues</button>
          {issues && <ul className="ksc-list">{issues.length ? issues.slice(0, 20).map((i) => <li key={i.number}><CircleDot size={12} className={i.state === "open" ? "ksc-open" : ""} />#{i.number} {i.title}</li>) : <li>No issues.</li>}</ul>}
        </Section>
      )}

      <Section title="History" count={p.log.length} defaultOpen={nothing}>
        {p.log.length === 0 ? <p className="ksc-none">No commits yet.</p> : <History projectId={id} log={p.log} onCommitDiff={p.onCommitDiff} onError={p.onError} />}
      </Section>

      <Section title="Agent checkpoints" count={p.checkpoints.length} defaultOpen={false}>
        {p.checkpoints.length === 0 ? <p className="ksc-none">Saker saves a checkpoint before every agent change.</p> : p.checkpoints.slice(0, 12).map((c) => (
          <div key={c.task_id} className="ksc-checkpoint">
            <FileDiff size={13} /><span>{(c.files || []).length} file{(c.files || []).length === 1 ? "" : "s"}{c.updated_at ? ` · ${new Date(c.updated_at).toLocaleString()}` : ""}</span>
            <button type="button" className="kbtn kbtn-sm" onClick={async () => {
              if (await p.dialog.confirm({ title: "Restore this checkpoint?", description: "Files the agent changed go back to how they were before that run. Other files aren't touched.", confirmLabel: "Restore" })) void run("restore", () => p.onRestoreCheckpoint(c.task_id));
            }}><RotateCcw size={12} />Restore</button>
          </div>
        ))}
      </Section>
    </div>
  );
}
