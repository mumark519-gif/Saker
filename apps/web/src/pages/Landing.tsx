import { Link } from "react-router-dom";
import { BRAND } from "../brand";

// The hero shows the one thing Falcon Build does that others don't: it does
// not call a change done until an independent test run proves it.
export default function Landing() {
  return (
    <>
      <section className="fb-hero">
        <div className="fb-hero-copy">
          <h1>Code changes that come with proof.</h1>
          <p className="fb-lead">
            {BRAND.name} is a coding agent and IDE that runs your tests itself before it says “done.”
            If the check fails, it fixes the code, not the test.
          </p>
          <div className="cta-row">
            <Link to="/signup"><button className="primary" type="button">Start building free</button></Link>
            <Link to="/download"><button type="button">Download the desktop IDE</button></Link>
          </div>
        </div>
        <figure className="fb-run" aria-label="Example agent run">
          <figcaption>fix: session expires too early</figcaption>
          <ol>
            <li data-state="done"><span>Read</span>auth/session.py, tests/test_session.py</li>
            <li data-state="done"><span>Edit</span>auth/session.py <em>+6 −2</em></li>
            <li data-state="fail"><span>Check</span>python -m pytest -q <em>1 failed</em></li>
            <li data-state="done"><span>Repair</span>handle timezone-aware expiry</li>
            <li data-state="pass"><span>Check</span>python -m pytest -q <em>42 passed</em></li>
          </ol>
          <div className="fb-receipt">
            <strong>Proven</strong>
            <span>Independent final run, exit code 0. Source unchanged during the check.</span>
          </div>
        </figure>
      </section>

      <section className="marketing-section">
        <h2>Web Agents. Desktop IDE.</h2>
        <p className="lead muted">
          Queue long-running agents from the browser. Install the desktop IDE for local folders, Monaco, the terminal,
          and the same agent beside your editor.
        </p>
        <div className="feature-strip">
          <div>
            <h3>Web — Agents</h3>
            <p>Plan, run, and review cloud tasks that keep going after you close the tab.</p>
          </div>
          <div>
            <h3>Desktop — IDE</h3>
            <p>Open a folder or repo, edit in Monaco, run the terminal, and hand work to the agent.</p>
          </div>
          <div>
            <h3>Proof of done</h3>
            <p>Every change that touches code is checked by an independent test run before it counts as finished.</p>
          </div>
        </div>
      </section>

      <section className="marketing-section fb-sibling">
        <h2>Not writing code?</h2>
        <p className="lead muted">
          {BRAND.sibling} handles research, documents, bookings and other work, with the same proof on every task.
        </p>
        <a href={BRAND.siblingUrl}><button type="button">Open {BRAND.sibling}</button></a>
      </section>

      <section className="marketing-section">
        <h2>Plans for individuals and teams</h2>
        <p className="lead muted">Free, Pro and Max for solo builders. Team and Enterprise for organizations.</p>
        <Link to="/pricing"><button className="primary" type="button">See pricing</button></Link>
      </section>
    </>
  );
}
