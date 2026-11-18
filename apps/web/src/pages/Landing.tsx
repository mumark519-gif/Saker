import { Link } from "react-router-dom";

export default function Landing() {
  return (
    <>
      <section className="hero brand-hero">
        <div className="brand-hero-copy">
          <h1 className="brand-hero-name">Kernel</h1>
          <p className="hero-lead">
            Autonomous Agents on the web. Full Agent + IDE + projects on desktop — the Cursor-shaped product split,
            as one Kernel platform.
          </p>
          <div className="cta-row">
            <Link to="/signup">
              <button className="primary" type="button">
                Start free
              </button>
            </Link>
            <Link to="/download">
              <button type="button">Download desktop</button>
            </Link>
          </div>
        </div>
        <div className="brand-hero-visual" aria-hidden>
          <div className="brand-hero-chrome">
            <span>Agents Window</span>
            <span className="muted">web · cloud workers</span>
          </div>
          <pre>{`> harden auth + credits ledger
  plan → edit → verify
  ✓ cloud task leased
  … continues if browser closes`}</pre>
        </div>
      </section>

      <section className="marketing-section">
        <h2>Web Agents. Desktop IDE.</h2>
        <p className="lead muted">
          Use the browser for long-running cloud agents. Install desktop for Agents Window plus the full IDE —
          project/repo picker, terminal, and local workspace tools.
        </p>
        <div className="feature-strip">
          <div>
            <h3>Web — Agents</h3>
            <p>Chat, plan, and queue cloud tasks that keep running after you leave. Models, customize, automations.</p>
          </div>
          <div>
            <h3>Desktop — IDE</h3>
            <p>Open a project or repo, edit in Monaco, terminal panel, and the same agent beside the editor.</p>
          </div>
          <div>
            <h3>Same engine</h3>
            <p>Tools, sandbox, models, and usage are shared — not a weaker sidebar bot on either surface.</p>
          </div>
        </div>
      </section>

      <section className="marketing-section">
        <h2>Plans for individuals and teams</h2>
        <p className="lead muted">Free → Pro → Max for solo builders. Team → Enterprise for orgs.</p>
        <Link to="/pricing">
          <button className="primary" type="button">
            See pricing
          </button>
        </Link>
      </section>
    </>
  );
}
