import { openWork } from "../lib/sharedSignIn";
import { Link } from "react-router-dom";
import { BRAND } from "../brand";
import { SakerMark } from "./SakerMark";
export { SakerMark };

// Saker | Code: the same app switch as in Saker Work, with Code active here.
// Like moving between Claude and Claude Code: one family, two apps.
export default function AppSwitch({ compact = false }: { compact?: boolean }) {
  if (compact) {
    return (
      <Link className="app-switch-compact" to="/app" title={BRAND.name}>
        <SakerMark size={18} />
      </Link>
    );
  }
  return (
    <nav className="app-switch" aria-label={`${BRAND.ai} apps`}>
      <a href={BRAND.workUrl} className="app-switch-item" title={`Open ${BRAND.workName}`} onClick={(e) => { if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return; e.preventDefault(); void openWork(); }}>
        <SakerMark size={16} />
        <span>{BRAND.ai}</span>
      </a>
      <Link to="/app" className="app-switch-item" aria-current="page">Code</Link>
    </nav>
  );
}

