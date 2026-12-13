import { useEffect, useState } from "react";
import { Globe, LogOut, X } from "lucide-react";
import { workApi, type Project } from "./api";
import { BRAND } from "./brand";
import LiveBrowser from "./LiveBrowser";
import { useConfirm } from "./useConfirm";

// Cookies come from ads, analytics and CDNs too; those aren't sites anyone signed in to.
const NOT_SITES = /(^|\.)(3lift|adform|adsrvr|adnxs|doubleclick|googlesyndication|google-analytics|googletagmanager|googleadservices|optimizely|criteo|taboola|outbrain|scorecardresearch|quantserve|rubiconproject|pubmatic|openx|casalemedia|bidswitch|amazon-adsystem|facebook\.net|hotjar|segment|mixpanel|demdex|everesttech|krxd|rlcdn|agkn|tapad|bluekai|exelator|moatads|chartbeat|newrelic|nr-data|sentry|cloudfront|akamaihd|fastly|cdn|yieldmo|sharethrough|teads|smartadserver|lijit|sonobi|indexww|media\.net|zemanta|tiqcdn|cookielaw|onetrust|trustarc|consensu)(\.|$)/i;
const TWO_PART = /\.(co|com|org|net|ac|gov|edu)\.[a-z]{2}$/i;

/** "a1.api.bbc.com" → "bbc.com"; ads and analytics are left out. */
export function siteNames(domains: string[]) {
  const out: string[] = [];
  for (const raw of domains) {
    const host = raw.replace(/^\./, "").toLowerCase();
    if (!host || NOT_SITES.test(host)) continue;
    const parts = host.split(".");
    const site = parts.slice(TWO_PART.test(host) ? -3 : -2).join(".");
    if (!out.includes(site)) out.push(site);
  }
  return out;
}

// Saker's browser for this project: sign in to sites yourself so Saker can use them, see where it's signed in, sign it out.
export default function SignedInSites({ project }: { project: Project }) {
  const [sites, setSites] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [open, setOpen] = useState(false);
  const { confirm, element } = useConfirm();
  const load = () => workApi.signIns(project.id).then(r => setSites(r.sites)).catch(() => setSites([]));
  useEffect(() => { void load(); }, [project.id]);
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape" && !(e.target as HTMLElement)?.closest?.(".sk-live-view")) close(); };
    window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [open]);
  function close() { setOpen(false); void load(); }

  async function signOut() {
    const ok = await confirm(`Sign ${BRAND.ai} out of every site?`, { body: `${BRAND.ai} will need you to sign in again the next time a task in ${project.name} uses one of these sites.`, confirmLabel: "Sign out", danger: true });
    if (!ok) return;
    setBusy(true);
    try { setSites((await workApi.signOutEverywhere(project.id)).sites); } finally { setBusy(false); }
  }
  const shown = siteNames(sites);
  return (
    <section className="sk-signins" aria-label={`${BRAND.ai}'s browser`}>
      <Globe size={16} aria-hidden />
      <p>{shown.length
        ? <><strong>{BRAND.ai}'s browser is signed in to</strong> {shown.slice(0, 5).join(", ")}{shown.length > 5 ? ` and ${shown.length - 5} more` : ""}.</>
        : <><strong>{BRAND.ai}'s browser</strong> Sign in to the sites you want {BRAND.ai} to use for {project.name}.</>}</p>
      <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" onClick={() => setOpen(true)}><Globe size={14} aria-hidden />Open the browser</button>
      {sites.length > 0 && <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" disabled={busy} onClick={() => void signOut()}><LogOut size={14} aria-hidden />Sign out of all</button>}
      {open && (
        <div className="sk-live-modal" role="dialog" aria-modal="true" aria-label={`${BRAND.ai}'s browser for ${project.name}`}>
          <div className="sk-live-modal-card">
            <header>
              <div>
                <h2>{BRAND.ai}'s browser</h2>
                <p>Sign in to the sites {BRAND.ai} should use for {project.name}. Passwords go straight to the site; {BRAND.ai} never sees them, and only the sign-in is kept.</p>
              </div>
              <button type="button" className="sk-icon-btn" onClick={close} aria-label="Close"><X size={17} /></button>
            </header>
            <LiveBrowser drive={cmd => workApi.driveProjectBrowser(project.id, cmd)} stream={`/work/projects/${project.id}/browser/live`} autoFocus />
            <footer><button type="button" className="fw-btn fw-btn-primary" onClick={close}>Done</button></footer>
          </div>
        </div>
      )}
      {element}
    </section>
  );
}
