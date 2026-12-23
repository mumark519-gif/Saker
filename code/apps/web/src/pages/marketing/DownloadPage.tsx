import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Apple, Download, Globe, Monitor, Terminal } from "lucide-react";
import { BRAND } from "../../brand";
import { latestRelease, RELEASE_REPOS } from "../../lib/releases";
import { FinalCta } from "./parts";

// Desktop builds are published to GitHub Releases by the desktop release workflow.
// VITE_SAKER_DESKTOP_RELEASES_URL is the releases page, e.g. https://github.com/owner/repo/releases/latest.
// The buttons download the installer straight from the newest release; the page is the fallback.
const env = ((import.meta as { env?: Record<string, string | undefined> }).env ?? {});
const OWN_REPO = (env.VITE_SAKER_DESKTOP_RELEASES_URL || "").match(/github\.com\/([^/]+\/[^/]+)/)?.[1];
const REPOS = OWN_REPO ? [OWN_REPO] : RELEASE_REPOS;
// Installs without a Windows warning and updates by itself, so it comes before the installer files.
const MICROSOFT_STORE = "https://apps.microsoft.com/detail/9P2877MR4C63";

type Asset = { name: string; browser_download_url: string; size: number };
/** `file` is the plain-named download; `pattern` finds the same installer in older releases. */
type Choice = { label: string; file?: string; pattern: RegExp };
type Platform = { os: "Windows" | "macOS" | "Linux"; icon: typeof Monitor; detail: string; choices: Choice[] };

export const PLATFORMS: Platform[] = [
  {
    os: "Windows",
    icon: Monitor,
    detail: "Windows 10 (1809) or later",
    choices: [
      { label: "Download for Windows", file: "Saker-Setup.exe", pattern: /x64-setup\.exe$/i },
      { label: "Windows on ARM", file: "Saker-Setup-arm64.exe", pattern: /arm64-setup\.exe$/i },
      { label: ".msi installer", pattern: /x64.*\.msi$/i },
    ],
  },
  {
    os: "macOS",
    icon: Apple,
    detail: "macOS 13 or later",
    choices: [
      { label: "Apple silicon (M1 and later)", file: "Saker.dmg", pattern: /aarch64\.dmg$/i },
      { label: "Intel Mac", file: "Saker-Intel.dmg", pattern: /x64\.dmg$/i },
    ],
  },
  {
    os: "Linux",
    icon: Terminal,
    detail: "x64 and ARM64. AppImage runs on any distribution",
    choices: [
      { label: "Download AppImage", pattern: /(amd64|x86_64)\.AppImage$/i },
      { label: ".deb (Ubuntu, Debian)", pattern: /amd64\.deb$/i },
      { label: ".rpm (Fedora, RHEL)", pattern: /x86_64\.rpm$/i },
      { label: "ARM64 AppImage", pattern: /(aarch64|arm64)\.AppImage$/i },
    ],
  },
];

/** Picks the installer for a choice from the release's files. */
export function pickAsset(assets: Asset[], pattern: RegExp, file?: string): Asset | undefined {
  return assets.find((asset) => asset.name === file) ?? assets.find((asset) => pattern.test(asset.name));
}

function detectOs(): Platform["os"] | null {
  const ua = typeof navigator === "undefined" ? "" : navigator.userAgent;
  if (/Windows/i.test(ua)) return "Windows";
  if (/Mac OS X|Macintosh/i.test(ua) && !/iPhone|iPad/i.test(ua)) return "macOS";
  if (/Linux/i.test(ua) && !/Android/i.test(ua)) return "Linux";
  return null;
}

function sizeLabel(bytes: number) {
  return bytes >= 1024 * 1024 ? `${Math.round(bytes / (1024 * 1024))} MB` : `${Math.max(1, Math.round(bytes / 1024))} KB`;
}

export default function DownloadPage() {
  const [assets, setAssets] = useState<Asset[] | null>(null);
  const [version, setVersion] = useState("");
  const [page, setPage] = useState(`https://github.com/${REPOS[REPOS.length - 1]}/releases`);
  const yourOs = detectOs();

  useEffect(() => {
    let cancelled = false;
    void latestRelease(REPOS).then((release) => {
      if (cancelled) return;
      setAssets(release?.assets ?? []);
      setVersion((release?.tag_name ?? "").replace(/^v/, ""));
      if (release?.html_url) setPage(release.html_url);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const platforms = yourOs ? [...PLATFORMS].sort((a, b) => Number(b.os === yourOs) - Number(a.os === yourOs)) : PLATFORMS;

  return (
    <div className="mk-page">
      <section className="mk-hero mk-hero-product">
        <div className="mk-hero-copy">
          <h1>Saker for desktop.</h1>
          <p className="mk-lead">
            Saker Editor, with {BRAND.ai} built in: your own folders, a real terminal, Git, and agents that run your tests before they hand a change back.
          </p>
        </div>
      </section>
      <section className="mk-section mk-pricing-section">
        <div className="mk-plans mk-plans-3">
          {platforms.map(({ os, icon: Icon, detail, choices }) => (
            <article key={os} className="mk-plan">
              <span className="mk-icon-tile"><Icon size={20} /></span>
              <h2>{os}</h2>{os === yourOs ? <span className="mk-plan-badge">Your system</span> : null}
              <p className="mk-plan-line">{detail}</p>
              {os === "Windows" ? (
                <a className="mk-btn mk-btn-primary" href={MICROSOFT_STORE} target="_blank" rel="noreferrer">
                  <Download size={16} />Get it from Microsoft Store
                </a>
              ) : null}
              {choices.map((choice, index) => {
                  const asset = assets ? pickAsset(assets, choice.pattern, choice.file) : undefined;
                  const primary = os !== "Windows" && (index === 0 || (os === "macOS" && index === 1));
                  return (
                    <a
                      key={choice.label}
                      className={`mk-btn ${primary ? "mk-btn-primary" : "mk-btn-secondary"}`}
                      href={asset ? asset.browser_download_url : page}
                      {...(asset ? { download: asset.name } : {})}
                    >
                      {primary ? <Download size={16} /> : null}
                      {choice.label}
                      {asset ? <span className="mk-btn-meta"> · {sizeLabel(asset.size)}</span> : null}
                    </a>
                  );
                })}
            </article>
          ))}
        </div>
        <p className="mk-pricing-note">
          {version ? `Version ${version}. ` : ""}
          The installer files aren't code-signed yet. On Windows, get Saker from Microsoft Store to avoid a warning. On a Mac,
          right-click Saker and choose <strong>Open</strong> the first time. <a href={page}>All files and release notes</a>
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
      <FinalCta title="Ship your next change faster." lead="Start free, or bring your own key." />
    </div>
  );
}
