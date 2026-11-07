import type { ProductSurface } from "../app/App";

/** The six Falcon products. Logo switcher is the canonical entry point. */
export type FalconProductId = "falcon" | "code" | "work" | "finance" | "news" | "maps";

export type FalconProduct = {
  id: FalconProductId;
  /** Primary hash surface opened when selecting this product. */
  surface: ProductSurface;
  label: string;
  description: string;
  icon: string;
};

export const FALCON_PRODUCTS: readonly FalconProduct[] = [
  { id: "falcon", surface: "chat", label: "Falcon", description: "AI assistant, conversations and projects", icon: "spark" },
  { id: "code", surface: "code", label: "Falcon Code", description: "Coding workspace, editor and Git", icon: "code" },
  { id: "work", surface: "work", label: "Falcon Work", description: "Autonomous execution, missions and approvals", icon: "task" },
  { id: "finance", surface: "finance", label: "Falcon Finance", description: "Markets, analysis and portfolios", icon: "spark" },
  { id: "news", surface: "news", label: "Falcon News", description: "Sourced news, topics and coverage", icon: "file" },
  { id: "maps", surface: "maps", label: "Falcon Maps", description: "Places, routes and itineraries", icon: "search" },
] as const;

/** Surfaces that belong to a dedicated product shell (not Falcon AI sidebar). */
const WORK_SURFACES = new Set<ProductSurface>([
  "work", "missions", "runs", "live-view", "decisions", "proof", "routines",
]);

const STANDALONE = new Set<ProductSurface>([
  "code", "finance", "news", "maps", ...WORK_SURFACES,
]);

export function isStandaloneProductSurface(surface: ProductSurface): boolean {
  return STANDALONE.has(surface);
}

export function isWorkProductSurface(surface: ProductSurface): boolean {
  return WORK_SURFACES.has(surface);
}

export function productFromSurface(surface: ProductSurface): FalconProduct {
  if (WORK_SURFACES.has(surface)) return FALCON_PRODUCTS.find(item => item.id === "work")!;
  const match = FALCON_PRODUCTS.find(item => item.surface === surface);
  return match ?? FALCON_PRODUCTS[0];
}

export const WORK_PRODUCT_NAV: Array<{ id: ProductSurface; label: string }> = [
  { id: "work", label: "Overview" },
  { id: "missions", label: "Missions" },
  { id: "runs", label: "Runs" },
  { id: "live-view", label: "Live View" },
  { id: "decisions", label: "Decisions" },
  { id: "proof", label: "Proof" },
  { id: "routines", label: "Routines" },
];
