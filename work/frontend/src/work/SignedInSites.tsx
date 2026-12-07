import { useEffect, useState } from "react";
import { Globe, LogOut } from "lucide-react";
import { workApi, type Project } from "./api";
import { BRAND } from "./brand";
import { useConfirm } from "./useConfirm";

// Sites Saker's browser is signed in to for this project, and one button to sign it out of all of them.
export default function SignedInSites({ project }: { project: Project }) {
  const [sites, setSites] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const { confirm, element } = useConfirm();
  useEffect(() => { workApi.signIns(project.id).then(r => setSites(r.sites)).catch(() => setSites([])); }, [project.id]);
  if (sites.length === 0) return null;
  async function signOut() {
    const ok = await confirm(`Sign ${BRAND.ai} out of every site?`, { body: `${BRAND.ai} will need you to sign in again the next time a task in ${project.name} uses one of these sites.`, confirmLabel: "Sign out", danger: true });
    if (!ok) return;
    setBusy(true);
    try { setSites((await workApi.signOutEverywhere(project.id)).sites); } finally { setBusy(false); }
  }
  const shown = sites.filter(s => !/^(accounts|login|auth|id)\./.test(s));
  return (
    <section className="sk-signins" aria-label="Signed-in sites">
      <Globe size={16} aria-hidden />
      <p><strong>{BRAND.ai}'s browser is signed in to</strong> {(shown.length ? shown : sites).slice(0, 6).join(", ")}{sites.length > 6 ? ` and ${sites.length - 6} more` : ""}.</p>
      <button type="button" className="fw-btn fw-btn-quiet fw-btn-small" disabled={busy} onClick={() => void signOut()}><LogOut size={14} aria-hidden />Sign out of all</button>
      {element}
    </section>
  );
}
