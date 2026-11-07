import type { ProductSurface } from "../app/App";

export type SidebarScope = "chat" | "secondary";

/**
 * Product entry points (Falcon / Code / Work / Finance / News / Maps) live only
 * in the logo ProductSwitcher. Falcon AI "More" keeps platform capabilities.
 */
export const secondaryNavigationGroups: Array<{
  name: string;
  items: Array<{ id: ProductSurface; label: string; description: string }>;
}> = [
  {
    name: "Research & knowledge",
    items: [
      { id: "research", label: "Research", description: "Multi-source investigations" },
      { id: "files", label: "Files", description: "Uploaded documents" },
      { id: "knowledge", label: "Knowledge", description: "Searchable project sources" },
      { id: "memory", label: "Memory", description: "Review saved context" },
    ],
  },
  {
    name: "Build & connect",
    items: [
      { id: "agents", label: "Agents", description: "Specialized AI workers — also under Customize" },
      { id: "skills", label: "Skills", description: "Reusable capabilities" },
      { id: "connectors", label: "Connectors", description: "External services and data" },
      { id: "plugins", label: "Apps & plugins", description: "Extend Falcon" },
      { id: "multimodal", label: "Customize", description: "Skills, connectors, agents, media" },
    ],
  },
  {
    name: "Manage",
    items: [
      { id: "notifications", label: "Notifications", description: "Alerts and updates" },
      { id: "usage", label: "Usage", description: "Limits and consumption" },
      { id: "billing", label: "Billing", description: "Plans, payments and invoices" },
      { id: "security", label: "Security", description: "Account security and data controls" },
      { id: "settings", label: "Settings", description: "Configure your Falcon account" },
      { id: "api", label: "API & Developer", description: "Developer tools and API access" },
      { id: "workspace", label: "Workspace & Admin", description: "Team and workspace settings" },
      { id: "admin", label: "Platform administration", description: "Requires explicit platform administrator permission" },
    ],
  },
];

export function sidebarScope(surface: ProductSurface): SidebarScope {
  return surface === "chat" ? "chat" : "secondary";
}
