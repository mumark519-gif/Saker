import { useEffect, useMemo, useRef, useState } from "react";
import { CornerDownLeft, Search } from "lucide-react";
import { BRAND } from "./brand";
import { handoffToCode } from "../lib/api";
import { statusLabel, workApi, type Job, type WorkMode } from "./api";
import type { ThemePref } from "./AccountMenu";

type Item = { id: string; label: string; hint?: string; group: string; run: () => void };

// Ctrl/Cmd+K: jump to any task, page or setting, switch mode or theme, without the mouse.
export default function CommandPalette({ open, onClose, onMode, onTheme }: {
  open: boolean; onClose: () => void; onMode: (m: WorkMode) => void; onTheme: (t: ThemePref) => void;
}) {
  const [query, setQuery] = useState("");
  const [jobs, setJobs] = useState<Job[]>([]);
  const [active, setActive] = useState(0);
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (!open) return;
    setQuery(""); setActive(0);
    window.setTimeout(() => input.current?.focus(), 0);
    workApi.jobs().then(setJobs).catch(() => setJobs([]));
  }, [open]);

  const items = useMemo<Item[]>(() => {
    const go = (hash: string) => () => { window.location.hash = hash; };
    const base: Item[] = [
      { id: "new", label: "New task", group: "Go to", run: go("#/") },
      { id: "runs", label: "All tasks", group: "Go to", run: go("#/runs") },
      { id: "proof", label: "Proof", group: "Go to", run: go("#/proof") },
      { id: "projects", label: "Projects", group: "Go to", run: go("#/projects") },
      { id: "automations", label: "Automations", group: "Go to", run: go("#/automations") },
      { id: "artifacts", label: "Library", group: "Go to", run: go("#/artifacts") },
      { id: "scheduled", label: "Scheduled", group: "Go to", run: go("#/scheduled") },
      { id: "customize", label: "Customize", hint: "Connectors, skills, plugins and tool servers", group: "Go to", run: go("#/customize") },
      { id: "settings", label: "Settings", group: "Go to", run: go("#/settings/general") },
      { id: "instructions", label: "Personal instructions", hint: "Settings", group: "Go to", run: go("#/settings/personalization") },
      { id: "security", label: "Security and two-step verification", hint: "Settings", group: "Go to", run: go("#/settings/security") },
      { id: "billing", label: "Plan and billing", hint: "Settings", group: "Go to", run: go("#/settings/billing") },
      { id: "mode-auto", label: "Switch to Auto", hint: BRAND.modes.autonomous.explain.split(".")[0], group: "Actions", run: () => onMode("autonomous") },
      { id: "mode-ask-first", label: "Switch to Ask first", hint: BRAND.modes.together.explain.split(".")[0], group: "Actions", run: () => onMode("together") },
      { id: "theme-light", label: "Use light theme", group: "Actions", run: () => onTheme("light") },
      { id: "theme-dark", label: "Use dark theme", group: "Actions", run: () => onTheme("dark") },
      { id: "theme-system", label: "Match system theme", group: "Actions", run: () => onTheme("system") },
      { id: "code", label: `Switch to ${BRAND.codeName}`, group: "Actions", run: () => { void handoffToCode("/app").then((u) => window.location.assign(u), () => window.location.assign(BRAND.codeUrl)); } },
    ];
    const runs: Item[] = jobs.slice(0, 40).map(j => ({
      id: `run-${j.id}`, label: j.title || j.goal, group: "Tasks",
      hint: j.proof_available ? "Proven" : statusLabel(j.status), run: go(`#/run/${j.id}`),
    }));
    const all = [...base, ...runs];
    const q = query.trim().toLowerCase();
    if (!q) return [...base.slice(0, 7), ...base.slice(10, 12), ...runs.slice(0, 5)];
    return all.filter(i => `${i.label} ${i.hint ?? ""} ${i.group}`.toLowerCase().includes(q)).slice(0, 14);
  }, [jobs, query, onMode, onTheme]);

  useEffect(() => { setActive(0); }, [query]);
  // Escape closes it wherever focus is, and the search box always takes focus when it opens.
  useEffect(() => {
    if (!open) return;
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") { e.preventDefault(); onClose(); } };
    window.addEventListener("keydown", esc);
    const t = window.setTimeout(() => input.current?.focus(), 0);
    return () => { window.removeEventListener("keydown", esc); window.clearTimeout(t); };
  }, [open, onClose]);
  if (!open) return null;

  const choose = (item?: Item) => { if (!item) return; onClose(); item.run(); };
  const onKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setActive(a => Math.min(items.length - 1, a + 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive(a => Math.max(0, a - 1)); }
    else if (e.key === "Enter") { e.preventDefault(); choose(items[active]); }
  };

  let lastGroup = "";
  return (
    <div className="fw-palette-backdrop" onMouseDown={onClose}>
      <div className="fw-palette" role="dialog" aria-modal="true" aria-label="Search and commands" onMouseDown={e => e.stopPropagation()}>
        <div className="fw-palette-search">
          <Search size={16} aria-hidden />
          <input ref={input} value={query} onChange={e => setQuery(e.target.value)} onKeyDown={onKey}
                 placeholder="Search tasks, pages and actions" aria-label="Search tasks, pages and actions"
                 role="combobox" aria-expanded="true" aria-controls="fw-palette-list" aria-activedescendant={items[active] ? `pal-${items[active].id}` : undefined} />
          <kbd>Esc</kbd>
        </div>
        <ul id="fw-palette-list" role="listbox" className="fw-palette-list">
          {items.length === 0 && <li className="fw-palette-empty">Nothing matches “{query}”.</li>}
          {items.map((item, i) => {
            const header = item.group !== lastGroup ? item.group : null;
            lastGroup = item.group;
            return (
              <li key={item.id} role="presentation">
                {header && <span className="fw-palette-group">{header}</span>}
                <button type="button" id={`pal-${item.id}`} role="option" aria-selected={i === active}
                        onMouseEnter={() => setActive(i)} onClick={() => choose(item)}>
                  <span className="fw-palette-label">{item.label}</span>
                  {item.hint && <span className="fw-palette-hint">{item.hint}</span>}
                  {i === active && <CornerDownLeft size={13} aria-hidden className="fw-palette-enter" />}
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
