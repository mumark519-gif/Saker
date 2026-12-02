import { openWork } from "../lib/sharedSignIn";
import { Link } from "react-router-dom";
import { BRAND } from "../brand";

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

export function SakerMark({ size = 20 }: { size?: number }) {
  // A stooping falcon in three strokes; the dot is the cere.
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden className="saker-mark">
      <path d="M2 7c4 0 7 1.5 10 5 3-3.5 6-5 10-5-3 2.5-5 5.5-6.5 9.5L12 22l-3.5-5.5C7 12.5 5 9.5 2 7z" fill="currentColor" />
      <circle cx="12" cy="11.2" r="1.4" fill="#f0b323" />
    </svg>
  );
}
