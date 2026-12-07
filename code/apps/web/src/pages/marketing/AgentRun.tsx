import { GitPullRequest } from "lucide-react";

/** A Saker Code run, drawn in the page: clone, change, tests, pull request. */
export function AgentRun() {
  return (
    <div className="mk-agent" aria-label="Example Saker Code agent run">
      <div className="mk-agent-head"><span>fix: session expires too early</span><span className="mk-agent-branch">saker/fix-session-ttl</span></div>
      <pre className="mk-agent-diff">
        <span className="mk-del">-SESSION_TTL = timedelta(hours=8)</span>
        <span className="mk-add">+SESSION_TTL = timedelta(hours=24)</span>
        <span className="mk-add">+start = start.astimezone(timezone.utc)</span>
      </pre>
      <ol className="mk-agent-log">
        <li><span>Clone</span><code>acme/shop · main</code><em /></li>
        <li><span>Edit</span><code>auth/session.py</code><em className="mk-pass">2 lines</em></li>
        <li><span>Test</span><code>pytest · 212 passed</code><em className="mk-pass">pass</em></li>
      </ol>
      <div className="mk-agent-proof"><GitPullRequest size={16} /><span><strong>Pull request #418 opened.</strong> The change, the test run and why it was made — ready for your review.</span></div>
    </div>
  );
}
