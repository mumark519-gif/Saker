import { useEffect, useRef } from "react";

// When you leave for checkout, a sign-in page or the other Saker app and then press Back,
// the browser can restore this page exactly as you left it — spinners included.
// Components use this to reset "Opening…" buttons and reload what may have changed.
export function useOnReturn(onReturn: () => void): void {
  const latest = useRef(onReturn);
  latest.current = onReturn;
  useEffect(() => {
    const onShow = (event: PageTransitionEvent) => { if (event.persisted) latest.current(); };
    window.addEventListener("pageshow", onShow);
    return () => window.removeEventListener("pageshow", onShow);
  }, []);
}
