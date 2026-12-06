import { openWork } from "../lib/sharedSignIn";
import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Bot, ChevronsUpDown, CreditCard, Download, ExternalLink, FolderGit2, Gauge, LifeBuoy, LogOut, Monitor, Moon, PanelLeft, Settings, Sun,
} from "lucide-react";
import { BRAND } from "../brand";
import { useAuth } from "../lib/auth";
import { useTheme, type ThemePref } from "../lib/theme";
import { SakerMark } from "./AppSwitch";

type Props = {
  collapsed: boolean;
  desktop: boolean;
  usedPct: number | null;
  onToggleRail: () => void;
  onOpenIde: () => void;
};

const plan = (p?: string | null) => (p ? p[0].toUpperCase() + p.slice(1) : "Free");

export default function AccountMenu({ collapsed, desktop, usedPct, onToggleRail, onOpenIde }: Props) {
  const { user, logout } = useAuth();
  const { pref, setPref } = useTheme();
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const name = user?.name || user?.email?.split("@")[0] || "Account";

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    root.current?.querySelector<HTMLElement>("[role=menuitem]")?.focus();
    return () => { document.removeEventListener("mousedown", close); document.removeEventListener("keydown", esc); };
  }, [open]);

  const go = (to: string) => { setOpen(false); nav(to); };
  const themes: { id: ThemePref; label: string; icon: JSX.Element }[] = [
    { id: "light", label: "Light", icon: <Sun size={13} /> },
    { id: "dark", label: "Dark", icon: <Moon size={13} /> },
    { id: "system", label: "System", icon: <Monitor size={13} /> },
  ];

  return (
    <div className="acct" ref={root}>
      {open && (
        <div className="acct-pop" role="menu" aria-label="Account">
          <div className="acct-head">
            <span className="acct-avatar acct-avatar-lg" aria-hidden>{name.slice(0, 1).toUpperCase()}</span>
            <span className="acct-id">
              <strong>{name}</strong>
              <span>{user?.email}</span>
            </span>
            <em className="acct-chip">{plan(user?.plan)}</em>
          </div>
          {usedPct != null && (
            <button role="menuitem" className="acct-usage" onClick={() => go("/app/settings/usage")}>
              <span className="acct-usage-row"><Gauge size={14} />Monthly credits used<span className="acct-trail">{usedPct}%</span></span>
              <span className="acct-meter" aria-hidden><i style={{ width: `${usedPct}%` }} /></span>
            </button>
          )}
          <div className="acct-sep" />
          <button role="menuitem" onClick={() => go("/app/settings/general")}><Settings size={14} />Settings</button>
          <button role="menuitem" onClick={() => go("/app/settings/plans")}><CreditCard size={14} />Plans and billing</button>
          <button role="menuitem" onClick={() => go("/app/agents")}><Bot size={14} />Background agents</button>
          {desktop
            ? <button role="menuitem" onClick={() => { setOpen(false); onOpenIde(); }}><FolderGit2 size={14} />Open a project in the IDE</button>
            : BRAND.desktopApp
              ? <button role="menuitem" onClick={() => go("/download")}><Download size={14} />Download the desktop IDE</button>
              : null}
          <div className="acct-sep" />
          <div className="acct-theme" role="group" aria-label="Theme">
            {themes.map((t) => (
              <button key={t.id} type="button" role="menuitemradio" aria-checked={pref === t.id} onClick={() => setPref(t.id)}>
                {t.icon}<span>{t.label}</span>
              </button>
            ))}
          </div>
          <button role="menuitem" onClick={() => { setOpen(false); onToggleRail(); }}><PanelLeft size={14} />{collapsed ? "Expand sidebar" : "Collapse sidebar"}</button>
          <div className="acct-sep" />
          <a role="menuitem" href={BRAND.workUrl} onClick={(e) => { e.preventDefault(); void openWork(); }}><SakerMark size={14} />Open {BRAND.workName}<ExternalLink size={12} className="acct-trail" /></a>
          <button role="menuitem" onClick={() => go("/docs")}><LifeBuoy size={14} />Help and docs</button>
          <div className="acct-sep" />
          <button role="menuitem" onClick={() => void logout()}><LogOut size={14} />Log out</button>
        </div>
      )}
      <button type="button" className="acct-trigger" aria-haspopup="menu" aria-expanded={open} onClick={() => setOpen((v) => !v)}
              title={collapsed ? name : undefined}>
        <span className="acct-avatar" aria-hidden>{name.slice(0, 1).toUpperCase()}</span>
        {!collapsed && (
          <>
            <span className="acct-meta"><strong>{name}</strong><span>{plan(user?.plan)} plan</span></span>
            <ChevronsUpDown size={14} aria-hidden />
          </>
        )}
      </button>
    </div>
  );
}
