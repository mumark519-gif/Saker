import type * as Monaco from "monaco-editor";

// Saker's own editor themes, matched to the app's warm charcoal and warm light
// palettes, plus themes and snippets contributed by installed extensions.

type Rule = { token: string; foreground?: string; fontStyle?: string };
export type EditorThemeDef = { base: "vs" | "vs-dark"; inherit?: boolean; rules: Rule[]; colors: Record<string, string> };
export type ExtensionTheme = { id: string; label: string; type?: "dark" | "light"; cssVariables?: Record<string, string>; editor?: EditorThemeDef };
export type SnippetGroup = { languages: string[]; items: { prefix: string; label: string; body: string; description?: string }[] };

export type ColorThemeOption = { id: string; label: string; type: "dark" | "light"; monaco: string; css?: Record<string, string>; builtin: boolean };

const SAKER_DARK: EditorThemeDef = {
  base: "vs-dark",
  inherit: true,
  rules: [
    { token: "", foreground: "e8e6dc" },
    { token: "comment", foreground: "8a877d", fontStyle: "italic" },
    { token: "keyword", foreground: "e3a36b" },
    { token: "string", foreground: "b5c98a" },
    { token: "number", foreground: "f0b323" },
    { token: "regexp", foreground: "f0b323" },
    { token: "type", foreground: "8cc0d8" },
    { token: "type.identifier", foreground: "8cc0d8" },
    { token: "predefined", foreground: "d9b98a" },
    { token: "tag", foreground: "e3866b" },
    { token: "attribute.name", foreground: "d9b98a" },
    { token: "attribute.value", foreground: "b5c98a" },
    { token: "constant", foreground: "f0b323" },
    { token: "delimiter", foreground: "a8a59b" },
  ],
  colors: {
    "editor.background": "#262624",
    "editor.foreground": "#e8e6dc",
    "editorLineNumber.foreground": "#5f5d56",
    "editorLineNumber.activeForeground": "#c2c0b6",
    "editor.lineHighlightBackground": "#2c2b29",
    "editor.lineHighlightBorder": "#00000000",
    "editor.selectionBackground": "#4a3f2a",
    "editor.inactiveSelectionBackground": "#3a352b",
    "editorCursor.foreground": "#20b486",
    "editorIndentGuide.background1": "#34332f",
    "editorIndentGuide.activeBackground1": "#4a4943",
    "editorWhitespace.foreground": "#3a3935",
    "editorWidget.background": "#30302e",
    "editorWidget.border": "#45443f",
    "editorSuggestWidget.background": "#30302e",
    "editorSuggestWidget.border": "#45443f",
    "editorSuggestWidget.selectedBackground": "#3d3c38",
    "editorHoverWidget.background": "#30302e",
    "editorHoverWidget.border": "#45443f",
    "editorGutter.background": "#262624",
    "minimap.background": "#262624",
    "scrollbarSlider.background": "#45443f80",
    "scrollbarSlider.hoverBackground": "#5a5952a0",
    "editorBracketMatch.background": "#20b48622",
    "editorBracketMatch.border": "#20b48666",
    "diffEditor.insertedLineBackground": "#4fbf8a1c",
    "diffEditor.insertedTextBackground": "#4fbf8a30",
    "diffEditor.removedLineBackground": "#e06c5a1c",
    "diffEditor.removedTextBackground": "#e06c5a33",
    "diffEditor.diagonalFill": "#34332f",
    "diffEditorGutter.insertedLineBackground": "#4fbf8a1c",
    "diffEditorGutter.removedLineBackground": "#e06c5a1c",
    "diffEditor.unchangedRegionBackground": "#1f1e1d",
    "peekView.border": "#20b486",
    "peekViewEditor.background": "#1f1e1d",
    "peekViewResult.background": "#1f1e1d",
    "peekViewTitle.background": "#30302e",
    "focusBorder": "#20b48699",
    "list.activeSelectionBackground": "#3d3c38",
    "editorGhostText.foreground": "#8a877dcc",
  },
};

