import { api } from "../lib/api";

export type KernelExtension = {
  id: string;
  name: string;
  version?: string;
  publisher?: string;
  description: string;
  category?: string;
  permissions?: string[];
  contributes?: Record<string, unknown>;
  enabled?: boolean;
  builtin?: boolean;
};

/** @deprecated local catalog — prefer API catalog from extension host */
export const EXTENSION_CATALOG: KernelExtension[] = [];

export async function fetchExtensionCatalog(q = ""): Promise<KernelExtension[]> {
  const res = await api.extensionCatalog(q);
  return (res.items || []).map((i) => ({
    id: String(i.id),
    name: String(i.name || i.id),
    version: i.version ? String(i.version) : undefined,
    publisher: i.publisher ? String(i.publisher) : undefined,
    description: String(i.description || ""),
    contributes: (i.contributes as Record<string, unknown>) || {},
    permissions: Array.isArray(i.permissions) ? (i.permissions as string[]) : [],
  }));
}

export async function fetchInstalledExtensions(): Promise<{
  extensions: KernelExtension[];
  runtime: Record<string, unknown>;
}> {
  const res = await api.extensionsInstalled();
  const extensions = (res.extensions || []).map((e) => ({
    id: String(e.id),
    name: String(e.name || e.id),
    version: e.version ? String(e.version) : undefined,
    description: String(e.description || ""),
    enabled: e.enabled !== false,
    contributes: (e.contributes as Record<string, unknown>) || {},
  }));
  return { extensions, runtime: res.runtime || {} };
}

export async function installExtension(id: string) {
  return api.installExtension(id);
}

export async function uninstallExtension(id: string) {
  return api.uninstallExtension(id);
}

export async function setExtensionEnabled(id: string, enabled: boolean) {
  return api.enableExtension(id, enabled);
}

/** Apply theme CSS variables from installed extension contributions. */
export function applyThemeContributions(runtime: Record<string, unknown>) {
  const themes = (runtime.themes as { id?: string; colors?: Record<string, string> }[]) || [];
  const root = document.documentElement;
  for (const theme of themes) {
    const colors = theme.colors || {};
    for (const [k, v] of Object.entries(colors)) {
      if (typeof v === "string") root.style.setProperty(`--kernel-ext-${k}`, v);
    }
  }
}

/** Legacy localStorage helpers kept for migration only — do not use for marketplace. */
const KEY = "kernel_ide_extensions";

export function loadEnabledExtensions(): Record<string, boolean> {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) return JSON.parse(raw) as Record<string, boolean>;
  } catch {
    /* ignore */
  }
  return {};
}

export function saveEnabledExtensions(_map: Record<string, boolean>) {
  /* no-op: installs go through /api/extensions */
}
