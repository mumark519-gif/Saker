import { useEffect, useRef, useState } from "react";
import { Check, ChevronsUpDown, CreditCard, ExternalLink, LifeBuoy, LogOut, Monitor, Moon, Plug, Settings, Sun } from "lucide-react";
import { logout } from "../lib/api";
import { BRAND } from "./brand";
import UsageMeter, { useUsage } from "./UsageMeter";
import type { Account } from "./api";

export type ThemePref = "light" | "dark" | "system";

export default function AccountMenu({ account, fallbackName, theme, onTheme, onSignOut }: {
  account: Account | null; fallbackName: string; theme: ThemePref; onTheme: (t: ThemePref) => void; onSignOut: () => void;
}) {
  const [open, setOpen] = useState(false);
  const usage = useUsage(open);
  const root = useRef<HTMLDivElement>(null);
  const name = account?.username ?? fallbackName;

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    root.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  const go = (hash: string) => { setOpen(false); window.location.hash = hash; };
  const themes: { id: ThemePref; label: string; icon: JSX.Element }[] = [
    { id: "light", label: "Light", icon: <Sun size={14} /> },
    { id: "dark", label: "Dark", icon: <Moon size={14} /> },
    { id: "system", label: "System", icon: <Monitor size={14} /> },
  ];

  return (
    <div className="fw-account" ref={root}>
      {open && (
        <div className="fw-menu-pop" role="menu" aria-label="Account">
          <div className="fw-menu-head">
            <span className="fw-avatar fw-avatar-lg" aria-hidden>{name.slice(0, 1).toUpperCase()}</span>
            <span>
              <strong>{name}</strong>
              <span>{account?.email ?? "Signed in"}</span>
            </span>
            {account && <em className="fw-plan-chip">{account.plan === "free" ? "Free" : account.plan[0].toUpperCase() + account.plan.slice(1)}</em>}
          </div>
          {usage && account?.plan !== "free" && (
            <button role="menuitem" className="fw-menu-usage" onClick={() => go("#/settings/billing")}><UsageMeter usage={usage} compact /></button>
          )}
          <button role="menuitem" onClick={() => go("#/settings/general")}><Settings size={15} />Settings</button>
          <button role="menuitem" onClick={() => go("#/settings/billing")}><CreditCard size={15} />Plan and billing</button>
          <button role="menuitem" onClick={() => go("#/connections")}><Plug size={15} />Connections</button>
          <div className="fw-menu-sep" />
          <div className="fw-menu-theme" role="group" aria-label="Theme">
            {themes.map(t => (
              <button key={t.id} role="menuitemradio" aria-checked={theme === t.id} onClick={() => onTheme(t.id)} title={`${t.label} theme`}>
                {t.icon}<span>{t.label}</span>
              </button>
            ))}
          </div>
          <div className="fw-menu-sep" />
          <a role="menuitem" href={BRAND.codeUrl}><span className="fw-menu-code">{"</>"}</span>Open {BRAND.codeName}<ExternalLink size={13} className="fw-menu-trail" /></a>
          <a role="menuitem" href={`${BRAND.siteUrl}/documentation`} target="_blank" rel="noreferrer"><LifeBuoy size={15} />Help and docs<ExternalLink size={13} className="fw-menu-trail" /></a>
          <div className="fw-menu-sep" />
          <button role="menuitem" onClick={() => { logout(); onSignOut(); }}><LogOut size={15} />Sign out</button>
        </div>
      )}
      <button type="button" className="fw-user" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen(v => !v)}>
        <span className="fw-avatar" aria-hidden>{name.slice(0, 1).toUpperCase()}</span>
        <span className="fw-user-text">
          <strong>{name}</strong>
          <span>{account ? (account.plan === "free" ? "Free plan" : `${account.plan[0].toUpperCase()}${account.plan.slice(1)} plan`) : " "}</span>
        </span>
        <ChevronsUpDown size={15} aria-hidden />
      </button>
    </div>
  );
}

export function ThemeCheck({ on }: { on: boolean }) { return on ? <Check size={14} /> : null; }
