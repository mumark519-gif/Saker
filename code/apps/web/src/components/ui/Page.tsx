import { useEffect, useRef, type ReactNode } from "react";
import { showChosen } from "../../lib/showChosen";

// Shared layout for the main app pages, matching Settings: a calm header,
// grouped rows on a raised surface, and quiet controls.

export function Page({ children, wide = false }: { children: ReactNode; wide?: boolean }) {
  return <div className={`pg ${wide ? "pg-wide" : ""}`}>{children}</div>;
}

export function PageHeader({ title, description, actions }: { title: string; description?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="pg-head">
      <div className="pg-head-text">
        <h1>{title}</h1>
        {description ? <p>{description}</p> : null}
      </div>
      {actions ? <div className="pg-head-actions">{actions}</div> : null}
    </header>
  );
}

export function Group({ title, note, action, children }: { title?: string; note?: ReactNode; action?: ReactNode; children: ReactNode }) {
  return (
    <section className="pg-group">
      {(title || action) && (
        <div className="pg-group-head">
          {title ? <h2>{title}</h2> : <span />}
          {action}
        </div>
      )}
      <div className="pg-rows">{children}</div>
      {note ? <p className="pg-note">{note}</p> : null}
    </section>
  );
}

export function Row({ icon, title, meta, children, onClick }: {
  icon?: ReactNode; title: ReactNode; meta?: ReactNode; children?: ReactNode; onClick?: () => void;
}) {
  return (
    <div className={`pg-row ${onClick ? "is-clickable" : ""}`} onClick={onClick}>
      {icon ? <div className="pg-row-icon">{icon}</div> : null}
      <div className="pg-row-text">
        <div className="pg-row-title">{title}</div>
        {meta ? <div className="pg-row-meta">{meta}</div> : null}
      </div>
      {children ? <div className="pg-row-actions" onClick={(e) => e.stopPropagation()}>{children}</div> : null}
    </div>
  );
}

export function Segmented<T extends string>({ value, options, onChange, label }: {
  value: T; options: { id: T; label: string; count?: number }[]; onChange: (v: T) => void; label: string;
}) {
  // On a phone the choices scroll sideways: keep the chosen one in view.
  const strip = useRef<HTMLDivElement>(null);
  useEffect(() => { showChosen(strip.current, '[aria-selected="true"]'); }, [value]);
  return (
    <div className="pg-seg" role="tablist" aria-label={label} ref={strip}>
      {options.map((o) => (
        <button key={o.id} type="button" role="tab" aria-selected={value === o.id} className={value === o.id ? "is-active" : ""} onClick={() => onChange(o.id)}>
          {o.label}{typeof o.count === "number" ? <span className="pg-seg-count">{o.count}</span> : null}
        </button>
      ))}
    </div>
  );
}

export function Empty({ icon, title, body, action }: { icon?: ReactNode; title: string; body?: ReactNode; action?: ReactNode }) {
  return (
    <div className="pg-empty">
      {icon ? <div className="pg-empty-icon">{icon}</div> : null}
      <strong>{title}</strong>
      {body ? <p>{body}</p> : null}
      {action}
    </div>
  );
}

export function Tag({ children, tone }: { children: ReactNode; tone?: "ok" | "warn" | "muted" }) {
  return <span className={`pg-tag ${tone ? `is-${tone}` : ""}`}>{children}</span>;
}
