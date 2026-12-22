// A language server for the editor: completion with auto-import, hover, go to definition, references, rename, quick
// fixes, formatting, outline and problems, over the Language Server Protocol. The server runs on this computer
// (Saker for desktop) or next to the project in the cloud; this file doesn't care which.
import type * as Monaco from "monaco-editor";
import { api, apiWebSocket } from "../lib/api";
import { languageFor, modelOf, pathOf, uriOf } from "./models";
import { findTools, hasNativeTools, startTool, type Channel } from "./native";
import { toolsFor, type LanguageTools } from "./languageServers";

type M = typeof Monaco;
type Pos = { line: number; character: number };
type LRange = { start: Pos; end: Pos };
type Loc = { uri?: string; range?: LRange; targetUri?: string; targetSelectionRange?: LRange; targetRange?: LRange };
type TextEdit = { range: LRange; newText: string };
type WorkspaceEdit = { changes?: Record<string, TextEdit[]>; documentChanges?: { textDocument?: { uri: string }; edits?: TextEdit[]; kind?: string }[] };

export type LspProblem = { path: string; line: number; column: number; severity: "error" | "warning" | "info" | "hint"; message: string; source?: string; code?: string };
const SEVERITY = ["error", "error", "warning", "info", "hint"] as const;

/** A folder's address the way language servers write it (file:///c%3A/Users/me/app on Windows). */
export function folderUri(path: string): string {
  const p = path.replace(/^\\\\\?\\/, "").replace(/\\/g, "/").replace(/\/+$/, "");
  return `file://${p.startsWith("/") ? "" : "/"}${p.split("/").map((s) => encodeURIComponent(s)).join("/")}`;
}
/** Servers differ in how they escape and which case a drive letter has, so addresses are compared in one form. */
const plain = (uri: string) => {
  let u = uri;
  try { u = decodeURIComponent(uri); } catch { /* keep it */ }
  return u.replace(/^file:\/\/\/([A-Za-z]):/, (_, d: string) => `file:///${d.toLowerCase()}:`);
};
export function relativeTo(rootUri: string, uri: string): string | null {
  const root = plain(rootUri).replace(/\/$/, ""), u = plain(uri);
  return u.startsWith(`${root}/`) ? u.slice(root.length + 1) : null;
}

const toRange = (r: LRange) => ({ startLineNumber: r.start.line + 1, startColumn: r.start.character + 1, endLineNumber: r.end.line + 1, endColumn: r.end.character + 1 });
const fromRange = (r: Monaco.IRange): LRange => ({ start: { line: r.startLineNumber - 1, character: r.startColumn - 1 }, end: { line: r.endLineNumber - 1, character: r.endColumn - 1 } });
const fromPos = (p: Monaco.IPosition): Pos => ({ line: p.lineNumber - 1, character: p.column - 1 });
const markdown = (c: unknown): { value: string }[] => {
  const one = (x: any): string => (typeof x === "string" ? x : x?.language ? `\`\`\`${x.language}\n${x.value}\n\`\`\`` : x?.value || "");
  return (Array.isArray(c) ? c : [c]).map(one).filter(Boolean).map((value) => ({ value }));
};

export type LspHost = {
  monaco: M;
  /** Problems per file, for files that aren't open too. */
  onProblems: (path: string, problems: LspProblem[]) => void;
  /** Change files that aren't open (a rename across the project). */
  onEditFiles: (edits: { path: string; edits: { range: Monaco.IRange; text: string }[] }[]) => Promise<void>;
  /** Imports can't be checked in the cloud for folders on the person's computer. */
  ignore?: (p: LspProblem) => boolean;
};

export class LspClient {
  private nextId = 1;
  private pending = new Map<number, { resolve: (v: any) => void; reject: (e: Error) => void }>();
  private off: Monaco.IDisposable[] = [];
  private versions = new Map<string, number>();
  private can: Record<string, any> = {};
  private timers = new Map<string, number>();
  private closed = false;
  onStop: (why: string) => void = () => undefined;

