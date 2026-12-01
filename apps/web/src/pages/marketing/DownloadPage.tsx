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
    status: "ready",
    minOs: "Windows 10 1809+",
    note: "Unsigned local x64 build. Verify checksum before installation. Code signing/notarization remains required for commercial trust.",
    href: "/downloads/Kernel-AI-0.1.0-x64-setup.exe",
    sha256: "5B8BABD5770BE32F4F622D1A58E3FE27714797343F73BB598B7379C2C0BD893B",
    version: "0.1.0",
  },
  {
    os: "Windows",
    arch: "x64 (MSI)",
    status: "ready",
    minOs: "Windows 10 1809+",
    note: "Unsigned local x64 MSI build. Verify the checksum before installation.",
    href: "/downloads/Kernel-AI-0.1.0-x64.msi",
    sha256: "437E12A43622975C2A5BCB238A7519A97C60866D47CB38B695996B575A6A6174",
    version: "0.1.0",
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
      <h1>Download Falcon Build</h1>
      <p className="lead muted">
        Desktop apps provide the full Falcon Build IDE with local folders, Monaco, terminal/PTY, Git, and native project workflows.
        The web app provides Agents, projects, cloud tasks, models, and customization. We only expose installers that exist.
      </p>
      <div className="banner-warn">
        Windows x64 unsigned artifacts are published with SHA-256 checksums. macOS/Linux and signed release artifacts remain pending.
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
      <p className="muted">Falcon Build Agent and Falcon Build IDE run at <Link to="/signup">the web app</Link> with the same account, credits, and cloud workers.</p>
      <h2>Release policy</h2>
      <ul className="muted">
        <li>Checksums published with every artifact</li>
        <li>Code signing / notarization claimed only after certificates are configured</li>
        <li>Auto-update endpoints documented when wired</li>
      </ul>
    </div>
  );
}