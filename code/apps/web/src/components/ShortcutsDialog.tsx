import { useEffect } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";

// The keyboard shortcuts list (Ctrl/⌘ + /). Same component in Saker and Saker Code.
const mod = typeof navigator !== "undefined" && /Mac|iPhone|iPad/.test(navigator.platform) ? "⌘" : "Ctrl";

export default function ShortcutsDialog({ items, onClose }: { items: [string, string[]][]; onClose: () => void }) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    document.addEventListener("keydown", esc);
    return () => document.removeEventListener("keydown", esc);
  }, [onClose]);
  return createPortal(
    <div className="sk-keys-backdrop" onMouseDown={onClose}>
      <div className="sk-keys" role="dialog" aria-modal="true" aria-label="Keyboard shortcuts" onMouseDown={(e) => e.stopPropagation()}>
        <div className="sk-keys-head">
          <h2>Keyboard shortcuts</h2>
          <button type="button" aria-label="Close" onClick={onClose}><X size={16} /></button>
        </div>
        <dl>
          {items.map(([label, keys]) => (
            <div key={label}>
              <dt>{label}</dt>
              <dd>{keys.map((k) => <kbd key={k}>{k === "Mod" ? mod : k}</kbd>)}</dd>
            </div>
          ))}
        </dl>
      </div>
    </div>,
    document.body,
  );
}
