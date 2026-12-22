declare module "monaco-editor/editor/contrib/documentSymbols/browser/outlineModel" {
  export const OutlineModel: { create(registry: unknown, model: unknown, token: unknown): Promise<{ getTopLevelSymbols(): any[] }> };
}
declare module "monaco-editor/editor/standalone/browser/standaloneServices" { export const StandaloneServices: { get(id: any): any } }
declare module "monaco-editor/editor/common/services/languageFeatures" { export const ILanguageFeaturesService: any }
declare module "monaco-vim" { export function initVimMode(editor: any, statusbar?: HTMLElement | null): { dispose(): void } }
