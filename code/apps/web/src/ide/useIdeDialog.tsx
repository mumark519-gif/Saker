import { useCallback, useEffect, useRef, useState } from "react";

// In-app dialogs for the IDE, replacing the browser's prompt() and confirm().
type Field = { name: string; label: string; value?: string; placeholder?: string; multiline?: boolean };
type Request =
  | { kind: "prompt"; title: string; description?: string; fields: Field[]; confirmLabel: string; resolve: (v: Record<string, string> | null) => void }
  | { kind: "confirm"; title: string; description?: string; confirmLabel: string; danger?: boolean; resolve: (v: boolean) => void }
  | { kind: "choose"; title: string; description?: string; choices: { id: string; label: string; primary?: boolean; danger?: boolean }[]; resolve: (v: string | null) => void };

export function useIdeDialog() {
  const [req, setReq] = useState<Request | null>(null);

  const prompt = useCallback(
    (opts: { title: string; description?: string; fields: Field[]; confirmLabel?: string }) =>
      new Promise<Record<string, string> | null>((resolve) =>
        setReq({ kind: "prompt", confirmLabel: opts.confirmLabel || "Save", ...opts, resolve }),
      ),
    [],
  );
  const confirm = useCallback(
    (opts: { title: string; description?: string; confirmLabel?: string; danger?: boolean }) =>
      new Promise<boolean>((resolve) => setReq({ kind: "confirm", confirmLabel: opts.confirmLabel || "Continue", ...opts, resolve })),
    [],
  );

  /** Several ways to go on, plus Cancel (null). */
  const choose = useCallback(
    (opts: { title: string; description?: string; choices: { id: string; label: string; primary?: boolean; danger?: boolean }[] }) =>
      new Promise<string | null>((resolve) => setReq({ kind: "choose", ...opts, resolve })),
    [],
  );

  const element = req ? <Dialog req={req} onDone={() => setReq(null)} /> : null;
  return { prompt, confirm, choose, element };
}

function Dialog({ req, onDone }: { req: Request; onDone: () => void }) {
  const [values, setValues] = useState<Record<string, string>>(() =>
    req.kind === "prompt" ? Object.fromEntries(req.fields.map((f) => [f.name, f.value || ""])) : {},
  );
  const first = useRef<HTMLInputElement & HTMLTextAreaElement>(null);
  // Give the keyboard back to where it was (the code, usually) when this closes.
  const before = useRef(document.activeElement as HTMLElement | null).current;
  useEffect(() => {
    first.current?.focus();
    first.current?.select?.();
    return () => { window.setTimeout(() => { if (document.activeElement === document.body) before?.focus?.(); }, 0); };
  }, []);

  const cancel = () => {
    if (req.kind === "prompt" || req.kind === "choose") req.resolve(null);
    else req.resolve(false);
    onDone();
  };
  const submit = (e?: React.FormEvent) => {
    e?.preventDefault();
    if (req.kind === "prompt") {
      if (req.fields.some((f) => !f.multiline && !values[f.name]?.trim())) return;
      req.resolve(values);
    } else if (req.kind === "choose") req.resolve(req.choices.find((c) => c.primary)?.id ?? null);
    else req.resolve(true);
    onDone();
  };

  return (
    <div className="kdlg-backdrop" onMouseDown={cancel}>
      <form className="kdlg" role="dialog" aria-modal="true" aria-label={req.title} onMouseDown={(e) => e.stopPropagation()}
            onSubmit={submit} onKeyDown={(e) => { if (e.key === "Escape") cancel(); }}>
        <h2>{req.title}</h2>
        {req.description && <p>{req.description}</p>}
        {req.kind === "prompt" && req.fields.map((f, i) => (
          <label key={f.name} className="kdlg-field">
            <span>{f.label}</span>
            {f.multiline ? (
              <textarea ref={i === 0 ? first : undefined} rows={4} value={values[f.name]} placeholder={f.placeholder}
                        onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))} />
            ) : (
              <input ref={i === 0 ? first : undefined} value={values[f.name]} placeholder={f.placeholder} spellCheck={false}
                     onChange={(e) => setValues((v) => ({ ...v, [f.name]: e.target.value }))} />
            )}
          </label>
        ))}
        <div className="kdlg-actions">
          <button type="button" className="kbtn" onClick={cancel}>Cancel</button>
          {req.kind === "choose" ? req.choices.map((c) => (
            <button key={c.id} type={c.primary ? "submit" : "button"} ref={c.primary ? (first as unknown as React.RefObject<HTMLButtonElement>) : undefined} className={`kbtn ${c.primary ? "kbtn-primary" : c.danger ? "kbtn-danger" : ""}`}
                    onClick={c.primary ? undefined : () => { req.resolve(c.id); onDone(); }}>{c.label}</button>
          )) : <button type="submit" className={`kbtn ${req.kind === "confirm" && req.danger ? "kbtn-danger" : "kbtn-primary"}`}
                  ref={req.kind === "confirm" ? (first as unknown as React.RefObject<HTMLButtonElement>) : undefined}>
            {req.confirmLabel}
          </button>}
        </div>
      </form>
    </div>
  );
}