const SAKER_LIGHT: EditorThemeDef = {
  base: "vs",
  inherit: true,
  rules: [
    { token: "", foreground: "1f1e1d" },
    { token: "comment", foreground: "8c8a83", fontStyle: "italic" },
    { token: "keyword", foreground: "a1501f" },
    { token: "string", foreground: "3f7a3a" },
    { token: "number", foreground: "9a6a00" },
    { token: "type", foreground: "1f6aa6" },
    { token: "type.identifier", foreground: "1f6aa6" },
    { token: "tag", foreground: "b8322e" },
    { token: "attribute.name", foreground: "8a5a00" },
    { token: "delimiter", foreground: "6b6962" },
  ],
  colors: {
    "editor.background": "#fbfaf7",
    "editor.foreground": "#1f1e1d",
    "editorLineNumber.foreground": "#b3b0a6",
    "editorLineNumber.activeForeground": "#4f4d48",
    "editor.lineHighlightBackground": "#f3f1ea",
    "editor.lineHighlightBorder": "#00000000",
    "editor.selectionBackground": "#cdeadf",
    "editorCursor.foreground": "#16a074",
    "editorIndentGuide.background1": "#ebe8df",
    "editorWidget.background": "#ffffff",
    "editorWidget.border": "#e3e0d6",
    "editorSuggestWidget.background": "#ffffff",
    "editorSuggestWidget.selectedBackground": "#f1eee5",
    "editorGutter.background": "#fbfaf7",
    "minimap.background": "#fbfaf7",
    "diffEditor.insertedLineBackground": "#16a07418",
    "diffEditor.insertedTextBackground": "#16a0742e",
    "diffEditor.removedLineBackground": "#c0392b14",
    "diffEditor.removedTextBackground": "#c0392b2b",
    "diffEditor.unchangedRegionBackground": "#f3f1ea",
    "focusBorder": "#16a07499",
    "editorGhostText.foreground": "#8c8a83cc",
  },
};

export const BUILTIN_THEMES: ColorThemeOption[] = [
  { id: "saker-dark", label: "Saker dark", type: "dark", monaco: "saker-dark", builtin: true },
  { id: "saker-light", label: "Saker light", type: "light", monaco: "saker-light", builtin: true },
];

export function defineSakerThemes(monaco: typeof Monaco) {
  monaco.editor.defineTheme("saker-dark", SAKER_DARK as Monaco.editor.IStandaloneThemeData);
  monaco.editor.defineTheme("saker-light", SAKER_LIGHT as Monaco.editor.IStandaloneThemeData);
}

/** Register extension themes with Monaco and return them as selectable options. */
export function registerExtensionThemes(monaco: typeof Monaco | null, themes: ExtensionTheme[]): ColorThemeOption[] {
  const out: ColorThemeOption[] = [];
  for (const t of themes) {
    if (!t?.id) continue;
    const name = `ext-${t.id}`;
    if (monaco && t.editor) {
      try { monaco.editor.defineTheme(name, t.editor as Monaco.editor.IStandaloneThemeData); } catch { continue; }
    }
    out.push({ id: t.id, label: t.label || t.id, type: t.type === "light" ? "light" : "dark", monaco: t.editor ? name : t.type === "light" ? "saker-light" : "saker-dark", css: t.cssVariables, builtin: false });
  }
  return out;
}

let snippetDisposables: Monaco.IDisposable[] = [];

/** Register snippet completions from installed extensions; replaces any previous set. */
export function registerSnippets(monaco: typeof Monaco | null, groups: SnippetGroup[]) {
  snippetDisposables.forEach((d) => d.dispose());
  snippetDisposables = [];
  if (!monaco) return;
  const byLang = new Map<string, SnippetGroup["items"]>();
  for (const g of groups || []) {
    for (const lang of g.languages || []) byLang.set(lang, [...(byLang.get(lang) || []), ...(g.items || [])]);
  }
  for (const [lang, items] of byLang) {
    snippetDisposables.push(
      monaco.languages.registerCompletionItemProvider(lang, {
        provideCompletionItems: (model, position) => {
          const word = model.getWordUntilPosition(position);
          const range = { startLineNumber: position.lineNumber, endLineNumber: position.lineNumber, startColumn: word.startColumn, endColumn: word.endColumn };
          return {
            suggestions: items.map((s) => ({
              label: { label: s.prefix, description: s.label },
              kind: monaco.languages.CompletionItemKind.Snippet,
              insertText: s.body,
              insertTextRules: monaco.languages.CompletionItemInsertTextRule.InsertAsSnippet,
              documentation: s.description || s.label,
              detail: "Snippet",
              range,
            })),
          };
        },
      }),
    );
  }
}