  constructor(private channel: Channel, private rootUri: string, private tools: LanguageTools, private host: LspHost) {
    channel.onMessage = (m) => this.receive(m);
    channel.onClose = (why) => { if (!this.closed) { this.dispose(); this.onStop(why); } };
  }

  private uri(path: string) { return `${this.rootUri.replace(/\/$/, "")}/${path.split("/").map(encodeURIComponent).join("/")}`; }
  private request(method: string, params: unknown, ms = 15000): Promise<any> {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.channel.send({ jsonrpc: "2.0", id, method, params });
      window.setTimeout(() => { if (this.pending.delete(id)) reject(new Error(`${method} took too long`)); }, ms);
    });
  }
  private notify(method: string, params: unknown) { this.channel.send({ jsonrpc: "2.0", method, params }); }

  private receive(m: any) {
    if (m.id != null && m.method) { void this.answer(m); return; }
    if (m.id != null) {
      const p = this.pending.get(m.id);
      this.pending.delete(m.id);
      if (m.error) p?.reject(new Error(m.error.message || "failed")); else p?.resolve(m.result);
      return;
    }
    if (m.method === "textDocument/publishDiagnostics") this.diagnostics(m.params);
  }

  /** What the server asks of the editor. */
  private async answer(m: any) {
    let result: unknown = null;
    if (m.method === "workspace/configuration") {
      result = (m.params?.items || []).map((i: { section?: string }) => (i.section || "").split(".").filter(Boolean)
        .reduce((o: any, k: string) => o?.[k], this.tools.settings || {}) ?? null);
    } else if (m.method === "workspace/applyEdit") {
      await this.apply(m.params?.edit);
      result = { applied: true };
    } else if (m.method === "workspace/workspaceFolders") result = [{ uri: this.rootUri, name: "project" }];
    this.channel.send({ jsonrpc: "2.0", id: m.id, result });
  }

  private diagnostics(params: { uri: string; diagnostics: any[] }) {
    const path = relativeTo(this.rootUri, params.uri);
    if (!path) return;
    const { monaco } = this.host;
    const list = (params.diagnostics || []).map((d) => ({
      path, line: (d.range?.start?.line ?? 0) + 1, column: (d.range?.start?.character ?? 0) + 1, severity: SEVERITY[d.severity || 1] || "info",
      message: String(d.message || ""), source: d.source, code: d.code != null ? String(d.code) : undefined, d,
    })).filter((p) => !this.host.ignore?.(p));
    const model = modelOf(monaco, path);
    if (model) {
      const S = monaco.MarkerSeverity;
      monaco.editor.setModelMarkers(model, "language-server", list.map(({ d, ...p }) => ({
        ...toRange(d.range), message: p.message, source: p.source, code: p.code, tags: d.tags,
        severity: p.severity === "error" ? S.Error : p.severity === "warning" ? S.Warning : p.severity === "info" ? S.Info : S.Hint,
      })));
    }
    this.host.onProblems(path, list.map(({ d: _d, ...p }) => p));
  }

  async start() {
    const init = await this.request("initialize", {
      processId: null, clientInfo: { name: "Saker Editor" }, rootUri: this.rootUri, workspaceFolders: [{ uri: this.rootUri, name: "project" }],
      initializationOptions: this.tools.name === "TypeScript" ? { preferences: { includeCompletionsForModuleExports: true, includePackageJsonAutoImports: "auto" } } : {},
      capabilities: {
        workspace: { applyEdit: true, configuration: true, workspaceFolders: true, workspaceEdit: { documentChanges: true }, didChangeWatchedFiles: { dynamicRegistration: false } },
        textDocument: {
          synchronization: { didSave: true },
          completion: { contextSupport: true, completionItem: { snippetSupport: true, documentationFormat: ["markdown", "plaintext"], resolveSupport: { properties: ["documentation", "detail", "additionalTextEdits"] }, insertReplaceSupport: false, labelDetailsSupport: true } },
          hover: { contentFormat: ["markdown", "plaintext"] }, signatureHelp: { signatureInformation: { documentationFormat: ["markdown", "plaintext"], parameterInformation: { labelOffsetSupport: true } } },
          definition: { linkSupport: true }, typeDefinition: { linkSupport: true }, implementation: { linkSupport: true }, references: {}, documentHighlight: {},
          documentSymbol: { hierarchicalDocumentSymbolSupport: true }, rename: { prepareSupport: false }, formatting: {}, rangeFormatting: {},
          codeAction: { codeActionLiteralSupport: { codeActionKind: { valueSet: ["quickfix", "refactor", "source", "source.organizeImports"] } }, resolveSupport: { properties: ["edit"] } },
          inlayHint: {}, publishDiagnostics: { tagSupport: { valueSet: [1, 2] } },
        },
        window: { workDoneProgress: false },
      },
    }, 60000);
    this.can = init?.capabilities || {};
    this.notify("initialized", {});
    if (this.tools.settings) this.notify("workspace/didChangeConfiguration", { settings: this.tools.settings });
    const { monaco } = this.host;
    const mine = (m: Monaco.editor.ITextModel) => m.uri.scheme === "file" && this.tools.ids.includes(m.getLanguageId());
    const watch = (m: Monaco.editor.ITextModel) => {
      if (!mine(m)) return;
      this.open(m);
      const sub = m.onDidChangeContent(() => {
        const key = m.uri.toString();
        window.clearTimeout(this.timers.get(key));
        this.timers.set(key, window.setTimeout(() => this.flush(m), 250));
      });
      this.off.push(sub, m.onWillDispose(() => { sub.dispose(); this.close(m); }));
    };
    monaco.editor.getModels().forEach(watch);
    this.off.push(monaco.editor.onDidCreateModel(watch));
    for (const id of this.tools.ids) this.provide(id);
  }

  private open(m: Monaco.editor.ITextModel) {
    const uri = this.uri(pathOf(m.uri));
    this.versions.set(uri, 1);
    const ext = m.uri.path.split(".").pop();
    const languageId = ext === "tsx" ? "typescriptreact" : ext === "jsx" ? "javascriptreact" : m.getLanguageId() === "shell" ? "shellscript" : m.getLanguageId();
    this.notify("textDocument/didOpen", { textDocument: { uri, languageId, version: 1, text: m.getValue() } });
  }
  /** Send waiting changes now, so an answer is never about old text. */
  private flush(m: Monaco.editor.ITextModel) {
    const key = m.uri.toString();
    if (!this.timers.has(key)) return;
    window.clearTimeout(this.timers.get(key));
    this.timers.delete(key);
    if (m.isDisposed()) return;
    const uri = this.uri(pathOf(m.uri)), version = (this.versions.get(uri) || 1) + 1;
    this.versions.set(uri, version);
    this.notify("textDocument/didChange", { textDocument: { uri, version }, contentChanges: [{ text: m.getValue() }] });
  }
  private close(m: Monaco.editor.ITextModel) {
    this.timers.delete(m.uri.toString());
    this.notify("textDocument/didClose", { textDocument: { uri: this.uri(pathOf(m.uri)) } });
  }
  saved(path: string) {
    const m = modelOf(this.host.monaco, path);
    if (m && this.tools.ids.includes(m.getLanguageId())) { this.flush(m); this.notify("textDocument/didSave", { textDocument: { uri: this.uri(path) }, text: m.getValue() }); }
  }
  /** Files changed on disk (a branch switch, the agent, another program). */
  changedOnDisk(paths: string[]) {
    this.notify("workspace/didChangeWatchedFiles", { changes: paths.slice(0, 500).map((p) => ({ uri: this.uri(p), type: 2 })) });
  }

  private ask(m: Monaco.editor.ITextModel, method: string, params: object = {}) {
    this.flush(m);
    return this.request(`textDocument/${method}`, { textDocument: { uri: this.uri(pathOf(m.uri)) }, ...params }).catch(() => null);
  }
  private locations(result: Loc | Loc[] | null): Monaco.languages.Location[] {
    return (Array.isArray(result) ? result : result ? [result] : []).flatMap((l) => {
      const uri = l.targetUri || l.uri, range = l.targetSelectionRange || l.targetRange || l.range;
      if (!uri || !range) return [];
      const path = relativeTo(this.rootUri, uri);
      return [{ uri: path ? uriOf(this.host.monaco, path) : this.host.monaco.Uri.parse(uri), range: toRange(range) }];
    });
  }
  private split(edit: WorkspaceEdit | null | undefined) {
    const by = new Map<string, TextEdit[]>();
    for (const [uri, e] of Object.entries(edit?.changes || {})) by.set(uri, e);
    for (const d of edit?.documentChanges || []) if (d.textDocument && d.edits) by.set(d.textDocument.uri, [...(by.get(d.textDocument.uri) || []), ...d.edits]);
    return [...by].flatMap(([uri, edits]) => { const path = relativeTo(this.rootUri, uri); return path ? [{ path, edits: edits.map((e) => ({ range: toRange(e.range), text: e.newText })) }] : []; });
  }
  private async apply(edit: WorkspaceEdit | null | undefined) { await this.host.onEditFiles(this.split(edit)); }

  private provide(id: string) {
    const { monaco } = this.host, L = monaco.languages, can = this.can;
    const add = (d: Monaco.IDisposable) => this.off.push(d);
    if (can.completionProvider) add(L.registerCompletionItemProvider(id, {
      triggerCharacters: can.completionProvider.triggerCharacters,
      provideCompletionItems: async (m, p, ctx) => {
        const r = await this.ask(m, "completion", { position: fromPos(p), context: { triggerKind: ctx.triggerKind + 1, triggerCharacter: ctx.triggerCharacter } });
        const items: any[] = Array.isArray(r) ? r : r?.items || [];
        const word = m.getWordUntilPosition(p);
        const range = { startLineNumber: p.lineNumber, endLineNumber: p.lineNumber, startColumn: word.startColumn, endColumn: word.endColumn };
        return { incomplete: !!r?.isIncomplete, suggestions: items.slice(0, 1000).map((i) => ({
          label: i.labelDetails ? { label: i.label, detail: i.labelDetails.detail, description: i.labelDetails.description } : i.label,
          kind: KIND[i.kind] ?? L.CompletionItemKind.Text, detail: i.detail, documentation: markdown(i.documentation)[0],
          insertText: i.textEdit?.newText ?? i.insertText ?? i.label, range: i.textEdit?.range ? toRange(i.textEdit.range) : range,
          insertTextRules: i.insertTextFormat === 2 ? L.CompletionItemInsertTextRule.InsertAsSnippet : undefined, tags: i.tags,
          sortText: i.sortText, filterText: i.filterText, preselect: i.preselect, commitCharacters: i.commitCharacters,
          additionalTextEdits: i.additionalTextEdits?.map((e: TextEdit) => ({ range: toRange(e.range), text: e.newText })), raw: i,
        })) } as Monaco.languages.CompletionList;
      },
      resolveCompletionItem: async (item) => {
        const raw = (item as any).raw;
        if (!raw || !can.completionProvider.resolveProvider) return item;
        const r = await this.request("completionItem/resolve", raw, 3000).catch(() => null);
        if (!r) return item;
        return { ...item, detail: r.detail || item.detail, documentation: markdown(r.documentation)[0] || item.documentation,
          additionalTextEdits: r.additionalTextEdits?.map((e: TextEdit) => ({ range: toRange(e.range), text: e.newText })) || item.additionalTextEdits };
      },
    }));
    const KIND = [0, 18, 0, 1, 2, 3, 4, 5, 7, 8, 9, 12, 13, 15, 17, 28, 19, 20, 21, 23, 16, 14, 6, 10, 11, 24] as number[];
    if (can.hoverProvider) add(L.registerHoverProvider(id, { provideHover: async (m, p) => {
      const r = await this.ask(m, "hover", { position: fromPos(p) });
      const contents = r ? markdown(r.contents) : [];
      return contents.length ? { contents, range: r.range ? toRange(r.range) : undefined } : null;
    } }));
    if (can.signatureHelpProvider) add(L.registerSignatureHelpProvider(id, {
      signatureHelpTriggerCharacters: can.signatureHelpProvider.triggerCharacters, signatureHelpRetriggerCharacters: can.signatureHelpProvider.retriggerCharacters,
      provideSignatureHelp: async (m, p) => {
        const r = await this.ask(m, "signatureHelp", { position: fromPos(p) });
        if (!r?.signatures?.length) return null;
        return { dispose: () => undefined, value: { activeSignature: r.activeSignature || 0, activeParameter: r.activeParameter || 0,
          signatures: r.signatures.map((s: any) => ({ label: s.label, documentation: markdown(s.documentation)[0], parameters: (s.parameters || []).map((x: any) => ({ label: x.label, documentation: markdown(x.documentation)[0] })) })) } };
      },
    }));
    if (can.definitionProvider) add(L.registerDefinitionProvider(id, { provideDefinition: async (m, p) => this.locations(await this.ask(m, "definition", { position: fromPos(p) })) }));
    if (can.typeDefinitionProvider) add(L.registerTypeDefinitionProvider(id, { provideTypeDefinition: async (m, p) => this.locations(await this.ask(m, "typeDefinition", { position: fromPos(p) })) }));
    if (can.implementationProvider) add(L.registerImplementationProvider(id, { provideImplementation: async (m, p) => this.locations(await this.ask(m, "implementation", { position: fromPos(p) })) }));
    if (can.referencesProvider) add(L.registerReferenceProvider(id, { provideReferences: async (m, p) => this.locations(await this.ask(m, "references", { position: fromPos(p), context: { includeDeclaration: true } })) }));
    if (can.documentHighlightProvider) add(L.registerDocumentHighlightProvider(id, { provideDocumentHighlights: async (m, p) => ((await this.ask(m, "documentHighlight", { position: fromPos(p) })) || []).map((h: any) => ({ range: toRange(h.range), kind: (h.kind || 1) - 1 })) }));
    if (can.renameProvider) add(L.registerRenameProvider(id, { provideRenameEdits: async (m, p, newName) => {
      this.flush(m);
      let edit: WorkspaceEdit;
      try { edit = await this.request("textDocument/rename", { textDocument: { uri: this.uri(pathOf(m.uri)) }, position: fromPos(p), newName }); }
      catch (e) { return { edits: [], rejectReason: e instanceof Error ? e.message : "Couldn't rename this." }; }
      const files = this.split(edit);
      if (!files.length) return { edits: [], rejectReason: "Nothing here can be renamed." };
      // Monaco only edits open files; the rest are changed on disk.
      const closed = files.filter((f) => !modelOf(monaco, f.path));
      if (closed.length) await this.host.onEditFiles(closed);
      return { edits: files.filter((f) => !closed.includes(f)).flatMap((f) => f.edits.map((textEdit) => ({ resource: uriOf(monaco, f.path), versionId: undefined, textEdit }))) };
    } }));
    if (can.documentFormattingProvider) add(L.registerDocumentFormattingEditProvider(id, { displayName: this.tools.name, provideDocumentFormattingEdits: async (m, o) =>
      ((await this.ask(m, "formatting", { options: { tabSize: o.tabSize, insertSpaces: o.insertSpaces } })) || []).map((e: TextEdit) => ({ range: toRange(e.range), text: e.newText })) }));
    if (can.documentRangeFormattingProvider) add(L.registerDocumentRangeFormattingEditProvider(id, { provideDocumentRangeFormattingEdits: async (m, r, o) =>
      ((await this.ask(m, "rangeFormatting", { range: fromRange(r), options: { tabSize: o.tabSize, insertSpaces: o.insertSpaces } })) || []).map((e: TextEdit) => ({ range: toRange(e.range), text: e.newText })) }));
    if (can.documentSymbolProvider) add(L.registerDocumentSymbolProvider(id, { displayName: this.tools.name, provideDocumentSymbols: async (m) => {
      const map = (s: any): Monaco.languages.DocumentSymbol => ({ name: s.name || "(unnamed)", detail: s.detail || "", kind: (s.kind || 1) - 1, tags: s.tags || [], range: toRange(s.range || s.location.range), selectionRange: toRange(s.selectionRange || s.location.range), children: s.children?.map(map) });
      return ((await this.ask(m, "documentSymbol")) || []).map(map);
    } }));
    if (can.codeActionProvider) add(L.registerCodeActionProvider(id, {
      provideCodeActions: async (m, range, ctx) => {
        const diagnostics = ctx.markers.map((k) => ({ range: fromRange(k), message: k.message, code: Number(k.code) || k.code, source: k.source, severity: k.severity === 8 ? 1 : k.severity === 4 ? 2 : 3 }));
        const r: any[] = (await this.ask(m, "codeAction", { range: fromRange(range), context: { diagnostics, only: ctx.only ? [ctx.only] : undefined } })) || [];
        return { dispose: () => undefined, actions: r.filter((a) => !a.disabled).map((a) => ({ title: a.title, kind: a.kind || "quickfix", isPreferred: a.isPreferred, diagnostics: ctx.markers.filter((k) => a.diagnostics?.some((d: any) => d.message === k.message)),
          command: { id: RUN_ACTION, title: a.title, arguments: [() => this.run(a)] } })) };
      },
    }));
    if (can.inlayHintProvider) add(L.registerInlayHintsProvider(id, { provideInlayHints: async (m, range) => {
      const r: any[] = (await this.ask(m, "inlayHint", { range: fromRange(range) })) || [];
      return { dispose: () => undefined, hints: r.map((h) => ({ position: { lineNumber: h.position.line + 1, column: h.position.character + 1 }, label: Array.isArray(h.label) ? h.label.map((x: any) => x.value).join("") : h.label, kind: h.kind, paddingLeft: h.paddingLeft, paddingRight: h.paddingRight })) };
    } }));
  }

  private async run(action: any) {
    let a = action;
    if (!a.edit && !a.command && this.can.codeActionProvider?.resolveProvider) a = await this.request("codeAction/resolve", a).catch(() => a);
    if (a.edit) await this.apply(a.edit);
    const command = typeof a.command === "string" ? a : a.command;
    if (command) await this.request("workspace/executeCommand", { command: command.command, arguments: command.arguments }).catch(() => undefined);
  }

  dispose() {
    if (this.closed) return;
    this.closed = true;
    this.off.forEach((d) => d.dispose());
    this.timers.forEach((t) => window.clearTimeout(t));
    this.pending.forEach((p) => p.reject(new Error("stopped")));
    this.pending.clear();
    for (const m of this.host.monaco.editor.getModels()) this.host.monaco.editor.setModelMarkers(m, "language-server", []);
    this.notify("exit", null);
    window.setTimeout(() => this.channel.close(), 100);
  }
}

