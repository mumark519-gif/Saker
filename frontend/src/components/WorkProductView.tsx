import type { ProductSurface } from "../app/App";
import { WORK_PRODUCT_NAV, isWorkProductSurface } from "../lib/products";
import ProductSwitcher from "./ProductSwitcher";
import WorkView from "./WorkView";

type WorkSurface = "work" | "missions" | "runs" | "live-view" | "decisions" | "proof" | "routines";

/** Dedicated Falcon Work product shell — not a tab inside Falcon AI. */
export default function WorkProductView({
  surface,
  onNavigate,
  onRegisterLeaveCheck,
  onSearch,
}: {
  surface: ProductSurface;
  onNavigate: (surface: ProductSurface) => void;
  onRegisterLeaveCheck?: (check: (() => Promise<boolean>) | null) => void;
  onSearch: () => void;
}) {
  const view: WorkSurface = isWorkProductSurface(surface) ? surface as WorkSurface : "work";

  return (
    <div className="work-product" aria-label="Falcon Work product" data-surface={view}>
      <header className="product-topbar work-product-topbar">
        <ProductSwitcher currentSurface={view} onNavigate={onNavigate} variant="topbar" />
        <nav className="work-product-nav" aria-label="Work workspace">
          {WORK_PRODUCT_NAV.map(item => (
            <button
              key={item.id}
              type="button"
              className={item.id === view ? "active" : undefined}
              aria-current={item.id === view ? "page" : undefined}
              onClick={() => { if (item.id !== view) onNavigate(item.id); }}
            >
              {item.label}
            </button>
          ))}
        </nav>
        <div className="topbar-actions">
          <button type="button" className="soft-button" onClick={onSearch}>Search Falcon</button>
          <button type="button" className="soft-button" onClick={() => onNavigate("artifacts")}>Deliverables</button>
          <button type="button" className="soft-button" onClick={() => onNavigate("connectors")}>Connectors</button>
        </div>
      </header>
      <div className="product-scroll work-product-scroll">
        <div className="product-hero work-product-hero">
          <div className="product-hero-copy">
            <div className="product-eyebrow">FALCON WORK</div>
            <h1>Autonomous execution</h1>
            <p>Missions, durable runs, approvals, live activity and verified deliverables — execution continues when you switch products.</p>
          </div>
        </div>
        <WorkView
          view={view}
          onNavigate={next => onNavigate(next)}
          onRegisterLeaveCheck={onRegisterLeaveCheck}
        />
      </div>
    </div>
  );
}
