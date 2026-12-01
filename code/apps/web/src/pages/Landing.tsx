import { Link } from "react-router-dom";
import { BRAND } from "../brand";

// Saker home: one AI, three ways to use it. The switcher in the hero is the
// same control people use in both apps, so the site teaches the product.
export default function Landing() {
  return (
    <>
      <section className="sk-hero">
        <h1>Hand it to {BRAND.ai}.<br />Get it back done, with proof.</h1>
        <p className="fb-lead">
          {BRAND.ai} does real tasks and real code changes, then checks its own work before it tells you it's finished.
          Let it work for you, cowork with it step by step, or switch to code.
        </p>
        <div className="sk-modes" role="list" aria-label={`Ways to use ${BRAND.ai}`}>
          <a role="listitem" href={`${BRAND.workUrl}/#/?mode=autonomous`} className="sk-mode">
            <strong>Work</strong>
            <span>Describe the outcome. {BRAND.ai} plans it, does it, and only stops for decisions that need you.</span>
          </a>
          <a role="listitem" href={`${BRAND.workUrl}/#/?mode=together`} className="sk-mode">
            <strong>Cowork</strong>
            <span>See each step before it runs. Approve it, steer it, or take over, even halfway through.</span>
          </a>
          <Link role="listitem" to="/code" className="sk-mode">
            <strong>Code</strong>
            <span>Agents and an IDE that run your tests before calling a change done.</span>
          </Link>
        </div>
        <div className="cta-row">
          <Link to="/signup"><button className="primary" type="button">Get started free</button></Link>
          <Link to="/pricing"><button type="button">See pricing</button></Link>
        </div>
      </section>

      <section className="sk-products">
        <article className="sk-product">
          <h2>{BRAND.workName}</h2>
          <p>Research, reports, documents, bookings and routine work, done in a few clicks.</p>
          <figure className="sk-receipt" aria-label="Example proof receipt">
            <figcaption>Compare three CRM tools for a 10-person sales team</figcaption>
            <ul>
              <li><span>Gather requirements</span><em>2 evidence</em></li>
              <li><span>Compare pricing and features</span><em>6 evidence</em></li>
              <li><span>Check every claim against sources</span><em>6 evidence</em></li>
              <li><span>Write the report</span><em>1 deliverable</em></li>
            </ul>
            <p className="sk-receipt-foot"><strong>Proven</strong> Every step has evidence and the result passed an independent check.</p>
          </figure>
          <div className="cta-row">
            <a href={BRAND.workUrl}><button className="primary" type="button">Open {BRAND.workName}</button></a>
            <Link to="/work"><button type="button">How it works</button></Link>
          </div>
        </article>
        <article className="sk-product">
          <h2>{BRAND.name}</h2>
          <p>Cloud agents in the browser and a desktop IDE for your local projects.</p>
          <figure className="fb-run" aria-label="Example agent run">
            <figcaption>fix: session expires too early</figcaption>
            <ol>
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
          <div className="cta-row">
            <Link to="/signup"><button className="primary" type="button">Start coding</button></Link>
            <Link to="/code"><button type="button">How it works</button></Link>
          </div>
        </article>
      </section>

      <section className="marketing-section sk-why">
        <h2>Why people trust {BRAND.ai} with real work</h2>
        <div className="feature-strip">
          <div>
            <h3>It proves it's done</h3>
            <p>A task counts as finished only when every step has evidence and the result passes a check {BRAND.ai} didn't write itself.</p>
          </div>
          <div>
            <h3>You stay in control</h3>
            <p>Anything that acts on your accounts or the web waits for your approval, in Work and in Cowork.</p>
          </div>
          <div>
            <h3>One account, every mode</h3>
            <p>Switch between Work, Cowork and Code from the top of either app without signing in again.</p>
          </div>
        </div>
      </section>
    </>
  );
}
