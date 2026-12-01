import { useEffect, useMemo, useState } from "react";

export type PaletteAction = {
  id: string;
  label: string;
  hint?: string;
  run: () => void;
};

export default function CommandPalette({
  open,
  onClose,
  actions,
}: {
  open: boolean;
  onClose: () => void;
  actions: PaletteAction[];
}) {
  const [q, setQ] = useState("");
  const filtered = useMemo(() => {
    const query = q.trim().toLowerCase();
    if (!query) return actions.slice(0, 20);
    return actions.filter((a) => a.label.toLowerCase().includes(query) || a.id.includes(query)).slice(0, 20);
  }, [actions, q]);

  useEffect(() => {
    if (!open) setQ("");
  }, [open]);

  if (!open) return null;
  return (
    <div className="kide-palette-backdrop" onClick={onClose}>
      <div className="kide-palette" onClick={(e) => e.stopPropagation()}>
        <input
          autoFocus
          placeholder="Type a command…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") onClose();
            if (e.key === "Enter" && filtered[0]) {
              filtered[0].run();
              onClose();
            }
          }}
        />
        <div className="kide-palette-list">
          {filtered.map((a) => (
            <button
              key={a.id}
              onClick={() => {
                a.run();
                onClose();
              }}
            >
              <span>{a.label}</span>
              {a.hint && <span className="muted">{a.hint}</span>}
            </button>
          ))}
          {filtered.length === 0 && <div className="muted" style={{ padding: "0.75rem" }}>No matches</div>}
        </div>
      </div>
    </div>
  );
}
