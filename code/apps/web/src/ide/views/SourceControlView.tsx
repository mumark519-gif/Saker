import { useState } from "react";
import {
  ChevronRight, CircleDot, ExternalLink, Folder, GitBranch, GitCommitHorizontal, GitPullRequest, History, Loader2, Plus, RefreshCw, RotateCcw, Undo2,
} from "lucide-react";
import { api, type Project } from "../../lib/api";
import { FileIcon } from "../FileTreeView";
import type { useIdeDialog } from "../useIdeDialog";

export type GitStatus = { is_repo: boolean; branch: string | null; staged: string[]; unstaged: string[]; untracked: string[]; clean: boolean };
type Commit = { sha: string; author: string; when: string; subject: string };
type Checkpoint = { task_id: string; files?: string[]; updated_at?: string };

type Props = {
  projectId: string;
  project: Project | null;
  status: GitStatus | null;
  log: Commit[];
  checkpoints: Checkpoint[];
  dirty: string[];
  dirs?: Set<string>;
  dialog: ReturnType<typeof useIdeDialog>;
  onRefresh: () => Promise<void>;
  onOpen: (path: string) => void;
  onError: (msg: string) => void;
  onLog: (msg: string) => void;
  onRestoreCheckpoint: (taskId: string) => Promise<void>;
};

function Section({ title, count, children, action, defaultOpen = true }: { title: string; count?: number; children: React.ReactNode; action?: React.ReactNode; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section className="ksc-section">
      <div className="ksc-section-head">
        <button type="button" aria-expanded={open} onClick={() => setOpen((v) => !v)}>
          <ChevronRight size={13} className={open ? "open" : ""} />
          <span>{title}</span>
          {count != null && <span className="ksc-count">{count}</span>}
        </button>
        {action}
      </div>
      {open && <div className="ksc-section-body">{children}</div>}
    </section>
  );
}

function FileRow({ path, letter, onOpen, action, dir: isDir }: { path: string; letter: string; onOpen: () => void; action?: React.ReactNode; dir?: boolean }) {
  path = path.replace(/\/$/, "");
  const slash = path.lastIndexOf("/");
  const name = slash >= 0 ? path.slice(slash + 1) : path;
  const dir = slash >= 0 ? path.slice(0, slash) : "";
  return (
    <div className="ksc-file" role="button" tabIndex={0} onClick={onOpen} onKeyDown={(e) => e.key === "Enter" && onOpen()} title={path}>
      {isDir ? <Folder size={14} className="ft-ico ft-folder" /> : <FileIcon name={name} />}
      <span className="ksc-name">{name}</span>
      {dir && <span className="ksc-dir">{dir}</span>}
      <span className="ksc-actions" onClick={(e) => e.stopPropagation()}>{action}</span>
      <span className={`ksc-letter ksc-${letter}`}>{letter}</span>
    </div>
  );
}

