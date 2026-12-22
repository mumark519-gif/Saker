import { useCallback, useEffect, useRef, useState } from "react";

// In-app confirmation, replacing the browser's confirm().
type Ask = { title: string; body?: string; confirmLabel: string; danger?: boolean; resolve: (ok: boolean) => void };

export function useConfirm() {
  const [ask, setAsk] = useState<Ask | null>(null);
  const confirm = useCallback(
    (title: string, opts: { body?: string; confirmLabel?: string; danger?: boolean } = {}) =>
      new Promise<boolean>((resolve) => setAsk({ title, confirmLabel: opts.confirmLabel || "Continue", ...opts, resolve })),
    [],
  );
  const element = ask ? <ConfirmDialog ask={ask} onDone={() => setAsk(null)} /> : null;
  return { confirm, element };
}

function ConfirmDialog({ ask, onDone }: { ask: Ask; onDone: () => void }) {
  const ok = useRef<HTMLButtonElement>(null);
  useEffect(() => { ok.current?.focus(); }, []);
  const done = (value: boolean) => { ask.resolve(value); onDone(); };
  return (
    <div className="fw-dialog-backdrop" onMouseDown={() => done(false)}>
      <div className="fw-dialog" role="alertdialog" aria-modal="true" aria-labelledby="fw-dialog-title"
           onMouseDown={(e) => e.stopPropagation()} onKeyDown={(e) => { if (e.key === "Escape") { e.stopPropagation(); done(false); } }}>
        <h2 id="fw-dialog-title">{ask.title}</h2>
        {ask.body && <p>{ask.body}</p>}
        <div className="fw-dialog-actions">
          <button type="button" className="fw-btn" onClick={() => done(false)}>Cancel</button>
          <button type="button" ref={ok} className={`fw-btn ${ask.danger ? "fw-btn-danger" : "fw-btn-primary"}`} onClick={() => done(true)}>{ask.confirmLabel}</button>
        </div>
      </div>
    </div>
  );
}
