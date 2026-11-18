import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";

type Toast = { id: string; title: string; body?: string; tone?: "info" | "success" | "error" };

type ToastApi = {
  push: (t: Omit<Toast, "id">) => void;
  dismiss: (id: string) => void;
};

const Ctx = createContext<ToastApi | null>(null);

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const dismiss = useCallback((id: string) => setItems((prev) => prev.filter((t) => t.id !== id)), []);
  const push = useCallback((t: Omit<Toast, "id">) => {
    const id = crypto.randomUUID();
    setItems((prev) => [...prev.slice(-4), { ...t, id }]);
    window.setTimeout(() => dismiss(id), 4200);
  }, [dismiss]);
  const api = useMemo(() => ({ push, dismiss }), [push, dismiss]);
  return (
    <Ctx.Provider value={api}>
      {children}
      <div className="k-toasts" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`k-toast tone-${t.tone || "info"}`}>
            <strong>{t.title}</strong>
            {t.body && <span>{t.body}</span>}
            <button type="button" aria-label="Dismiss" onClick={() => dismiss(t.id)}>×</button>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}

export function useToast() {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useToast outside provider");
  return ctx;
}
