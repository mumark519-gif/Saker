import { Link } from "react-router-dom";

const RELEASES: {
  os: string;
  arch: string;
  status: "ready" | "pending";
  minOs: string;
  note: string;
  href?: string;
  sha256?: string;
  version?: string;
}[] = [
  {
    os: "Windows",
    arch: "x64 (NSIS / MSI)",
    status: "pending",
    minOs: "Windows 10 1809+",
    note: "Tauri 2 scaffold is in apps/desktop. Publish only after `tauri build` + checksum verification. Requires Rust + WebView2.",
  },
  {
    os: "Windows",
    arch: "ARM64",
    status: "pending",
    minOs: "Windows 11 ARM",
    note: "Not packaged yet.",
  },
  {
    os: "macOS",
    arch: "Apple Silicon",
    status: "pending",
    minOs: "macOS 13+",
    note: "CI runner + notarization not configured. No fake .dmg links.",
  },
  {
    os: "macOS",
    arch: "Intel",
    status: "pending",
    minOs: "macOS 13+",
    note: "CI runner not configured.",
  },
  {
    os: "Linux",
    arch: "x64 (.deb / AppImage / RPM)",
    status: "pending",
    minOs: "glibc 2.31+",
    note: "Release automation pending.",
  },
];

export default function DownloadPage() {
  return (
    <div className="page marketing-page">
      <h1>Download Kernel AI</h1>
      <p className="lead muted">
        Desktop apps reuse the shared web UI with Tauri native adapters (local folders, dialogs, notifications).
        Like Cursor / Codex desktop distributions, we only expose installs that exist — version, arch, checksum, and notes included.
      </p>
      <div className="banner-warn">
        No installer is marked ready on this machine yet (`rustc` missing). Buttons stay disabled until artifacts are verified.
      </div>
      <div className="plan-grid">
        {RELEASES.map((r) => (
          <div key={`${r.os}-${r.arch}`} className="plan-card">
            <h3>{r.os}</h3>
            <p className="muted">{r.arch}</p>
            <p className="muted">Min OS: {r.minOs}</p>
            <span className="status-pill">{r.status}</span>
            {r.version && <p>Version {r.version}</p>}
            {r.sha256 && <p className="muted">SHA-256: {r.sha256}</p>}
            <p className="muted">{r.note}</p>
            {r.status === "ready" && r.href ? (
              <a href={r.href}><button className="primary" type="button">Download</button></a>
            ) : (
              <button type="button" disabled>Installer pending verification</button>
            )}
          </div>
        ))}
      </div>
      <h2>Also available in the browser</h2>
      <p className="muted">Kernel Agent and Kernel IDE run at <Link to="/signup">kernel web</Link> with the same account, credits, and cloud workers.</p>
      <h2>Release policy</h2>
      <ul className="muted">
        <li>Checksums published with every artifact</li>
        <li>Code signing / notarization claimed only after certificates are configured</li>
        <li>Auto-update endpoints documented when wired</li>
      </ul>
    </div>
  );
}