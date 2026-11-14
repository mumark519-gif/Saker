import { Link } from "react-router-dom";

export default function Landing() {
  return (
    <>
      <section className="hero enterprise-hero">
        <div>
          <p className="eyebrow">Kernel AI · Agent + IDE + Desktop</p>
          <h1>The AI coding platform for autonomous work and a real IDE.</h1>
          <p className="hero-lead">
            Kernel Agent runs cloud coding tasks that keep going when you close the browser.
            Kernel IDE is a professional editor with the same shared engine in the sidebar —
            the pattern Cursor, Claude Code, and Codex users expect, as one Kernel product.
          </p>
          <div className="cta-row">
            <Link to="/signup"><button className="primary" type="button">Start free</button></Link>
            <Link to="/pricing"><button type="button">Compare plans</button></Link>
            <Link to="/download"><button type="button">Download desktop</button></Link>
          </div>
          <p className="muted micro">No fabricated testimonials. Checkout stays fail-closed until billing is configured.</p>
        </div>
        <div className="hero-visual product-frame">
          <div className="frame-chrome">
            <span>Kernel Agent</span>
            <span className="muted">cloud · leased worker</span>
          </div>
          <pre>{`goal: harden auth + add credits ledger
status: running · attempt 1 · worker local-dev-1
plan: inspect → edit → verify
✓ read_file apps/api/app/security.py
✓ edit_file apps/api/app/services/credits.py
… run_terminal pytest (sandbox)
privacy: secrets never leave the server`}</pre>
        </div>
      </section>

      <section className="marketing-section">
        <h2>Two surfaces. One intelligence.</h2>
        <p className="lead muted">Do not confuse a chat window with an agent, or a sidebar bot with a weaker model. Both experiences share tools, sandbox, models, usage, and task history.</p>
        <div className="feature-trio">
          <article>
            <h3>Kernel Agent</h3>
            <p>Task queue, plans, tool timeline, approvals, checkpoints, pause/resume/cancel. Cloud workers own execution — not your browser tab.</p>
            <Link to="/features/autonomous-agents">Explore agents →</Link>
          </article>
          <article>
            <h3>Kernel IDE</h3>
            <p>Monaco editor, nested file tree, diffs, Ask/Plan/Agent/Debug, command palette, and the same agent with open-file context.</p>
            <Link to="/features/ide">Explore IDE →</Link>
          </article>
          <article>
            <h3>Desktop</h3>
            <p>Tauri shell over the same React UI with local workspace adapters. Installers appear only after verified builds.</p>
            <Link to="/download">Download →</Link>
          </article>
        </div>
      </section>

      <section className="marketing-section">
        <h2>Built like the products developers already trust</h2>
        <div className="compare-strip">
          <div>
            <h4>Like Cursor</h4>
            <ul>
              <li>IDE-first coding + agent sidebar</li>
              <li>Models, plans, usage in settings</li>
              <li>Marketplace, skills, rules, MCP</li>
              <li>Individual + Teams/Enterprise split</li>
            </ul>
          </div>
          <div>
            <h4>Like Claude Code</h4>
            <ul>
              <li>Skills (`SKILL.md`) and slash invokes</li>
              <li>Project memory / rules</li>
              <li>Plan mode without silent edits</li>
              <li>Team/org managed settings readiness</li>
            </ul>
          </div>
          <div>
            <h4>Like Codex</h4>
            <ul>
              <li>Cloud tasks that survive laptop sleep</li>
              <li>Permissions and sandbox boundaries</li>
              <li>Plugins / connectors for workflows</li>
              <li>Solo vs Business commercial lanes</li>
            </ul>
          </div>
        </div>
      </section>

      <section className="marketing-section">
        <h2>Customize: skills, plugins, MCP</h2>
        <p className="lead muted">Browse the Kernel marketplace, install first-party packs when allowed by plan, and author project skills under <code>.kernel/skills</code>.</p>
        <div className="cta-row">
          <Link to="/features/marketplace"><button type="button">Marketplace</button></Link>
          <Link to="/app/settings/marketplace"><button type="button">Open in settings</button></Link>
        </div>
      </section>

      <section className="marketing-section pricing-preview">
        <h2>Plans for individuals and businesses</h2>
        <p className="lead muted">Free → Pro → Max for solo builders. Team → Enterprise for orgs. Prices and feature matrix load from the billing API.</p>
        <Link to="/pricing"><button className="primary" type="button">See full pricing</button></Link>
      </section>

      <section className="marketing-section">
        <h2>Security without theater</h2>
        <p className="muted">httpOnly sessions, CSRF, sandbox fail-closed, encrypted GitHub tokens, credit ledger integrity. We do not claim SOC 2 or signed installers until verified.</p>
        <Link to="/security">Security details →</Link>
      </section>
    </>
  );
}
