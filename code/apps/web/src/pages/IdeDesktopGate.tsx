import { Link, useParams } from "react-router-dom";
import { Check, Laptop } from "lucide-react";
import IdeWorkspace from "./IdeWorkspace";
import { isDesktopShell } from "../lib/desktop";

export default function IdeDesktopGate() {
  const { projectId = "" } = useParams();
  if (isDesktopShell()) {
    return <IdeWorkspace key={projectId} />;
  }

  return (
    <div className="ide-gate">
      <div className="ide-gate-card">
        <span className="ide-gate-icon"><Laptop size={22} aria-hidden /></span>
        <h1>The IDE runs in the desktop app.</h1>
        <p className="muted">
          It needs your local folders, a real terminal and Git, which browsers can't reach safely. Everything else works right here.
        </p>
        <ul className="ide-gate-list">
          <li><Check size={15} aria-hidden />Background agents on this project</li>
          <li><Check size={15} aria-hidden />Chat with your code and plan changes</li>
          <li><Check size={15} aria-hidden />Skills, rules and MCP servers</li>
        </ul>
        <div className="cta-row">
          <Link to={`/app/agents/${projectId}`} className="ide-gate-primary">Open agents for this project</Link>
          <Link to="/download" className="ide-gate-secondary">Get the desktop app</Link>
        </div>
      </div>
    </div>
  );
}
