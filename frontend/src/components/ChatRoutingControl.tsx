import { useEffect, useState } from "react";
import { getProviders } from "../lib/api";

const supported = new Set(["falcon", "openai", "anthropic", "gemini", "kimi", "xai", "openai-compatible"]);

export default function ChatRoutingControl({open, selected, onToggle, onSelect}: {
  open: boolean; selected?: string; onToggle: () => void; onSelect: (provider?: string) => void;
}) {
  const [providers, setProviders] = useState<string[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    if (!open) return;
    let live = true;
    setLoading(true); setError(null); setProviders([]);
    void getProviders().then(value => {
      const payload = value as {providers?: unknown} | null;
      if (!Array.isArray(payload?.providers) || !payload.providers.every(item => typeof item === "string")) {
        throw new Error("Configured providers are unavailable.");
      }
      if (live) setProviders([...new Set(payload.providers.filter(item => supported.has(item)))]);
    }).catch(cause => {if (live) setError(cause instanceof Error ? cause.message : "Could not load configured providers.");})
      .finally(() => {if (live) setLoading(false);});
    return () => {live = false;};
  }, [open, retry]);
  return <div className="module-picker">
    <button className="module-button" aria-label="Model routing" aria-expanded={open} onClick={onToggle}>
      <span>{selected ? `Provider: ${selected}` : "Auto"}</span>
    </button>
    {open && <div className="module-menu mode-menu" role="group" aria-label="Model routing options">
      <div className="menu-caption">ROUTING</div>
      <button className={!selected ? "selected" : ""} aria-pressed={!selected} onClick={() => onSelect(undefined)}>
        <span><strong>Auto</strong><small>Falcon chooses the route and model for your request.</small></span>
      </button>
      <div className="menu-caption">EXPERT PROVIDER OVERRIDE</div>
      {loading && <p role="status">Loading configured providers…</p>}
      {error && <p role="alert">{error} <button onClick={() => setRetry(value => value + 1)}>Retry providers</button></p>}
      {!loading && !error && !providers.length && <p>No configured provider overrides are available. Auto can report runtime availability.</p>}
      {!loading && !error && providers.map(provider => <button key={provider} className={selected === provider ? "selected" : ""}
        aria-pressed={selected === provider} onClick={() => onSelect(provider)}>
        <span><strong>{provider}</strong><small>Use this configured provider; the server selects its model.</small></span>
      </button>)}
    </div>}
  </div>;
}
