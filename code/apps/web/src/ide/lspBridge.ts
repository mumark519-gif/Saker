/**
 * Saker Code LSP bridge: WebSocket ↔ Monaco providers (completion, hover, definition)
 * + diagnostics for the Problems panel. Sends didOpen/didChange/didSave.
 */
import type { IDisposable, languages } from "monaco-editor";
import { api } from "../lib/api";
import type { IdeProblem } from "./ProblemsPanel";

type Pending = {
  resolve: (v: unknown) => void;
  reject: (e: Error) => void;
};

function severityFromDiag(sev: number | string | undefined): IdeProblem["severity"] {
  if (sev === 1 || sev === "Error") return "error";
  if (sev === 2 || sev === "Warning") return "warning";
  if (sev === 3 || sev === "Information") return "info";
  return "hint";
}

function langFromPath(path: string): string {
  if (path.endsWith(".py")) return "python";
  if (path.match(/\.(ts|tsx)$/)) return "typescript";
  if (path.match(/\.(js|jsx)$/)) return "javascript";
  if (path.endsWith(".rs")) return "rust";
  return "";
}

export class LspBridge {
  private ws: WebSocket | null = null;
  private sessionId: string | null = null;
  private rootUri = "";
  private languageId = "";
  private activePath = "";
  private nextId = 1;
  private pending = new Map<number, Pending>();
  private disposables: IDisposable[] = [];
  private versions = new Map<string, number>();
  private onProblems: ((p: IdeProblem[]) => void) | null = null;

  status(): string {
    if (!this.sessionId) return "LSP idle";
    return `LSP ${this.languageId} · ${this.sessionId.slice(0, 8)}`;
  }

  async start(
    projectId: string,
    path: string,
    content: string,
    monaco: typeof import("monaco-editor"),
    onProblems: (p: IdeProblem[]) => void,
  ): Promise<string> {
    await this.stop();
    this.onProblems = onProblems;
    this.activePath = path;
    const hint = langFromPath(path);
    const servers = await api.lspServers();
    const ready = Object.entries(servers.available || {})
      .filter(([, ok]) => ok)
      .map(([id]) => id);
    if (!ready.length) throw new Error("No language servers available on host");
    const languageId = ready.includes(hint) ? hint : ready[0];
    const session = await api.startLspSession({
      project_id: projectId,
      language_id: languageId,
      path,
    });
    this.sessionId = session.id;
    this.languageId = session.language_id;
    const proto = window.location.protocol === "https:" ? "wss" : "ws";
    await new Promise<void>((resolve, reject) => {
      const ws = new WebSocket(`${proto}://${window.location.host}${session.ws_path}`);
      this.ws = ws;
      const timer = window.setTimeout(() => reject(new Error("LSP ready timeout")), 8000);
      ws.onerror = () => {
        window.clearTimeout(timer);
        reject(new Error("LSP WebSocket failed"));
      };
      ws.onmessage = (ev) => {
        const raw = String(ev.data);
        this.handleMessage(raw);
        try {
          const msg = JSON.parse(raw) as { type?: string };
          if (msg.type === "ready") {
            window.clearTimeout(timer);
            resolve();
          }
        } catch {
          /* ignore */
        }
      };
      ws.onclose = () => {
        this.ws = null;
      };
    });
    const monacoLang = this.languageId === "javascript" ? "javascript" : this.languageId;
    this.registerProviders(monaco, monacoLang);
    this.didOpen(path, content);
    return this.languageId;
  }

  private handleMessage(raw: string) {
    let msg: Record<string, unknown>;
    try {
      msg = JSON.parse(raw);
    } catch {
      return;
    }
    if (msg.type === "ready") {
      this.rootUri = String(msg.root_uri || this.rootUri);
      this.languageId = String(msg.language_id || this.languageId);
      return;
    }
    const id = msg.id as number | undefined;
    if (id != null && this.pending.has(id)) {
      const p = this.pending.get(id)!;
      this.pending.delete(id);
      if (msg.error) p.reject(new Error(JSON.stringify(msg.error)));
      else p.resolve(msg.result);
      return;
    }
    if (msg.method === "textDocument/publishDiagnostics") {
      const params = (msg.params || {}) as {
        uri?: string;
        diagnostics?: {
          range?: { start?: { line?: number; character?: number } };
          severity?: number;
          message?: string;
          source?: string;
        }[];
      };
      const uri = String(params.uri || "");
      const diags = params.diagnostics || [];
      const next: IdeProblem[] = diags.map((d) => ({
        path: this.activePath || uri,
        line: (d.range?.start?.line ?? 0) + 1,
        column: (d.range?.start?.character ?? 0) + 1,
        severity: severityFromDiag(d.severity),
        message: d.message || "diagnostic",
        source: d.source || this.languageId,
      }));
      this.onProblems?.(
        next.length ? next : [{ path: this.activePath, line: 1, severity: "info", message: "No problems" }],
      );
    }
  }

