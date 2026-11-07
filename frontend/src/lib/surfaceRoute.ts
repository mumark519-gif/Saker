import type { ProductSurface } from "../app/App";

export const SURFACES: readonly ProductSurface[] = [
  "chat", "work", "missions", "runs", "live-view", "decisions", "proof", "routines", "code", "finance", "news", "maps", "projects", "research",
  "agents", "tasks", "files", "knowledge", "memory", "multimodal", "connectors",
  "plugins", "skills", "artifacts", "business", "intelligence", "settings",
  "usage", "security", "api", "workspace", "admin", "billing", "notifications",
];

export type RouteLocation = Pick<Location, "hash" | "search"> & { pathname?: string };

export function billingReturnFromLocation(location: RouteLocation): "returned" | "cancelled" | null {
  if (location.pathname === "/billing/success") return "returned";
  if (location.pathname === "/billing/cancel") return "cancelled";
  return null;
}

export function surfaceFromLocation(location: RouteLocation): ProductSurface {
  if (location.hash.startsWith("#oauth_linked=")) return "security";
  if (billingReturnFromLocation(location)) return "billing";
  const route = location.hash.match(/^#\/([a-z-]+)$/)?.[1];
  if (route && SURFACES.includes(route as ProductSurface)) return route as ProductSurface;
  if (/^[a-f0-9]{32}$/.test(new URLSearchParams(location.search).get("finance_run") || "")) return "finance";
  return "chat";
}

export function surfaceHash(surface: ProductSurface): string {
  return surface === "chat" ? "" : `#/${surface}`;
}
