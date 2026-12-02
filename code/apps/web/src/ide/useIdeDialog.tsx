import { useCallback, useEffect, useRef, useState } from "react";

// In-app dialogs for the IDE, replacing the browser's prompt() and confirm().
type Field = { name: string; label: string; value?: string; placeholder?: string; multiline?: boolean };
type Request =
  | { kind: "prompt"; title: string; description?: string; fields: Field[]; confirmLabel: string; resolve: (v: Record<string, string> | null) => void }
  | { kind: "confirm"; title: string; description?: string; confirmLabel: string; danger?: boolean; resolve: (v: boolean) => void };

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

  const element = req ? <Dialog req={req} onDone={() => setReq(null)} /> : null;
  return { prompt, confirm, element };
}

function Dialog({ req, onDone }: { req: Request; onDone: () => void }) {
  const [values, setValues] = useState<Record<string, string>>(() =>
    req.kind === "prompt" ? Object.fromEntries(req.fields.map((f) => [f.name, f.value || ""])) : {},
  );
  const first = useRef<HTMLInputElement & HTMLTextAreaElement>(null);
  useEffect(() => {
    first.current?.focus();
    first.current?.select?.();
  }, []);

  const cancel = () => {
    if (req.kind === "prompt") req.resolve(null);
    else req.resolve(false);
    onDone();
  };
  const submit = (e?: React.FormEvent) => {
    e?.preventDefault();
    if (req.kind === "prompt") {
      if (req.fields.some((f) => !f.multiline && !values[f.name]?.trim())) return;
      req.resolve(values);
    } else req.resolve(true);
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
          <button type="submit" className={`kbtn ${req.kind === "confirm" && req.danger ? "kbtn-danger" : "kbtn-primary"}`}
                  ref={req.kind === "confirm" ? (first as unknown as React.RefObject<HTMLButtonElement>) : undefined}>
            {req.confirmLabel}
          </button>
        </div>
      </form>
    </div>
  );
}
