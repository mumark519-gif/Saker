import { Link, useParams } from "react-router-dom";
import IdeWorkspace from "./IdeWorkspace";
import { isDesktopShell } from "../lib/desktop";

/**
 * Product split (Cursor-like): Agents on web, IDE on desktop.
 * Browser preview only with explicit ?webide=1 — never auto-open IDE on web.
 */
export default function IdeDesktopGate() {
  const { projectId = "" } = useParams();
  const desktop = isDesktopShell();
  const forceWebIde =
    typeof window !== "undefined" && new URLSearchParams(window.location.search).get("webide") === "1";

  if (desktop || forceWebIde) {
    return <IdeWorkspace />;
  }

  return (
    <div className="ide-gate">
      <div className="ide-gate-card">
        <p className="eyebrow">Kernel IDE</p>
        <h1>Desktop app</h1>
        <p className="muted">
          Like Cursor: the web app is Agents. Kernel IDE — editor, terminal, local files — runs in the desktop shell.
        </p>
        <div className="cta-row">
          <Link to="/download">
            <button className="primary" type="button">
              Download desktop
            </button>
          </Link>
          <Link to={`/app/agents/${projectId}`}>
            <button type="button">Open Agents</button>
          </Link>
          <Link to={`/app/ide/${projectId}?webide=1`}>
            <button type="button" className="ghost">
              Browser preview
            </button>
          </Link>
        </div>
      </div>
    </div>
  );
}
