import { FormEvent, useCallback, useEffect, useState } from "react";
import { ExternalLink, GitPullRequest, Loader2, ScanSearch } from "lucide-react";
import { api, type CodeReview } from "../../lib/api";
import { friendlyError } from "../../lib/friendlyError";
import { Empty, Group, Page, PageHeader, Row, Segmented, Tag } from "../../components/ui/Page";

const DEPTHS = [
  { value: "quick", label: "Quick" },
  { value: "standard", label: "Standard" },
  { value: "deep", label: "Deep" },
] as const;
const DEPTH_HINT: Record<string, string> = {
  quick: "One reviewer looks for bugs.",
  standard: "Three reviewers at once: bugs, security, and performance and maintainability.",
  deep: "Five reviewers: also tests and edge cases, and breaking changes.",
};
const LABEL: Record<string, string> = { important: "Important", pre_existing: "Pre-existing", nit: "Nit" };

/** Code review, like Claude's: several reviewers read the pull request at once, a checker keeps what's real, and
 *  Saker posts it on GitHub as inline comments (or keeps it here). */
export default function ReviewsPage() {
  const [reviews, setReviews] = useState<CodeReview[] | null>(null);
  const [url, setUrl] = useState("");
  const [depth, setDepth] = useState<"quick" | "standard" | "deep">("standard");
  const [post, setPost] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);

  const refresh = useCallback(() => api.codeReviews().then(setReviews).catch((e) => { setReviews([]); setError(friendlyError(e)); }), []);
  useEffect(() => { void refresh(); }, [refresh]);
  useEffect(() => {
    if (!reviews?.some((r) => r.status === "running")) return;
    const t = window.setInterval(() => void refresh(), 4000);
    return () => window.clearInterval(t);
  }, [reviews, refresh]);

  async function onStart(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      const made = await api.startCodeReview({ url: url.trim(), depth, post });
      setUrl(""); setOpen(made.id);
      await refresh();
    } catch (err) { setError(friendlyError(err)); }
    finally { setBusy(false); }
  }

  return (
    <Page>
      <PageHeader title="Code review" description="Paste a pull request. Several reviewers read it at the same time, a checker keeps only real problems, and Saker comments on the lines on GitHub." />
      {error && <div className="pg-alert is-error" role="alert">{error}</div>}
      <Group title="Review a pull request">
        <form className="pg-form" onSubmit={onStart}>
          <label>Pull request link
            <input type="url" value={url} onChange={(e) => setUrl(e.target.value)} required placeholder="https://github.com/owner/repo/pull/123" />
          </label>
          <div className="pg-form-row">
            <div>
              <Segmented label="How thorough" value={depth} options={DEPTHS.map((d) => ({ id: d.value, label: d.label }))} onChange={setDepth} />
              <small className="pg-note" style={{ display: "block", marginTop: 6 }}>{DEPTH_HINT[depth]}</small>
            </div>
            <label className="pg-check"><input type="checkbox" checked={post} onChange={(e) => setPost(e.target.checked)} />Post the review on GitHub</label>
          </div>
          <div className="pg-form-actions">
            <button type="submit" className="set-btn set-btn-primary" disabled={busy || !url.trim()}>
              {busy ? <Loader2 size={14} className="sk-spin" /> : <ScanSearch size={14} />}Start review</button>
          </div>
        </form>
      </Group>

      {reviews === null ? (
        <div className="pg-rows"><div className="pg-empty"><p>Loading reviews…</p></div></div>
      ) : reviews.length === 0 ? (
        <div className="pg-rows"><Empty icon={<GitPullRequest size={18} />} title="No reviews yet" body="Your reviews show here with every finding, ranked by how much it matters." /></div>
      ) : (
        <Group title="Your reviews">
          {reviews.map((r) => (
            <div key={r.id}>
              <Row icon={r.status === "running" ? <Loader2 size={16} className="sk-spin" /> : <GitPullRequest size={16} />}
                   onClick={() => setOpen(open === r.id ? null : r.id)}
                   title={<><span>{r.title || `${r.repo} #${r.number}`}</span>
                     {r.status === "running" ? <Tag tone="muted">Reviewing</Tag> : r.status === "failed" ? <Tag tone="warn">Stopped</Tag>
                       : r.counts.important ? <Tag tone="warn">{r.counts.important} important</Tag> : <Tag tone="ok">No important issues</Tag>}</>}
                   meta={`${r.repo} #${r.number} · ${r.depth}${r.counts.nit ? ` · ${r.counts.nit} nit${r.counts.nit === 1 ? "" : "s"}` : ""}`}>
                {r.review_url && <a className="set-btn" href={r.review_url} target="_blank" rel="noopener" onClick={(e) => e.stopPropagation()}><ExternalLink size={13} />On GitHub</a>}
              </Row>
              {open === r.id && (
                <div className="sk-review">
                  {r.error && <p className="pg-alert is-error">{r.error}</p>}
                  {r.status === "running" && <p className="pg-note">The reviewers are reading the changes. This takes a minute or two.</p>}
                  {r.summary && <p>{r.summary}</p>}
                  {r.findings.map((f, i) => (
                    <article key={i} className="sk-review-finding" data-severity={f.severity}>
                      <header><Tag tone={f.severity === "important" ? "warn" : "muted"}>{LABEL[f.severity] ?? f.severity}</Tag>
                        <strong>{f.title}</strong></header>
                      <code>{f.path}{f.line ? `:${f.line}` : ""}</code>
                      <p>{f.body}</p>
                      {f.suggestion && <p className="sk-review-fix"><b>Fix:</b> {f.suggestion}</p>}
                    </article>
                  ))}
                  {r.status === "done" && r.findings.length === 0 && <p>No problems found.</p>}
                </div>
              )}
            </div>
          ))}
        </Group>
      )}
    </Page>
  );
}