/** The command a chosen quick fix runs; registered once by the workspace. */
export const RUN_ACTION = "saker.runCodeAction";

/** A language server running beside the project in the cloud. */
async function cloudChannel(projectId: string, languageId: string): Promise<{ channel: Channel; rootUri: string }> {
  const session = await api.startLspSession({ project_id: projectId, language_id: languageId, client_init: true });
  const ws = apiWebSocket(session.ws_path);
  const channel: Channel = {
    send: (m) => { if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(m)); },
    close: () => { ws.close(); void api.stopLspSession(session.id).catch(() => undefined); }, onMessage: () => undefined, onClose: () => undefined,
  };
  const rootUri = await new Promise<string>((resolve, reject) => {
    const timer = window.setTimeout(() => reject(new Error("The language server didn't answer.")), 10000);
    ws.onmessage = (ev) => {
      const m = JSON.parse(String(ev.data));
      if (m.type === "ready") { window.clearTimeout(timer); resolve(String(m.root_uri)); } else channel.onMessage(m);
    };
    ws.onclose = () => { window.clearTimeout(timer); reject(new Error("The language server closed.")); channel.onClose(""); };
  });
  return { channel, rootUri };
}

export type LspState = "starting" | "ready" | "missing" | "stopped" | "none";

/** Starts one server per language when a file of that language first opens, and keeps it while the project is open. */
export class LanguageServers {
  private clients = new Map<string, Promise<LspClient | null>>();
  private live = new Map<string, LspClient>();
  readonly states = new Map<string, LspState>();
  private cloud: Promise<Record<string, boolean>> | null = null;
  constructor(private o: LspHost & { projectId: string; localPath: string | null; onState: () => void }) {}

