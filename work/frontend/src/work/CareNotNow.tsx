import { useEffect, useRef, useState } from "react";
import { Ban, CheckCheck, ChevronDown, Clock, Loader2, Scale, X } from "lucide-react";
import type { NotNowWhy } from "./api";

// "Not now" on a Saker Care idea, with why in one tap. Each answer teaches the next check something:
// "Maybe later" lets the idea come back in a month, the others steer future ideas away from what didn't fit.
export const NOT_NOW: { id: NotNowWhy; label: string; hint: string; icon: typeof Clock }[] = [
  { id: "later", label: "Maybe later", hint: "Saker can bring it back in a month", icon: Clock },
  { id: "not_for_us", label: "Not right for us", hint: "Fewer ideas like this", icon: Ban },
  { id: "done_already", label: "Already done", hint: "Saker checks what you have first", icon: CheckCheck },
  { id: "too_much", label: "Too much work", hint: "Smaller, quicker ideas", icon: Scale },
];

// An answered idea's note is "<reason>", "<reason>: <what they wrote>" or (older ideas) just what they wrote.
const split = (note: string | null) => {
  const reason = NOT_NOW.find(r => note === r.label || note?.startsWith(`${r.label}: `));
  return { reason: reason?.label ?? null, written: reason ? (note ?? "").slice(reason.label.length + 2) : (note ?? "") };
};
/** The one-tap reason they gave for not now, if any. */
export const notNowReason = (idea: { status: string; note: string | null }) =>
  idea.status === "dismissed" || idea.status === "later" ? split(idea.note).reason : null;
/** Anything they wrote with it. */
export const notNowWritten = (idea: { note: string | null }) => split(idea.note).written.trim();

export default function CareNotNow({ title, busy, disabled, onPick }: {
  title: string; busy: boolean; disabled: boolean; onPick: (why: NotNowWhy) => void;
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const items = useRef<(HTMLButtonElement | null)[]>([]);

  useEffect(() => {
    if (!open) return;
    items.current[0]?.focus();
    const outside = (e: MouseEvent | TouchEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    const keys = (e: KeyboardEvent) => {
      if (e.key === "Escape") { e.stopPropagation(); setOpen(false); button.current?.focus(); return; }
      if (e.key !== "ArrowDown" && e.key !== "ArrowUp" && e.key !== "Home" && e.key !== "End") return;
      e.preventDefault();
      const list = items.current.filter(Boolean) as HTMLButtonElement[];
      const at = list.indexOf(document.activeElement as HTMLButtonElement);
      const next = e.key === "Home" ? 0 : e.key === "End" ? list.length - 1
        : (at + (e.key === "ArrowDown" ? 1 : -1) + list.length) % list.length;
      list[next]?.focus();
    };
    document.addEventListener("mousedown", outside);
    document.addEventListener("touchstart", outside);
    document.addEventListener("keydown", keys);
    return () => { document.removeEventListener("mousedown", outside); document.removeEventListener("touchstart", outside); document.removeEventListener("keydown", keys); };
  }, [open]);

  return (
    <div className="sk-menu-anchor sk-notnow" ref={root}>
      <button ref={button} type="button" className="fw-btn fw-btn-quiet fw-btn-small" disabled={disabled} aria-haspopup="menu" aria-expanded={open}
              aria-label={`Not now: ${title}`} onClick={() => setOpen(v => !v)}>
        {busy ? <Loader2 size={14} className="sk-spin" aria-hidden /> : <X size={14} aria-hidden />}Not now<ChevronDown size={13} aria-hidden />
      </button>
      {open && (
        <div className="sk-menu sk-notnow-menu" role="menu" aria-label="Why not now?">
          <p className="sk-menu-head">Why not now? It helps Saker bring better ideas.</p>
          {NOT_NOW.map((reason, index) => {
            const Icon = reason.icon;
            return (
              <button key={reason.id} ref={el => { items.current[index] = el; }} type="button" role="menuitem"
                      onClick={() => { setOpen(false); onPick(reason.id); }}>
                <Icon size={15} aria-hidden /><span>{reason.label}<small>{reason.hint}</small></span>
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
