import { useEffect, useState } from "react";
import { ExternalLink, Globe, Power, RotateCw, SquareTerminal } from "lucide-react";
import TerminalPanel from "../ide/TerminalPanel";
import { api, type CloudStatus } from "../lib/api";

type Tab = "terminal" | "browser";

// The project's cloud computer: a real terminal, and a browser on the app the agent runs.
export default function CloudPanel({ projectId }: { projectId: string }) {
  const [tab, setTab] = useState<Tab>("terminal");
  const [status, setStatus] = useState<CloudStatus | null>(null);
  const [port, setPort] = useState("3000");
  const [url, setUrl] = useState<string | null>(null);
  const [frameKey, setFrameKey] = useState(0);
  const [note, setNote] = useState("");

  useEffect(() => {
    let live = true;
    setUrl(null); setNote("");
    api.projectCloud(projectId).then(s => live && setStatus(s)).catch(() => live && setStatus(null));
    return () => { live = false; };
  }, [projectId]);

  async function openPreview() {
    const n = Number(port);
    if (!Number.isInteger(n) || n < 1 || n > 65535) { setNote("Enter a port number, like 3000."); return; }
    setNote("");
    try { setUrl((await api.cloudPreview(projectId, n)).url); setFrameKey(k => k + 1); }
    catch (e) { setNote(e instanceof Error ? e.message : "Couldn't open the preview."); }
  }

  if (status && !status.enabled) {
    return (
      <aside className="cloud-panel" aria-label="Cloud computer">
        <div className="cloud-off">
          <SquareTerminal size={20} aria-hidden />
          <p><strong>The cloud computer isn't switched on yet.</strong></p>
          <p className="muted">When it is, each project gets its own machine for commands, tests and live previews.</p>
        </div>
      </aside>
    );
  }

  return (
    <aside className="cloud-panel" aria-label="Cloud computer">
      <nav className="cloud-tabs" role="tablist" aria-label="Cloud computer">
        <button role="tab" aria-selected={tab === "terminal"} onClick={() => setTab("terminal")}><SquareTerminal size={14} aria-hidden />Terminal</button>
        <button role="tab" aria-selected={tab === "browser"} onClick={() => setTab("browser")}><Globe size={14} aria-hidden />Browser</button>
        <span className="cloud-state" title={status?.running ? "Running. It shuts down by itself when idle." : "Starts when you run something."}>
          <i data-on={status?.running || undefined} />{status?.running ? "Running" : "Asleep"}
        </span>
        {status?.running && (
          <button className="cloud-icon" title="Shut down now" aria-label="Shut down the cloud computer"
                  onClick={() => void api.cloudStop(projectId).then(() => { setUrl(null); setStatus(s => s && { ...s, running: false }); })}>
            <Power size={14} />
          </button>
        )}
      </nav>
      <div className="cloud-body" hidden={tab !== "terminal"}>
        <TerminalPanel projectId={projectId} active={tab === "terminal"} />
      </div>
      <div className="cloud-body cloud-browser" hidden={tab !== "browser"}>
        <form className="cloud-address" onSubmit={e => { e.preventDefault(); void openPreview(); }}>
          <span className="muted">Port</span>
          <input value={port} onChange={e => setPort(e.target.value.replace(/[^0-9]/g, "").slice(0, 5))} inputMode="numeric" aria-label="Port" />
          <button type="submit">Open</button>
          {url && <>
            <span className="cloud-url" title={url}>{url.replace(/^https:\/\//, "")}</span>
            <button type="button" className="cloud-icon" title="Reload" aria-label="Reload" onClick={() => setFrameKey(k => k + 1)}><RotateCw size={14} /></button>
            <a className="cloud-icon" href={url} target="_blank" rel="noopener noreferrer" title="Open in a new tab" aria-label="Open in a new tab"><ExternalLink size={14} /></a>
          </>}
        </form>
        {note && <p className="cloud-note">{note}</p>}
        {url
          ? <iframe key={frameKey} src={url} title="Live preview" className="cloud-frame" sandbox="allow-scripts allow-same-origin allow-forms allow-popups" />
          : <div className="cloud-off"><Globe size={20} aria-hidden /><p className="muted">Start your app in the terminal, or ask the agent to, then open its port here.</p></div>}
      </div>
    </aside>
  );
}
