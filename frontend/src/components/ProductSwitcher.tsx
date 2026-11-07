import { useEffect, useId, useRef, useState } from "react";
import type { ProductSurface } from "../app/App";
import { FALCON_PRODUCTS, productFromSurface, type FalconProductId } from "../lib/products";
import { Icon } from "./ProductView";

export default function ProductSwitcher({
  currentSurface,
  onNavigate,
  variant = "sidebar",
}: {
  currentSurface: ProductSurface;
  onNavigate: (surface: ProductSurface) => void;
  variant?: "sidebar" | "topbar";
}) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const menuId = useId();
  const current = productFromSurface(currentSurface);

  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const select = (id: FalconProductId, surface: ProductSurface) => {
    setOpen(false);
    if (id !== current.id || surface !== currentSurface) onNavigate(surface);
  };

  return (
    <div className={`product-switcher product-switcher-${variant}`} ref={root}>
      <button
        type="button"
        className={variant === "sidebar" ? "brand-copy product-switch-button" : "product-switcher-trigger"}
        aria-expanded={open}
        aria-controls={menuId}
        aria-label="Switch Falcon product"
        onClick={() => setOpen(value => !value)}
      >
        <strong>{current.label}</strong>
        {variant === "sidebar"
          ? <small>{current.description} <span aria-hidden="true">⌄</span></small>
          : <span aria-hidden="true">▾</span>}
      </button>
      {open && (
        <div id={menuId} className="product-switch-menu codex-style" role="menu" aria-label="Switch Falcon product">
          {FALCON_PRODUCTS.map(product => {
            const active = product.id === current.id;
            return (
              <button
                key={product.id}
                type="button"
                role="menuitem"
                className={active ? "active" : undefined}
                aria-current={active ? "page" : undefined}
                onClick={() => select(product.id, product.surface)}
              >
                <span className="product-switch-icon" aria-hidden="true"><Icon name={product.icon} size={18} /></span>
                <span><strong>{product.label}</strong><small>{product.description}</small></span>
                {active && <b>✓</b>}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
