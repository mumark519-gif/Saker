import { useCallback, useEffect, useState, type MouseEvent as ReactMouseEvent } from "react";

export function useResizable(key: string, initial: number, min = 180, max = 560) {
  const [size, setSize] = useState(() => {
    const raw = localStorage.getItem(`kernel_split_${key}`);
    const n = raw ? Number(raw) : initial;
    const v = Number.isFinite(n) ? n : initial;
    return Math.min(max, Math.max(min, v));
  });

  useEffect(() => {
    localStorage.setItem(`kernel_split_${key}`, String(size));
  }, [key, size]);

  const beginDrag = useCallback(
    (axis: "x" | "y", invert = false) => (e: ReactMouseEvent) => {
      e.preventDefault();
      const start = axis === "x" ? e.clientX : e.clientY;
      const origin = size;
      const onMove = (ev: MouseEvent) => {
        const delta = (axis === "x" ? ev.clientX : ev.clientY) - start;
        const next = invert ? origin - delta : origin + delta;
        setSize(Math.min(max, Math.max(min, next)));
      };
      const onUp = () => {
        window.removeEventListener("mousemove", onMove);
        window.removeEventListener("mouseup", onUp);
      };
      window.addEventListener("mousemove", onMove);
      window.addEventListener("mouseup", onUp);
    },
    [max, min, size]
  );

  return { size, setSize, beginDrag };
}
