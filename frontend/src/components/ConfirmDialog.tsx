import { useEffect, useId, useRef } from "react";

export default function ConfirmDialog({ title, description, confirmLabel, cancelLabel = "Cancel", busy = false, error, onConfirm, onCancel }: {
  title: string;
  description: string;
  confirmLabel: string;
  cancelLabel?: string;
  busy?: boolean;
  error?: string | null;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  const cancelButton = useRef<HTMLButtonElement>(null);
  const confirmButton = useRef<HTMLButtonElement>(null);
  const dialog = useRef<HTMLDivElement>(null);
  const titleId = useId();
  const descriptionId = useId();

  useEffect(() => {
    const priorFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    // Isolate the modal at every nesting level without disabling its ancestors.
    // Preserve pre-existing inert state so stacked application surfaces stay safe.
    const background: Array<{ element: HTMLElement; inert: boolean }> = [];
    let branch: HTMLElement | null = dialog.current?.parentElement ?? null;
    while (branch && branch !== document.body) {
      const parent: HTMLElement | null = branch.parentElement;
      if (!parent) break;
      for (const sibling of Array.from(parent.children)) {
        if (sibling !== branch && sibling instanceof HTMLElement) {
          background.push({ element: sibling, inert: sibling.inert });
          sibling.inert = true;
        }
      }
      branch = parent;
    }
    cancelButton.current?.focus();
    return () => {
      for (const { element, inert } of background) element.inert = inert;
      if (priorFocus?.isConnected) priorFocus.focus();
    };
  }, []);

  useEffect(() => { if (busy) dialog.current?.focus(); else cancelButton.current?.focus(); }, [busy]);

  return <div className="falcon-confirm-backdrop">
    <div ref={dialog} tabIndex={-1} className="falcon-confirm-dialog" role="alertdialog" aria-modal="true" aria-busy={busy} aria-labelledby={titleId} aria-describedby={descriptionId} onKeyDown={event => {
      if (event.key === "Tab" && busy) { event.preventDefault(); return; }
      if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); if (!busy) onCancel(); }
      else if (event.key === "Tab" && document.activeElement === dialog.current) { event.preventDefault(); (event.shiftKey ? confirmButton : cancelButton).current?.focus(); }
      else if (event.key === "Tab" && event.shiftKey && document.activeElement === cancelButton.current) { event.preventDefault(); confirmButton.current?.focus(); }
      else if (event.key === "Tab" && !event.shiftKey && document.activeElement === confirmButton.current) { event.preventDefault(); cancelButton.current?.focus(); }
    }}>
      <h2 id={titleId}>{title}</h2>
      <p id={descriptionId}>{description}</p>
      {error && <p className="falcon-confirm-error" role="alert">{error}</p>}
      <div className="falcon-confirm-actions">
        <button ref={cancelButton} type="button" className="soft-button" disabled={busy} onClick={onCancel}>{cancelLabel}</button>
        <button ref={confirmButton} type="button" className="danger-button" disabled={busy} onClick={onConfirm}>{busy ? "Working…" : confirmLabel}</button>
      </div>
    </div>
  </div>;
}
