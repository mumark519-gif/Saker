import { Link, useParams } from "react-router-dom";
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
        <p className="eyebrow">Falcon Build IDE</p>
        <h1>Desktop app only</h1>
        <p className="muted">
          Falcon Build IDE runs in the desktop application for local workspaces, native filesystem access, and terminal workflows.
          Autonomous agents remain available in the web app.
        </p>
        <div className="cta-row">
          <Link to="/download">
            <button className="primary" type="button">Download desktop</button>
          </Link>
          <Link to={`/app/agents/${projectId}`}>
            <button type="button">Open Agents</button>
          </Link>
        </div>
      </div>
    </div>
  );
}
