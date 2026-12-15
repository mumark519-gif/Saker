import { Link, useNavigate, useParams } from "react-router-dom";
import { ArrowLeft, Download, Laptop, MessageSquare } from "lucide-react";
import IdeWorkspace from "./IdeWorkspace";
import { isDesktopShell } from "../lib/desktop";

// The IDE is Saker for desktop's: in the app it opens right here. In a browser, this page offers to open the
// project in the desktop app (saker://code/app/ide/<id>), or to download it, and points back to chat and agents,
// which work in the browser.
export default function IdeDesktopGate() {
  const { projectId = "" } = useParams();
  const nav = useNavigate();
  if (isDesktopShell()) return <IdeWorkspace key={projectId} />;
  const link = `saker://code/app/ide/${encodeURIComponent(projectId)}`;
  return (
    <div className="ide-gate">
      <button type="button" className="ide-gate-back" onClick={() => nav(-1)} aria-label="Back"><ArrowLeft size={18} /> Back</button>
      <div className="ide-gate-card">
        <span className="ide-gate-icon" aria-hidden><Laptop size={26} /></span>
        <h1>The editor is in Saker for desktop</h1>
        <p>Open this project in the desktop app to edit files, run the terminal and debug, on Windows, macOS or Linux.
          Chat and background agents keep working here in your browser.</p>
        <div className="ide-gate-actions">
          <a className="sk-btn-go ide-gate-btn" href={link}><Laptop size={15} /> Open in Saker for desktop</a>
          <Link className="sk-btn-quiet ide-gate-btn" to="/download"><Download size={15} /> Download</Link>
        </div>
        <Link className="ide-gate-chat" to={projectId ? `/app/chat?project=${encodeURIComponent(projectId)}` : "/app/chat"}>
          <MessageSquare size={14} /> Work on it in chat instead
        </Link>
      </div>
    </div>
  );
}
