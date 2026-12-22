import type * as Monaco from "monaco-editor";
import { modelOf } from "./models";

// Prettier, loaded the first time something is formatted. It reads the project's own .prettierrc.
const PARSER: Record<string, string> = {
  js: "babel", jsx: "babel", mjs: "babel", cjs: "babel", ts: "typescript", tsx: "typescript", mts: "typescript", cts: "typescript", json: "json", jsonc: "json", json5: "json5",
  css: "css", scss: "scss", less: "less", html: "html", htm: "html", vue: "vue", md: "markdown", mdx: "mdx", yaml: "yaml", yml: "yaml", graphql: "graphql", gql: "graphql", hbs: "glimmer",
};
const parserFor = (path: string) => {
  const name = path.split("/").pop()!.toLowerCase();
  if (/^\.(prettierrc|eslintrc|babelrc|swcrc)$/.test(name)) return "json";
  return PARSER[name.split(".").pop() || ""];
};
export const canPrettier = (path: string) => !!parserFor(path);
export const PRETTIER_LANGUAGES = ["typescript", "javascript", "json", "css", "scss", "less", "html", "markdown", "mdx", "yaml", "graphql", "handlebars"];

export type PrettierConfig = Record<string, unknown> & { overrides?: { files: string | string[]; options: Record<string, unknown> }[] };

export async function prettify(path: string, text: string, config: PrettierConfig, fallback: { tabSize: number; insertSpaces: boolean }): Promise<string> {
  const parser = parserFor(path);
  if (!parser) return text;
  const [{ format }, ...plugins] = await Promise.all([
    import("prettier/standalone"), import("prettier/plugins/estree"), import("prettier/plugins/babel"), import("prettier/plugins/typescript"), import("prettier/plugins/postcss"),
    import("prettier/plugins/html"), import("prettier/plugins/markdown"), import("prettier/plugins/yaml"), import("prettier/plugins/graphql"), import("prettier/plugins/glimmer"),
  ]);
  const { overrides, plugins: _theirs, ...own } = config;
  const name = path.split("/").pop()!;
  const match = (glob: string) => new RegExp(`^${glob.replace(/[.+^$()|[\]\\]/g, "\\$&").replace(/\{([^}]*)\}/g, (_, a: string) => `(${a.split(",").join("|")})`).replace(/\*\*\//g, "§").replace(/\*/g, "[^/]*").replace(/§/g, "(.*/)?")}$`).test(glob.includes("/") ? path : name);
  const extra = (overrides || []).filter((o) => [o.files].flat().some(match)).map((o) => o.options);
  // A file that already uses its own style (tabs, single quotes) keeps it unless the project says otherwise.
  const options = Object.assign({ tabWidth: fallback.tabSize, useTabs: !fallback.insertSpaces }, own, ...extra);
  return format(text, { ...options, parser, filepath: path, plugins: plugins.map((p) => (p as { default?: unknown }).default || p) as never });
}

/** Read .prettierrc, .prettierrc.json, or "prettier" in package.json. */
export async function loadPrettierConfig(files: Set<string>, read: (p: string) => Promise<string>, parse: (t: string) => any): Promise<PrettierConfig> {
  for (const f of [".prettierrc", ".prettierrc.json"]) if (files.has(f)) {
    try { return parse(await read(f)); } catch { /* YAML or broken: fall through to defaults */ }
  }
  if (files.has("package.json")) try { const p = parse(await read("package.json")).prettier; if (p && typeof p === "object") return p; } catch { /* none */ }
  return {};
}

export function registerPrettier(monaco: typeof Monaco, config: () => PrettierConfig, onError: (m: string) => void): Monaco.IDisposable {
  return monaco.languages.registerDocumentFormattingEditProvider(PRETTIER_LANGUAGES, {
    displayName: "Prettier",
    provideDocumentFormattingEdits: async (m, o) => {
      const path = m.uri.path.slice(1);
      if (!canPrettier(path) || !modelOf(monaco, path)) return [];
      try { return [{ range: m.getFullModelRange(), text: await prettify(path, m.getValue(), config(), o) }]; }
      catch (e) { onError(`Can't format this file: ${(e instanceof Error ? e.message : String(e)).split("\n")[0]}`); return []; }
    },
  });
}
