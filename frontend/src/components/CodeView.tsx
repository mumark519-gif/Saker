import type { ProductSurface } from "../app/App";
import type { CallbackLeaveGuard } from "../lib/leaveGuard";
import ProductSwitcher from "./ProductSwitcher";
import CodeWorkspace from "./CodeWorkspace";

/** Dedicated Code product shell — entered via the Falcon product switcher. */
export default function CodeView({ onNavigate, onSearch, onRegisterLeaveGuard, onOpenRun }: {
  onNavigate: (surface: ProductSurface) => void;
  onSearch: () => void;
  onRegisterLeaveGuard: (guard: CallbackLeaveGuard | null) => void;
  onOpenRun: (id: string) => void;
}) {
  return <div className="code-product" aria-label="Falcon Code product">
    <header className="product-topbar code-product-topbar">
      <ProductSwitcher currentSurface="code" onNavigate={onNavigate} variant="topbar" />
      <nav aria-label="Code workspace actions" className="code-top-actions">
        <button type="button" className="soft-button" onClick={onSearch}>Search Falcon</button>
        <button type="button" className="soft-button" onClick={() => onNavigate("runs")}>Runs &amp; evidence</button>
        <button type="button" className="soft-button" onClick={() => onNavigate("connectors")}>Connectors</button>
        <button type="button" className="soft-button" onClick={() => onNavigate("chat")}>Open Falcon</button>
      </nav>
    </header>
    <p className="code-capability-note" role="note">
      Reviewed source workspace: explorer, editor, proposals, GitHub import, terminal, and durable coding jobs.
      Language servers and a Monaco editor are not connected yet. Sandbox runs Python/pytest only.
    </p>
    <div className="product-scroll code-product-scroll">
      <CodeWorkspace onOpenChat={() => onNavigate("chat")} onRegisterLeaveGuard={onRegisterLeaveGuard} onOpenRun={onOpenRun} />
    </div>
  </div>;
}
