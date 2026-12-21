// The model and effort picker, like Claude's: a compact menu that always fits in the window (it opens upward
// when there's more room above), with "Effort" and "More models" as side menus.
// Keep this file and ModelMenu.css identical in work/frontend and code/apps/web.
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown, ChevronRight, Lock, Sparkles } from "lucide-react";
import BrandIcon from "./BrandIcon";
import "./ModelMenu.css";

export type MenuModel = {
  id: string;
  /** Short name for the button (e.g. "Opus 5.6"). */
  short: string;
  /** Full name in the menu (e.g. "Claude Opus 5.6"). */
  label: string;
  description: string;
  available: boolean;
  /** Why it can't be used (shown instead of the description). */
  reason?: string | null;
  /** In the main list, or under "More models". */
  more?: boolean;
  tag?: string;
  /** Whose model it is, for its logo: "auto", "anthropic", "openai", "gemini", "xai". */
  brand?: string;
};
export type MenuEffort = { id: string; label: string; description: string };

type Pos = { left: number; top?: number; bottom?: number; maxHeight: number };
type Side = "effort" | "more" | null;

/** The model's logo (Claude, GPT, Gemini, Grok), or a sparkle for Auto. */
function ModelLogo({ brand, size }: { brand?: string; size: number }) {
  if (!brand) return null;
  return (
    <span className="skm-logo" aria-hidden>
      {brand === "auto" ? <Sparkles size={size} /> : <BrandIcon brand={brand} size={size} />}
    </span>
  );
}

const GAP = 8;
const EDGE = 8;

/** Where a popover goes: under or over the anchor (whichever has room), lined up with its right edge. */
function place(anchor: DOMRect, width: number, height: number, align: "right" | "left"): Pos {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const below = vh - anchor.bottom - GAP - EDGE;
  const above = anchor.top - GAP - EDGE;
  const up = height > below && above > below;
  let left = align === "right" ? anchor.right - width : anchor.left;
  left = Math.max(EDGE, Math.min(left, vw - width - EDGE));
  return up
    ? { left, bottom: vh - anchor.top + GAP, maxHeight: above }
    : { left, top: anchor.bottom + GAP, maxHeight: below };
}

/** A side menu next to a row of the main menu: on the left if it fits (like Claude), otherwise on the right. */
function placeSide(menu: DOMRect, row: DOMRect, width: number, height: number): Pos {
  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const left = menu.left - width - 4 >= EDGE ? menu.left - width - 4 : Math.min(menu.right + 4, vw - width - EDGE);
  const top = Math.max(EDGE, Math.min(row.top - 6, vh - height - EDGE));
  return { left, top, maxHeight: vh - top - EDGE };
}

