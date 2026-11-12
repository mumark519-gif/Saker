import { Link } from "react-router-dom";

export default function Landing() {
  return (
    <>
      <section className="hero">
        <div>
          <div className="brand" style={{ fontSize: "1.4rem", marginBottom: "1rem" }}>
            Kernel <span>AI</span>
          </div>
          <h1>Ship software with an autonomous agent and a real IDE.</h1>
          <p>
            Two coding experiences. One shared engine. Kernel Agent delegates multi-file work.
            Kernel IDE gives you Monaco, terminal, Git, and the same agent in the sidebar.
          </p>
          <div className="cta-row">
            <Link to="/signup"><button className="primary">Start building</button></Link>
            <Link to="/docs"><button>Read the docs</button></Link>
          </div>
        </div>
        <div className="hero-visual">
          <div className="muted">kernel agent · shared engine</div>
          <pre style={{ whiteSpace: "pre-wrap", marginTop: "1rem" }}>{`> plan: inspect → edit → test
> tool read_file src/main.py
> tool write_file src/main.py
> tool run_terminal pytest
> status: completed (verified ops only)`}</pre>
        </div>
      </section>
      <section className="card-grid">
        <div className="card">
          <h3>Kernel Agent</h3>
          <p className="muted">Full-screen autonomous workspace for substantial coding tasks with plans, approvals, and execution logs.</p>
        </div>
        <div className="card">
          <h3>Kernel IDE</h3>
          <p className="muted">Professional editor with file tree, tabs, search, terminal, source control, and an integrated agent sidebar.</p>
        </div>
        <div className="card">
          <h3>Shared engine</h3>
          <p className="muted">One runtime for tools, sandbox, models, usage, and permissions — not two disconnected chatbots.</p>
        </div>
      </section>
    </>
  );
}
