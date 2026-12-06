import { useState } from "react";
import { handoffToCode } from "../lib/api";
import { BRAND } from "./brand";
import { SakerMark } from "../components/SakerMark";
export { SakerMark };

// The top of the sidebar: the Saker name, and one switch between Saker and Saker Code.
export default function AppSwitch() {
  const [opening, setOpening] = useState(false);
  // Open Saker Code already signed in. If that isn't set up, the plain link still works.
  const openCode = async (e: React.MouseEvent<HTMLAnchorElement>) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
    e.preventDefault();
    setOpening(true);
    try {
      window.location.assign(await handoffToCode("/app"));
    } catch {
      window.location.assign(BRAND.codeUrl);
    }
  };
  return (
    <div className="sk-brand">
      <a href="#/" className="sk-brand-name" aria-label={`${BRAND.ai} home`}>
        <SakerMark size={22} /><span>{BRAND.ai}</span>
      </a>
      <nav className="sk-switch-apps" aria-label="Saker apps">
        <a href="#/" aria-current="page">{BRAND.ai}</a>
        <a href={BRAND.codeUrl} onClick={(e) => void openCode(e)} aria-busy={opening}>Code</a>
      </nav>
    </div>
  );
}
