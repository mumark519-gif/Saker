import { useOnReturn } from "../lib/onReturn";
import { useState } from "react";
import { handoffToCode } from "../lib/api";
import { BRAND } from "./brand";
import { SakerMark } from "../components/SakerMark";
export { SakerMark };

// Saker | Code: the same switch as in Saker Code, with Saker active here.
export default function AppSwitch({ compact = false }: { compact?: boolean }) {
  const [opening, setOpening] = useState(false);
  useOnReturn(() => setOpening(false));
  // Open Saker Code already signed in. If that isn't set up, the plain link still works.
  const openCode = async (e: React.MouseEvent<HTMLAnchorElement>) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    setOpening(true);
    try { window.location.assign(await handoffToCode("/app")); }
    catch { window.location.assign(BRAND.codeUrl); }
  };
  if (compact) {
    return <a className="app-switch-compact" href="#/" title={BRAND.ai}><SakerMark size={18} /></a>;
  }
  return (
    <nav className="app-switch" aria-label={`${BRAND.ai} apps`}>
      <a href="#/" className="app-switch-item" aria-current="page"><SakerMark size={16} /><span>{BRAND.ai}</span></a>
      <a href={BRAND.codeUrl} className="app-switch-item" onClick={(e) => void openCode(e)} aria-busy={opening}>Code</a>
    </nav>
  );
}
