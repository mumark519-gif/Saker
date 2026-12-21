import { api } from "../lib/api";

export type SakerExtension = {
  id: string;
  name: string;
  version?: string;
  publisher?: string;
  description: string;
  category?: string;
  requires?: string | null;
  permissions?: string[];
  contributes?: Record<string, unknown>;
  enabled?: boolean;
  builtin?: boolean;
  /** "open-vsx" for extensions from the VS Code marketplace. */
  source?: string;
  /** What carried over, e.g. "2 themes, snippets for typescript". */
  uses?: string;
  /** Its own code only runs in VS Code; the rest works here. */
  partial?: boolean;
};


export async function fetchExtensionCatalog(q = ""): Promise<SakerExtension[]> {
  const res = await api.extensionCatalog(q);
  return (res.items || []).map((i) => ({
    id: String(i.id),
    name: String(i.name || i.id),
    version: i.version ? String(i.version) : undefined,
    publisher: i.publisher ? String(i.publisher) : undefined,
    description: String(i.description || ""),
    category: i.category ? String(i.category) : "Other",
    requires: i.requires ? String(i.requires) : null,
    contributes: (i.contributes as Record<string, unknown>) || {},
    permissions: Array.isArray(i.permissions) ? (i.permissions as string[]) : [],
  }));
}

export async function fetchInstalledExtensions(): Promise<{
  extensions: SakerExtension[];
  runtime: Record<string, unknown>;
}> {
  const res = await api.extensionsInstalled();
  const extensions = (res.extensions || []).map((e) => ({
    id: String(e.id),
    name: String(e.name || e.id),
    version: e.version ? String(e.version) : undefined,
    publisher: e.publisher ? String(e.publisher) : undefined,
    description: String(e.description || ""),
    category: e.category ? String(e.category) : "Other",
    requires: e.requires ? String(e.requires) : null,
    enabled: e.enabled !== false,
    contributes: (e.contributes as Record<string, unknown>) || {},
    source: e.source ? String(e.source) : undefined,
    uses: e.uses ? String(e.uses) : undefined,
    partial: Boolean(e.partial),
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

export type ExtensionRuntime = {
  themes?: import("./monacoThemes").ExtensionTheme[];
  snippets?: import("./monacoThemes").SnippetGroup[];
  lsp?: unknown[];
  languages?: { id: string; extensions?: string[]; aliases?: string[] }[];
};
