import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { BRAND } from "../brand";

type Action = { id: string; label: string; hint?: string; run: () => void };

type Props = {
  open: boolean;
  onClose: () => void;
  extra?: Action[];
};

export default function AppCommandPalette({ open, onClose, extra = [] }: Props) {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);

  const actions = useMemo<Action[]>(
    () => [
      { id: "chat", label: "Agents Window — New chat", hint: "⌘K", run: () => nav("/app/chat") },
      { id: "projects", label: "Projects", run: () => nav("/app/projects") },
      { id: "models", label: "Models", run: () => nav("/app/models") },
      { id: "customize", label: "Skills and tools", run: () => nav("/app/customize") },
      { id: "automations", label: "Automations", run: () => nav("/app/automations") },
      { id: "agents", label: "Background agents", run: () => nav("/app/agents") },
      { id: "settings", label: "Settings", run: () => nav("/app/settings") },
      { id: "usage", label: "Usage", run: () => nav("/app/settings/usage") },
      ...(BRAND.desktopApp ? [{ id: "download", label: "Download desktop IDE", run: () => nav("/download") }] : []),
      ...extra,
    ],
    [extra, nav],
  );

  const filtered = useMemo(() => {
    const s = q.trim().toLowerCase();
    if (!s) return actions;
    return actions.filter((a) => a.label.toLowerCase().includes(s) || a.id.includes(s));
  }, [actions, q]);

  useEffect(() => {
    if (!open) {
      setQ("");
      setActive(0);
    }
  }, [open]);

  useEffect(() => {
    if (!open) return;
    function onKey(e: KeyboardEvent) {
      if (e.key === "Escape") onClose();
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setActive((i) => Math.min(i + 1, filtered.length - 1));
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        setActive((i) => Math.max(i - 1, 0));
      }
      if (e.key === "Enter") {
        e.preventDefault();
        const a = filtered[active];
        if (a) {
          a.run();
          onClose();
        }
      }
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, filtered, active, onClose]);

  if (!open) return null;

  return (
    <div className="kide-palette-backdrop" onMouseDown={onClose}>
      <div className="kide-palette app-palette" onMouseDown={(e) => e.stopPropagation()}>
        <input
          autoFocus
          placeholder="Search commands…"
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setActive(0);
          }}
        />
        <div className="kide-palette-list">
          {filtered.length === 0 && <div className="app-cmdk-empty">No matches</div>}
          {filtered.map((a, i) => (
            <button
              key={a.id}
              type="button"
              className={i === active ? "active" : ""}
              onMouseEnter={() => setActive(i)}
              onClick={() => {
                a.run();
                onClose();
              }}
            >
              <span>{a.label}</span>
              {a.hint ? <kbd>{a.hint}</kbd> : null}
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}
