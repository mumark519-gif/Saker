import { Link } from "react-router-dom";
import { Apple, Globe, Monitor, Terminal } from "lucide-react";
import { BRAND } from "../../brand";
import { FinalCta } from "./parts";

// Desktop builds are published by the signed release workflow to GitHub Releases.
// Set VITE_SAKER_DESKTOP_RELEASES_URL to that page once the first signed release is out.
const env = ((import.meta as { env?: Record<string, string | undefined> }).env ?? {});
const RELEASES_URL = env.VITE_SAKER_DESKTOP_RELEASES_URL || "";

const PLATFORMS = [
  { os: "Windows", icon: Monitor, detail: "Windows 10 (1809) or later, x64" },
  { os: "macOS", icon: Apple, detail: "macOS 13 or later, Apple silicon and Intel" },
  { os: "Linux", icon: Terminal, detail: "AppImage, .deb and .rpm, x64" },
];

export default function DownloadPage() {
  return (
    <div className="mk-page">
      <section className="mk-hero mk-hero-product">
        <div className="mk-hero-copy">
          <h1>{BRAND.name} for desktop.</h1>
          <p className="mk-lead">
            The full IDE with {BRAND.ai} built in: your local folders, a terminal, Git, and agents that prove their changes with your tests.
          </p>
        </div>
      </section>
      <section className="mk-section mk-pricing-section">
        <div className="mk-plans mk-plans-3">
          {PLATFORMS.map(({ os, icon: Icon, detail }) => (
            <article key={os} className="mk-plan">
              <span className="mk-icon-tile"><Icon size={20} /></span>
              <h2>{os}</h2>
              <p className="mk-plan-line">{detail}</p>
              {RELEASES_URL ? (
                <a className="mk-btn mk-btn-primary" href={RELEASES_URL}>Download for {os}</a>
              ) : (
                <span className="mk-btn mk-btn-secondary mk-btn-disabled" aria-disabled="true">Coming soon</span>
              )}
            </article>
          ))}
        </div>
        <p className="mk-pricing-note">
          {RELEASES_URL ? "Every release is code-signed and published with SHA-256 checksums." : "Desktop releases are on the way. Until then, chat, background agents and Saker Work run in your browser; the IDE itself is desktop only."}
        </p>
      </section>
      <section className="mk-section mk-split">
        <div className="mk-split-copy">
          <h2>Start in your browser today.</h2>
          <p>Chat, background agents, projects, skills and MCP servers all run in the browser with the same account and plan as the desktop app.</p>
          <div className="mk-cta-row">
            <Link to="/signup" className="mk-btn mk-btn-primary"><Globe size={16} />Open {BRAND.name} in the browser</Link>
          </div>
        </div>
      </section>
      <FinalCta title="Ship changes you can trust." lead="Start free with monthly credits, or bring your own key." />
    </div>
  );
}