  private send(payload: Record<string, unknown>) {
    this.ws?.send(JSON.stringify(payload));
  }

  private request(method: string, params: Record<string, unknown>): Promise<unknown> {
    const id = this.nextId++;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.send({ jsonrpc: "2.0", id, method, params });
      window.setTimeout(() => {
        if (this.pending.has(id)) {
          this.pending.delete(id);
          reject(new Error(`LSP timeout: ${method}`));
        }
      }, 12000);
    });
  }

  private notify(method: string, params: Record<string, unknown>) {
    this.send({ jsonrpc: "2.0", method, params });
  }

  private fileUri(path: string): string {
    const rel = path.replace(/\\/g, "/").replace(/^\//, "");
    if (this.rootUri) return `${this.rootUri.replace(/\/$/, "")}/${rel}`;
    return `file:///${rel}`;
  }

  didOpen(path: string, text: string) {
    this.activePath = path;
    const uri = this.fileUri(path);
    this.versions.set(uri, 1);
    this.notify("textDocument/didOpen", {
      textDocument: {
        uri,
        languageId: this.languageId === "javascript" ? "javascript" : this.languageId,
        version: 1,
        text,
      },
    });
  }

  didChange(path: string, text: string) {
    this.activePath = path;
    const uri = this.fileUri(path);
    const version = (this.versions.get(uri) || 1) + 1;
    this.versions.set(uri, version);
    this.notify("textDocument/didChange", {
      textDocument: { uri, version },
      contentChanges: [{ text }],
    });
  }

  didSave(path: string, text: string) {
    const uri = this.fileUri(path);
    this.notify("textDocument/didSave", { textDocument: { uri }, text });
  }

  private registerProviders(monaco: typeof import("monaco-editor"), languageId: string) {
    const bridge = this;
    const toRange = (r: { start: { line: number; character: number }; end: { line: number; character: number } }) => ({
      startLineNumber: r.start.line + 1,
      startColumn: r.start.character + 1,
      endLineNumber: r.end.line + 1,
      endColumn: r.end.character + 1,
    });

    this.disposables.push(
      monaco.languages.registerCompletionItemProvider(languageId, {
        triggerCharacters: [".", '"', "'", "/", "@"],
        provideCompletionItems: async (_model, position) => {
          try {
            const result = (await bridge.request("textDocument/completion", {
              textDocument: { uri: bridge.fileUri(bridge.activePath) },
              position: { line: position.lineNumber - 1, character: position.column - 1 },
            })) as
              | { items?: { label: string; insertText?: string; detail?: string }[] }
              | { label: string; insertText?: string; detail?: string }[]
              | null;
            const items = Array.isArray(result) ? result : result?.items || [];
            const range = {
              startLineNumber: position.lineNumber,
              startColumn: position.column,
              endLineNumber: position.lineNumber,
              endColumn: position.column,
            };
            return {
              suggestions: items.slice(0, 80).map((it, idx) => ({
                label: it.label,
                kind: monaco.languages.CompletionItemKind.Property,
                insertText: it.insertText || it.label,
                detail: it.detail,
                range,
                sortText: String(idx).padStart(4, "0"),
              })),
            };
          } catch {
            return { suggestions: [] };
          }
        },
      }),
    );

    this.disposables.push(
      monaco.languages.registerHoverProvider(languageId, {
        provideHover: async (_model, position) => {
          try {
            const result = (await bridge.request("textDocument/hover", {
              textDocument: { uri: bridge.fileUri(bridge.activePath) },
              position: { line: position.lineNumber - 1, character: position.column - 1 },
            })) as {
              contents?: { value?: string }[] | { value?: string } | string;
              range?: { start: { line: number; character: number }; end: { line: number; character: number } };
            } | null;
            if (!result) return null;
            let value = "";
            const c = result.contents;
            if (typeof c === "string") value = c;
            else if (Array.isArray(c)) value = c.map((x) => (typeof x === "string" ? x : x.value || "")).join("\n\n");
            else if (c && typeof c === "object") value = c.value || "";
            if (!value) return null;
            return { contents: [{ value }], range: result.range ? toRange(result.range) : undefined };
          } catch {
            return null;
          }
        },
      }),
    );

    this.disposables.push(
      monaco.languages.registerDefinitionProvider(languageId, {
        provideDefinition: async (_model, position) => {
          try {
            const result = await bridge.request("textDocument/definition", {
              textDocument: { uri: bridge.fileUri(bridge.activePath) },
              position: { line: position.lineNumber - 1, character: position.column - 1 },
            });
            const locs = Array.isArray(result) ? result : result ? [result] : [];
            return locs
              .map(
                (loc: {
                  uri?: string;
                  range?: { start: { line: number; character: number }; end: { line: number; character: number } };
                  targetUri?: string;
                  targetRange?: { start: { line: number; character: number }; end: { line: number; character: number } };
                }) => {
                  const uri = loc.targetUri || loc.uri || "";
                  const range = loc.targetRange || loc.range;
                  if (!uri || !range) return null;
                  return { uri: monaco.Uri.parse(uri), range: toRange(range) };
                },
              )
              .filter(Boolean) as languages.Location[];
          } catch {
            return [];
          }
        },
      }),
    );

    this.disposables.push(
      monaco.languages.registerReferenceProvider(languageId, {
        provideReferences: async (_model, position) => {
          try {
            const result = await bridge.request("textDocument/references", {
              textDocument: { uri: bridge.fileUri(bridge.activePath) },
              position: { line: position.lineNumber - 1, character: position.column - 1 },
              context: { includeDeclaration: true },
            });
            const locs = Array.isArray(result) ? result : [];
            return locs
              .map((loc: { uri?: string; range?: { start: { line: number; character: number }; end: { line: number; character: number } } }) => {
                if (!loc.uri || !loc.range) return null;
                return { uri: monaco.Uri.parse(loc.uri), range: toRange(loc.range) };
              })
              .filter(Boolean) as languages.Location[];
          } catch {
            return [];
          }
        },
      }),
    );

    this.disposables.push(
      monaco.languages.registerRenameProvider(languageId, {
        provideRenameEdits: async (_model, position, newName) => {
          try {
            const result = (await bridge.request("textDocument/rename", {
              textDocument: { uri: bridge.fileUri(bridge.activePath) },
              position: { line: position.lineNumber - 1, character: position.column - 1 },
              newName,
            })) as { changes?: Record<string, { range: { start: { line: number; character: number }; end: { line: number; character: number } }; newText: string }[]> } | null;
            if (!result?.changes) return null;
            const edits: languages.IWorkspaceTextEdit[] = [];
            for (const [uri, arr] of Object.entries(result.changes)) {
              for (const e of arr) {
                edits.push({
                  resource: monaco.Uri.parse(uri),
                  versionId: undefined,
                  textEdit: { range: toRange(e.range), text: e.newText },
                });
              }
            }
            return { edits };
          } catch {
            return null;
          }
        },
      }),
    );

    this.disposables.push(
      monaco.languages.registerDocumentFormattingEditProvider(languageId, {
        provideDocumentFormattingEdits: async (model) => {
          try {
            const result = (await bridge.request("textDocument/formatting", {
              textDocument: { uri: bridge.fileUri(bridge.activePath) },
              options: { tabSize: model.getOptions().tabSize, insertSpaces: model.getOptions().insertSpaces },
            })) as { range: { start: { line: number; character: number }; end: { line: number; character: number } }; newText: string }[] | null;
            if (!Array.isArray(result)) return [];
            return result.map((e) => ({ range: toRange(e.range), text: e.newText }));
          } catch {
            return [];
          }
        },
      }),
    );

    this.disposables.push(
      monaco.languages.registerDocumentSymbolProvider(languageId, {
        provideDocumentSymbols: async () => {
          try {
            const result = (await bridge.request("textDocument/documentSymbol", {
              textDocument: { uri: bridge.fileUri(bridge.activePath) },
            })) as
              | {
                  name: string;
                  kind: number;
                  range: { start: { line: number; character: number }; end: { line: number; character: number } };
                  selectionRange: { start: { line: number; character: number }; end: { line: number; character: number } };
                  children?: unknown[];
                }[]
              | null;
            if (!Array.isArray(result)) return [];
            return result.map((symbol) => ({
              name: symbol.name,
              kind: symbol.kind as languages.SymbolKind,
              detail: "",
              tags: [],
              range: toRange(symbol.range),
              selectionRange: toRange(symbol.selectionRange),
            }));
          } catch {
            return [];
          }
        },
      }),
    );
  }

  async formatDocument() {
    return this.request("textDocument/formatting", {
      textDocument: { uri: this.fileUri(this.activePath) },
      options: { tabSize: 2, insertSpaces: true },
    });
  }

  async stop() {
    for (const d of this.disposables) d.dispose();
    this.disposables = [];
    this.pending.clear();
    if (this.sessionId) {
      await api.stopLspSession(this.sessionId).catch(() => undefined);
      this.sessionId = null;
    }
    this.ws?.close();
    this.ws = null;
  }
}

export const sharedLspBridge = new LspBridge();