export default function SourceControlView(p: Props) {
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [branches, setBranches] = useState<{ name: string; sha?: string }[] | null>(null);
  const [issues, setIssues] = useState<{ number: number; title: string; state: string; url?: string }[] | null>(null);
  const s = p.status;
  const remote = p.project?.github_repo;

  async function run(label: string, fn: () => Promise<unknown>) {
    setBusy(label);
    try { await fn(); await p.onRefresh(); }
    catch (e) { p.onError(e instanceof Error ? e.message : `${label} failed`); }
    finally { setBusy(null); }
  }

  const commit = () => run("commit", async () => { await api.gitCommit(p.projectId, message.trim()); setMessage(""); });
  const commitPush = () => run("push", async () => {
    const r = await api.githubCommit(p.projectId, message.trim());
    p.onLog(`Pushed ${r.sha.slice(0, 7)} to ${r.branch}`);
    setMessage("");
  });

  if (!s) {
    return <p className="ksc-empty"><Loader2 size={14} className="kx-spin" /> Checking source control…</p>;
  }
  if (!s.is_repo) {
    return (
      <div className="ksc-start">
        <GitBranch size={22} />
        <strong>Track changes with Git</strong>
        <p>Start a repository to commit your work, review history and push to GitHub.</p>
        <button type="button" className="kbtn kbtn-primary" disabled={busy !== null} onClick={() => void run("init", () => api.gitInit(p.projectId))}>Start a repository</button>
      </div>
    );
  }

  const changes = [...s.unstaged.map((f) => ({ f, l: "M" })), ...s.untracked.map((f) => ({ f, l: "U" }))];
  const canCommit = !!message.trim() && s.staged.length > 0 && busy === null;

  return (
    <div className="ksc">
      <div className="ksc-branch">
        <GitBranch size={13} />
        <span>{!s.branch || s.branch === "HEAD" ? (p.log.length ? "Detached" : "New repository") : s.branch}</span>
        {s.clean && <span className="ksc-clean">Up to date</span>}
        <button type="button" className="kicon" title="Refresh" aria-label="Refresh" onClick={() => void run("refresh", async () => undefined)}>
          <RefreshCw size={13} className={busy === "refresh" ? "kx-spin" : ""} />
        </button>
      </div>

      <div className="ksc-commit">
        <textarea rows={2} value={message} onChange={(e) => setMessage(e.target.value)} placeholder={`Message (${/Mac/.test(navigator.platform) ? "⌘" : "Ctrl"}+Enter to commit)`}
                  onKeyDown={(e) => { if ((e.metaKey || e.ctrlKey) && e.key === "Enter" && canCommit) void commit(); }} />
        <div className="ksc-commit-actions">
          <button type="button" className="kbtn kbtn-primary" disabled={!canCommit} onClick={() => void commit()}>
            {busy === "commit" ? <Loader2 size={13} className="kx-spin" /> : <GitCommitHorizontal size={14} />}Commit
          </button>
          {remote && (
            <button type="button" className="kbtn" disabled={!message.trim() || busy !== null} onClick={() => void commitPush()} title={`Commit and push to ${remote}`}>
              {busy === "push" ? <Loader2 size={13} className="kx-spin" /> : null}Commit and push
            </button>
          )}
        </div>
        {s.staged.length === 0 && changes.length > 0 && <p className="ksc-tip">Stage the changes you want to commit.</p>}
      </div>

      <Section title="Staged" count={s.staged.length}>
        {s.staged.length === 0 ? <p className="ksc-none">Nothing staged.</p> : s.staged.map((f) => <FileRow key={`s-${f}`} path={f} letter="A" onOpen={() => p.onOpen(f)} />)}
      </Section>

      <Section title="Changes" count={changes.length}
               action={changes.length > 0 ? (
                 <button type="button" className="kicon" title="Stage all changes" aria-label="Stage all changes" onClick={() => void run("stage", () => api.gitAdd(p.projectId))}><Plus size={14} /></button>
               ) : undefined}>
        {changes.length === 0 ? <p className="ksc-none">No changes.</p> : changes.map(({ f, l }) => (
          <FileRow key={`c-${f}`} path={f} letter={l} dir={f.endsWith("/") || p.dirs?.has(f)} onOpen={() => { if (!(f.endsWith("/") || p.dirs?.has(f))) p.onOpen(f); }}
                   action={<button type="button" className="kicon" title="Stage" aria-label={`Stage ${f}`} onClick={() => void run("stage", () => api.gitAdd(p.projectId, [f]))}><Plus size={13} /></button>} />
        ))}
      </Section>

      {p.dirty.length > 0 && (
        <Section title="Unsaved in editor" count={p.dirty.length}>
          {p.dirty.map((f) => <FileRow key={`d-${f}`} path={f} letter="●" onOpen={() => p.onOpen(f)} />)}
        </Section>
      )}

      {remote && (
        <Section title="GitHub" defaultOpen={false}>
          <a className="ksc-remote" href={`https://github.com/${remote}`} target="_blank" rel="noreferrer"><ExternalLink size={12} />{remote}</a>
          <div className="ksc-gh-actions">
            <button type="button" className="kbtn kbtn-sm" onClick={async () => {
              const v = await p.dialog.prompt({ title: "Create a pull request", fields: [
                { name: "title", label: "Title", value: "Saker Code changes" },
                { name: "head", label: "From branch", value: p.project?.github_branch || s.branch || "main" },
                { name: "body", label: "Description", multiline: true, placeholder: "What changed and why" },
              ], confirmLabel: "Create pull request" });
              if (v) void run("pr", async () => { const r = await api.githubCreatePr(p.projectId, v.title, v.body, v.head); p.onLog(`Opened pull request #${r.number}${r.url ? ` ${r.url}` : ""}`); });
            }}><GitPullRequest size={13} />Pull request</button>
            <button type="button" className="kbtn kbtn-sm" onClick={async () => {
              const v = await p.dialog.prompt({ title: "Create a branch", fields: [{ name: "name", label: "Branch name", placeholder: "feature/checkout-retries" }], confirmLabel: "Create branch" });
              if (v) void run("branch", async () => { const r = await api.githubCreateBranch(p.projectId, v.name); p.onLog(`Created branch ${r.name}`); });
            }}><GitBranch size={13} />Branch</button>
            <button type="button" className="kbtn kbtn-sm" onClick={async () => {
              const v = await p.dialog.prompt({ title: "Open an issue", fields: [{ name: "title", label: "Title" }, { name: "body", label: "Details", multiline: true }], confirmLabel: "Open issue" });
              if (v) void run("issue", async () => { const r = await api.githubCreateIssue(p.projectId, v.title, v.body); p.onLog(`Opened issue #${r.number}`); });
            }}><CircleDot size={13} />Issue</button>
          </div>
          <div className="ksc-gh-lists">
            <button type="button" className="ksc-link" onClick={() => void api.githubBranches(p.projectId).then((r) => setBranches(r.branches || [])).catch((e) => p.onError(e.message))}>Show branches</button>
            <button type="button" className="ksc-link" onClick={() => void api.githubIssues(p.projectId).then((r) => setIssues(r.issues || [])).catch((e) => p.onError(e.message))}>Show issues</button>
          </div>
          {branches && <ul className="ksc-list">{branches.slice(0, 15).map((b) => <li key={b.name}><GitBranch size={12} />{b.name}<code>{b.sha?.slice(0, 7)}</code></li>)}</ul>}
          {issues && <ul className="ksc-list">{issues.slice(0, 15).map((i) => <li key={i.number}><CircleDot size={12} className={i.state === "open" ? "ksc-open" : ""} />#{i.number} {i.title}</li>)}</ul>}
        </Section>
      )}

      <Section title="History" count={p.log.length} defaultOpen={false}>
        {p.log.length === 0 ? <p className="ksc-none">No commits yet.</p> : (
          <ol className="ksc-history">
            {p.log.slice(0, 20).map((c) => (
              <li key={c.sha}><History size={12} /><div><strong>{c.subject}</strong><span>{c.author} · {c.when} · <code>{c.sha.slice(0, 7)}</code></span></div></li>
            ))}
          </ol>
        )}
      </Section>

      <Section title="Agent checkpoints" count={p.checkpoints.length} defaultOpen={false}>
        {p.checkpoints.length === 0 ? <p className="ksc-none">Saker saves a checkpoint before every agent change.</p> : p.checkpoints.slice(0, 12).map((c) => (
          <div key={c.task_id} className="ksc-checkpoint">
            <Undo2 size={13} />
            <span>{(c.files || []).length} file{(c.files || []).length === 1 ? "" : "s"}{c.updated_at ? ` · ${new Date(c.updated_at).toLocaleString()}` : ""}</span>
            <button type="button" className="kbtn kbtn-sm" onClick={async () => {
              if (await p.dialog.confirm({ title: "Restore this checkpoint?", description: "Files the agent changed go back to how they were before that run. Other files aren't touched.", confirmLabel: "Restore" })) {
                void run("restore", () => p.onRestoreCheckpoint(c.task_id));
              }
            }}><RotateCcw size={12} />Restore</button>
          </div>
        ))}
      </Section>
    </div>
  );
}
