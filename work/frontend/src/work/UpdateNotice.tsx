import { useEffect, useState } from "react";
import { RefreshCw, X } from "lucide-react";

declare const __SAKER_BUILD__: string;

/** When a newer Saker has been released while this tab was open, offer a reload (checked on focus and every 10 minutes). */
export default function UpdateNotice() {
  const [ready, setReady] = useState(false);
  const [hidden, setHidden] = useState(false);
  useEffect(() => {
    if (typeof __SAKER_BUILD__ === "undefined" || window.location.port === "5173") return; // not in local dev
    let last = 0;
    const check = async () => {
      if (Date.now() - last < 60_000) return;
      last = Date.now();
      try {
        const r = await fetch(`/version.json?t=${Date.now()}`, { cache: "no-store" });
        if (!r.ok) return;
        const { build } = await r.json();
        if (build && build !== __SAKER_BUILD__) setReady(true);
      } catch { /* offline: try again later */ }
    };
    const timer = window.setInterval(check, 10 * 60_000);
    const onFocus = () => { if (document.visibilityState === "visible") void check(); };
    document.addEventListener("visibilitychange", onFocus);
    window.addEventListener("focus", onFocus);
    return () => { window.clearInterval(timer); document.removeEventListener("visibilitychange", onFocus); window.removeEventListener("focus", onFocus); };
  }, []);
  if (!ready || hidden) return null;
  return (
    <div className="sk-update" role="status">
      <span>A new version of Saker is ready.</span>
      <button type="button" className="fw-btn fw-btn-primary" onClick={() => window.location.reload()}><RefreshCw size={14} />Reload</button>
      <button type="button" className="sk-icon-btn" aria-label="Not now" onClick={() => setHidden(true)}><X size={15} /></button>
    </div>
  );
}
