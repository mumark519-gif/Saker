import { Link } from "react-router-dom";

/** Only list artifacts that exist after a verified build. Until then, show readiness state. */
const RELEASES: {
  os: string;
  arch: string;
  status: "ready" | "pending";
  note: string;
  href?: string;
}[] = [
  { os: "Windows", arch: "x64", status: "pending", note: "Build with `cd apps/desktop && npm run tauri build` when Rust + WebView2 are installed." },
  { os: "Windows", arch: "ARM64", status: "pending", note: "Not packaged yet." },
  { os: "macOS", arch: "Apple Silicon", status: "pending", note: "CI runner not configured." },
  { os: "macOS", arch: "Intel", status: "pending", note: "CI runner not configured." },
  { os: "Linux", arch: "x64 (.deb / AppImage)", status: "pending", note: "CI runner not configured." },
];

export default function DownloadPage() {
  return (
    <div className="page marketing-page">
      <h1>Download Kernel AI</h1>
      <p className="lead muted">
        Desktop apps reuse the shared React UI with Tauri native adapters. Download buttons appear only for verified release artifacts — no fake installers.
      </p>
      <div className="plan-grid">
        {RELEASES.map((r) => (
          <div key={`${r.os}-${r.arch}`} className="plan-card">
            <h3>{r.os}</h3>
            <p className="muted">{r.arch}</p>
            <span className="status-pill">{r.status}</span>
            <p className="muted">{r.note}</p>
            {r.status === "ready" && r.href ? (
              <a href={r.href}><button className="primary" type="button">Download</button></a>
            ) : (
              <button type="button" disabled>Installer pending verification</button>
            )}
          </div>
        ))}
      </div>
      <p className="muted">Prefer the browser? <Link to="/signup">Use Kernel AI Web</Link>.</p>
    </div>
  );
}
