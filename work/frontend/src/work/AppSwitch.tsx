import { useState } from "react";
import { handoffToCode } from "../lib/api";
import { BRAND } from "./brand";

// Claude-style app switch: Saker (everyday work) and Saker Code.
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
    <nav className="fw-apps" aria-label="Saker apps">
      <a href="#/" className="fw-apps-item" aria-current="page">
        <SakerMark size={18} />
        <span>{BRAND.ai}</span>
      </a>
      <a href={BRAND.codeUrl} className="fw-apps-item" title={`Open ${BRAND.codeName}`} onClick={(e) => void openCode(e)} aria-busy={opening}>
        <span>Code</span>
      </a>
    </nav>
  );
}

export function SakerMark({ size = 22 }: { size?: number }) {
  // A stooping falcon reduced to three strokes: wings, body, and the cere.
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" aria-hidden className="fw-mark">
      <path d="M2 7c4 0 7 1.5 10 5 3-3.5 6-5 10-5-3 2.5-5 5.5-6.5 9.5L12 22l-3.5-5.5C7 12.5 5 9.5 2 7z" fill="currentColor" />
      <circle cx="12" cy="11.2" r="1.4" className="fw-mark-cere" />
    </svg>
  );
}