  private set(name: string, s: LspState) { this.states.set(name, s); this.o.onState(); }
  stateFor(languageId: string): LspState { const t = toolsFor(languageId); return t ? this.states.get(t.name) || "none" : "none"; }

  ensure(path: string) {
    const id = languageFor(this.o.monaco, path), tools = toolsFor(id);
    if (!tools || this.clients.has(tools.name)) return;
    this.clients.set(tools.name, this.begin(tools, id));
  }
  /** Look again, after the person installed one. */
  retry(languageId: string) {
    const t = toolsFor(languageId);
    if (!t || this.live.has(t.name)) return;
    this.clients.delete(t.name);
    this.clients.set(t.name, this.begin(t, languageId));
  }

  private async begin(tools: LanguageTools, id: string): Promise<LspClient | null> {
    try {
      let channel: Channel, rootUri: string;
      if (this.o.localPath) {
        if (!(await hasNativeTools())) { this.set(tools.name, "none"); return null; } // apps before 1.4
        const found = await findTools(this.o.localPath, tools.servers.map((s) => s.program));
        const server = tools.servers.find((s) => found.includes(s.program));
        if (!server) { this.set(tools.name, "missing"); return null; }
        this.set(tools.name, "starting");
        channel = await startTool(this.o.localPath, server.program, server.args || []);
        rootUri = folderUri(this.o.localPath);
      } else {
        this.cloud ||= api.lspServers().then((r) => r.available || {}, () => ({}));
        if (!(await this.cloud)[id]) { this.set(tools.name, "missing"); return null; }
        this.set(tools.name, "starting");
        ({ channel, rootUri } = await cloudChannel(this.o.projectId, id));
      }
      const client = new LspClient(channel, rootUri, tools, this.o);
      client.onStop = () => { this.live.delete(tools.name); this.set(tools.name, "stopped"); };
      await client.start();
      this.live.set(tools.name, client);
      this.set(tools.name, "ready");
      return client;
    } catch {
      this.set(tools.name, "stopped");
      return null;
    }
  }

  saved(path: string) { this.live.forEach((c) => c.saved(path)); }
  changedOnDisk(paths: string[]) { this.live.forEach((c) => c.changedOnDisk(paths)); }
  dispose() { this.live.forEach((c) => c.dispose()); this.live.clear(); this.clients.clear(); }
}