export default function ModelMenu({
  models, value, onChange, efforts, effort, onEffort, footer, compact,
}: {
  models: MenuModel[];
  value: string;
  onChange: (id: string) => void;
  efforts: MenuEffort[];
  effort: string;
  onEffort: (id: string) => void;
  /** A short note at the bottom of the menu. */
  footer?: ReactNode;
  /** Narrow screens: show only the model on the button. */
  compact?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [side, setSide] = useState<Side>(null);
  const [pos, setPos] = useState<Pos | null>(null);
  const [sidePos, setSidePos] = useState<Pos | null>(null);
  const button = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const sideMenu = useRef<HTMLDivElement>(null);
  const rows = useRef<Record<string, HTMLButtonElement | null>>({});
  const hoverTimer = useRef<number>();

  const current = models.find((m) => m.id === value) ?? models.find((m) => m.available) ?? models[0];
  const currentEffort = efforts.find((e) => e.id === effort) ?? efforts.find((e) => e.id === "medium") ?? efforts[0];
  const main = models.filter((m) => !m.more);
  const more = models.filter((m) => m.more);

  const close = useCallback(() => { setOpen(false); setSide(null); }, []);

  // Place the menu each time it opens, and keep it in the window when the window changes size.
  useLayoutEffect(() => {
    if (!open) return;
    const update = () => {
      if (!button.current || !menu.current) return;
      setPos(place(button.current.getBoundingClientRect(), menu.current.offsetWidth, menu.current.scrollHeight, "right"));
    };
    update();
    window.addEventListener("resize", update);
    window.addEventListener("scroll", update, true);
    return () => { window.removeEventListener("resize", update); window.removeEventListener("scroll", update, true); };
  }, [open, models.length]);

  useLayoutEffect(() => {
    if (!side || !menu.current || !sideMenu.current) { setSidePos(null); return; }
    const row = rows.current[side];
    if (!row) return;
    setSidePos(placeSide(menu.current.getBoundingClientRect(), row.getBoundingClientRect(), sideMenu.current.offsetWidth, sideMenu.current.scrollHeight));
  }, [side, pos]);

  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      const t = e.target as Node;
      if (!button.current?.contains(t) && !menu.current?.contains(t) && !sideMenu.current?.contains(t)) close();
    };
    const keys = (e: KeyboardEvent) => {
      if (e.key === "Escape") { if (side) setSide(null); else { close(); button.current?.focus(); } }
    };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", keys);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", keys); };
  }, [open, side, close]);

  useEffect(() => () => window.clearTimeout(hoverTimer.current), []);

  const hoverSide = (which: Side) => {
    window.clearTimeout(hoverTimer.current);
    hoverTimer.current = window.setTimeout(() => setSide(which), which ? 120 : 260);
  };

  const pick = (id: string) => { onChange(id); close(); button.current?.focus(); };

  const row = (m: MenuModel) => (
    <button key={m.id} type="button" role="menuitemradio" aria-checked={m.id === current?.id} disabled={!m.available}
            className="skm-row" onClick={() => pick(m.id)} onMouseEnter={() => hoverSide(null)}
            title={m.available ? undefined : m.reason ?? undefined}>
      <ModelLogo brand={m.brand} size={16} />
      <span className="skm-text">
        <span className="skm-name">{m.label}{m.tag && <em className="skm-tag">{m.tag}</em>}</span>
        <span className="skm-desc">{m.available ? m.description : m.reason || "Not available"}</span>
      </span>
      {m.id === current?.id ? <Check size={16} className="skm-check" aria-hidden />
        : !m.available ? <Lock size={13} className="skm-lock" aria-label="Not available" /> : null}
    </button>
  );

  return (
    <>
      <button ref={button} type="button" className="skm-trigger" aria-haspopup="menu" aria-expanded={open}
              title="Choose the model and how hard it works"
              onClick={() => { setOpen((o) => !o); setSide(null); setPos(null); }}>
        <ModelLogo brand={current?.brand} size={14} />
        <span className="skm-trigger-model">{current?.short ?? "Model"}</span>
        {!compact && currentEffort && <span className="skm-trigger-effort">{currentEffort.label}</span>}
        <ChevronDown size={14} aria-hidden />
      </button>
      {open && createPortal(
        <>
          <div ref={menu} className="skm-menu" role="menu" aria-label="Model and effort"
               style={pos ? { left: pos.left, top: pos.top, bottom: pos.bottom, maxHeight: pos.maxHeight } : { visibility: "hidden", left: 0, top: 0 }}>
            {main.map(row)}
            <div className="skm-sep" role="separator" />
            {efforts.length > 0 && (
              <button ref={(el) => { rows.current.effort = el; }} type="button" role="menuitem" aria-haspopup="menu"
                      aria-expanded={side === "effort"} className="skm-row skm-sub" data-on={side === "effort" || undefined}
                      onMouseEnter={() => hoverSide("effort")} onClick={() => setSide((s) => (s === "effort" ? null : "effort"))}>
                <span className="skm-name">Effort</span>
                <span className="skm-value">{currentEffort?.label}</span>
                <ChevronRight size={15} aria-hidden />
              </button>
            )}
            {more.length > 0 && (
              <button ref={(el) => { rows.current.more = el; }} type="button" role="menuitem" aria-haspopup="menu"
                      aria-expanded={side === "more"} className="skm-row skm-sub" data-on={side === "more" || undefined}
                      onMouseEnter={() => hoverSide("more")} onClick={() => setSide((s) => (s === "more" ? null : "more"))}>
                <span className="skm-name">More models</span>
                <ChevronRight size={15} aria-hidden />
              </button>
            )}
            {footer && <div className="skm-footer">{footer}</div>}
          </div>
          {side && (
            <div ref={sideMenu} className="skm-menu skm-side" role="menu" aria-label={side === "effort" ? "Effort" : "More models"}
                 onMouseEnter={() => window.clearTimeout(hoverTimer.current)}
                 style={sidePos ? { left: sidePos.left, top: sidePos.top, maxHeight: sidePos.maxHeight } : { visibility: "hidden", left: 0, top: 0 }}>
              {side === "effort"
                ? efforts.map((e) => (
                  <button key={e.id} type="button" role="menuitemradio" aria-checked={e.id === currentEffort?.id} className="skm-row"
                          onClick={() => { onEffort(e.id); setSide(null); }}>
                    <span className="skm-text"><span className="skm-name">{e.label}</span><span className="skm-desc">{e.description}</span></span>
                    {e.id === currentEffort?.id && <Check size={16} className="skm-check" aria-hidden />}
                  </button>
                ))
                : more.map((m) => (
                  <button key={m.id} type="button" role="menuitemradio" aria-checked={m.id === current?.id} disabled={!m.available}
                          className="skm-row skm-row-tight" onClick={() => pick(m.id)} title={m.available ? m.description : m.reason ?? undefined}>
                    <ModelLogo brand={m.brand} size={16} />
                    <span className="skm-name">{m.label}</span>
                    {!m.available && <span className="skm-pill"><Lock size={11} aria-hidden />{m.tag || (m.reason ? "Needs a key" : "Not available")}</span>}
                    {m.id === current?.id && <Check size={16} className="skm-check" aria-hidden />}
                  </button>
                ))}
            </div>
          )}
        </>,
        document.body,
      )}
    </>
  );
}
