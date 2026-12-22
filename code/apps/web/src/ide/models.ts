import type * as Monaco from "monaco-editor";

// The text of every open file lives in one Monaco model per file. Both sides of a split editor, the language
// servers and "save" all use that one model, so they can't disagree, and undo history survives switching tabs.
type M = typeof Monaco;

export const uriOf = (monaco: M, path: string) => monaco.Uri.from({ scheme: "file", path: `/${path}` });
export const pathOf = (uri: { path: string }) => uri.path.replace(/^\//, "");

export function modelOf(monaco: M | null, path: string) {
  return monaco ? monaco.editor.getModel(uriOf(monaco, path)) : null;
}

/** Make the file's model, or bring the one that's there up to date with `text`. */
export function ensureModel(monaco: M, path: string, text: string) {
  const model = modelOf(monaco, path) || monaco.editor.createModel(text, languageFor(monaco, path), uriOf(monaco, path));
  setText(model, text);
  return model;
}

/** Replace only what differs, as one undo step, so the cursor, folds and undo history stay. */
export function setText(model: Monaco.editor.ITextModel, text: string) {
  const old = model.getValue();
  if (old === text) return;
  const wanted = text.replace(/\r\n/g, "\n"), now = old.replace(/\r\n/g, "\n");
  if (wanted === now) { model.setEOL(text.includes("\r\n") ? 1 : 0); return; }
  let a = 0;
  const max = Math.min(wanted.length, now.length);
  while (a < max && wanted[a] === now[a]) a++;
  let b = 0;
  while (b < max - a && wanted[wanted.length - 1 - b] === now[now.length - 1 - b]) b++;
  // Offsets above count \n as one character; the model may use \r\n, so go through line and column.
  const at = (offset: number) => {
    const before = now.slice(0, offset);
    const line = before.split("\n").length;
    return { lineNumber: line, column: offset - before.lastIndexOf("\n") };
  };
  const s = at(a), e = at(now.length - b);
  model.pushStackElement();
  model.pushEditOperations([], [{ range: { startLineNumber: s.lineNumber, startColumn: s.column, endLineNumber: e.lineNumber, endColumn: e.column }, text: wanted.slice(a, wanted.length - b) }], () => null);
  model.pushStackElement();
}

/** File names Monaco doesn't know by extension. */
const BY_NAME: Record<string, string> = {
  dockerfile: "dockerfile", ".env": "ini", ".gitignore": "ini", ".npmrc": "ini", ".editorconfig": "ini", ".prettierrc": "json", ".eslintrc": "json", ".babelrc": "json",
  "cargo.lock": "ini", "poetry.lock": "ini", "go.mod": "go", gemfile: "ruby", rakefile: "ruby", vagrantfile: "ruby", jenkinsfile: "java", "cmakelists.txt": "shell", makefile: "shell",
};
const BY_EXT: Record<string, string> = { toml: "ini", mts: "typescript", cts: "typescript", vue: "html", svelte: "html", astro: "html", zsh: "shell", fish: "shell", jsonc: "json", prisma: "graphql", tf: "hcl", ipynb: "json", properties: "ini", conf: "ini", gradle: "java" };

export function languageFor(monaco: M, path: string): string {
  const name = (path.split("/").pop() || "").toLowerCase();
  if (BY_NAME[name]) return BY_NAME[name];
  if (name.startsWith(".env")) return "ini";
  if (name.startsWith("dockerfile")) return "dockerfile";
  const known = monaco.languages.getLanguages();
  // The longest matching ending wins, so ".d.ts" or an extension's ".blade.php" beats ".ts" and ".php".
  let best = "", id = "";
  for (const l of known) for (const e of l.extensions || []) if (name.endsWith(e.toLowerCase()) && e.length > best.length) { best = e; id = l.id; }
  const ext = name.includes(".") ? name.split(".").pop()! : "";
  return id || BY_EXT[ext] || known.find((l) => l.filenames?.some((f) => f.toLowerCase() === name))?.id || "plaintext";
}

export function languageLabel(monaco: M | null, id: string): string {
  if (!id || id === "plaintext") return "Plain text";
  return monaco?.languages.getLanguages().find((l) => l.id === id)?.aliases?.[0] || id;
}

/** TypeScript and JavaScript without a language server: sensible defaults, and no false alarms about packages. */
export function setUpTypeScript(monaco: M) {
  const ts = monaco.typescript;
  for (const d of [ts.typescriptDefaults, ts.javascriptDefaults]) {
    d.setCompilerOptions({
      target: ts.ScriptTarget.ESNext, module: ts.ModuleKind.ESNext, moduleResolution: ts.ModuleResolutionKind.NodeJs, jsx: ts.JsxEmit.Preserve,
      allowJs: true, checkJs: false, allowNonTsExtensions: true, esModuleInterop: true, allowSyntheticDefaultImports: true, resolveJsonModule: true,
      isolatedModules: true, skipLibCheck: true, strict: d === ts.typescriptDefaults, noImplicitAny: false, experimentalDecorators: true, noEmit: true,
    });
    // Packages in node_modules aren't loaded here, so "cannot find module/name/type" would be wrong more often than right.
    d.setDiagnosticsOptions({ noSemanticValidation: false, noSyntaxValidation: false,
      diagnosticCodesToIgnore: [2307, 2503, 2580, 2582, 2584, 2591, 2593, 2688, 2792, 2875, 7016, 7026, 6133, 6192, 1259, 1192, 1378, 2686, 5097, 1375] });
    d.setEagerModelSync(true);
  }
}

/** With a real language server running, Monaco's own TypeScript steps aside. */
export function useBuiltInTypeScript(monaco: M, on: boolean) {
  const ts = monaco.typescript;
  for (const d of [ts.typescriptDefaults, ts.javascriptDefaults]) {
    d.setModeConfiguration({ completionItems: on, hovers: on, documentSymbols: on, definitions: on, references: on, documentHighlights: on, rename: on, diagnostics: on, documentRangeFormattingEdits: on, signatureHelp: on, onTypeFormattingEdits: on, codeActions: on, inlayHints: on });
  }
}

const TS_FILE = /\.(d\.ts|tsx?|jsx?|mjs|cjs|mts|cts)$/;

/** Give Monaco's TypeScript the project's other files, so imports, "go to definition" and auto-import work. */
export function shareProjectWithTypeScript(monaco: M, files: { path: string; content: string }[]) {
  const ts = monaco.typescript;
  const open = new Set(monaco.editor.getModels().map((m) => m.uri.toString()));
  const libs = files.filter((f) => TS_FILE.test(f.path)).map((f) => ({ filePath: uriOf(monaco, f.path).toString(), content: f.content })).filter((f) => !open.has(f.filePath));
  ts.typescriptDefaults.setExtraLibs(libs);
  ts.javascriptDefaults.setExtraLibs(libs);
}
export const isTsFile = (path: string) => TS_FILE.test(path);
