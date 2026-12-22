// The debugger, over the Debug Adapter Protocol, the way VS Code does it: the adapter runs on this computer.
import { findTools, hasNativeTools, startTool, type Channel } from "./native";

export type LaunchConfig = {
  name: string; type?: string; request?: string; program?: string; args?: string[]; cwd?: string; env?: Record<string, string>;
  stopOnEntry?: boolean; module?: string; runtimeExecutable?: string; runtimeArgs?: string[]; [k: string]: unknown;
};
export type Breakpoint = { line: number; condition?: string; logMessage?: string; off?: boolean; verified?: boolean };
export type Frame = { id: number; name: string; line: number; column: number; source?: { name?: string; path?: string }; presentationHint?: string };
export type Variable = { name: string; value: string; type?: string; variablesReference: number };
export type Scope = { name: string; variablesReference: number; expensive?: boolean };

type Adapter = { name: string; types: RegExp; programs: { program: string; args: string[]; needs?: string[] }[]; help: string; install?: string };
export const ADAPTERS: Record<string, Adapter> = {
  node: { name: "Node.js", types: /node|chrome|bun|tsx/, programs: [{ program: "node", args: ["@node-debug"] }], help: "Debugging JavaScript needs Node.js 22 or newer from nodejs.org." },
  python: { name: "Python", types: /python|debugpy/, programs: [{ program: "python3", args: ["-m", "debugpy.adapter"] }, { program: "python", args: ["-m", "debugpy.adapter"] }], help: "Debugging Python needs the debugpy package.", install: "python -m pip install debugpy" },
  go: { name: "Go", types: /^go$|delve/, programs: [{ program: "dlv", args: ["dap", "--listen=127.0.0.1:{port}"] }], help: "Debugging Go needs Delve.", install: "go install github.com/go-delve/delve/cmd/dlv@latest" },
  native: { name: "C, C++ and Rust", types: /lldb|gdb|cpp|codelldb|rust/, programs: [{ program: "lldb-dap", args: [] }, { program: "lldb-vscode", args: [] }, { program: "gdb", args: ["-i", "dap"] }], help: "Debugging native programs needs lldb-dap (part of LLVM) or GDB 14 or newer." },
};
const BY_EXT: Record<string, string> = { js: "node", mjs: "node", cjs: "node", ts: "node", mts: "node", cts: "node", py: "python", go: "go" };
export const adapterFor = (c: LaunchConfig) => Object.keys(ADAPTERS).find((k) => ADAPTERS[k].types.test(c.type || "")) || null;

/** What "Run and debug" does for a file with no launch.json. */
export function configForFile(path: string): LaunchConfig | null {
  const type = BY_EXT[path.split(".").pop()?.toLowerCase() || ""];
  return type ? { name: `Debug ${path.split("/").pop()}`, type, request: "launch", program: `\${workspaceFolder}/${path}` } : null;
}

/** launch.json as VS Code writes it: comments and trailing commas are allowed. */
export function parseJsonc(text: string): any {
  let out = "", i = 0;
  while (i < text.length) {
    const c = text[i], d = text[i + 1];
    if (c === '"') { const start = i++; while (i < text.length && text[i] !== '"') i += text[i] === "\\" ? 2 : 1; out += text.slice(start, ++i); continue; }
    if (c === "/" && d === "/") { while (i < text.length && text[i] !== "\n") i++; continue; }
    if (c === "/" && d === "*") { const end = text.indexOf("*/", i + 2); i = end < 0 ? text.length : end + 2; continue; }
    if (c === ",") { const rest = text.slice(i + 1).replace(/^(\s|\/\/[^\n]*(\n|$)|\/\*[\s\S]*?\*\/)+/, ""); if (rest[0] === "}" || rest[0] === "]") { i++; continue; } }
    out += c; i++;
  }
  return JSON.parse(out);
}

export function fillIn(value: unknown, vars: { root: string; file: string }): any {
  const sep = vars.root.includes("\\") ? "\\" : "/";
  const file = vars.file.replace(/\//g, sep), full = `${vars.root}${sep}${file}`;
  const base = file.split(sep).pop() || "";
  const map: Record<string, string> = { workspaceFolder: vars.root, workspaceRoot: vars.root, cwd: vars.root, file: full, relativeFile: file, fileBasename: base, fileBasenameNoExtension: base.replace(/\.[^.]*$/, ""), fileDirname: full.slice(0, full.lastIndexOf(sep)), pathSeparator: sep, "/": sep };
  if (typeof value === "string") return value.replace(/\$\{([^}]+)\}/g, (all, k: string) => map[k] ?? (k.startsWith("env:") ? "" : all));
  if (Array.isArray(value)) return value.map((v) => fillIn(v, vars));
  if (value && typeof value === "object") return Object.fromEntries(Object.entries(value).map(([k, v]) => [k, fillIn(v, vars)]));
  return value;
}

export type DebugHost = {
  root: string;
  breakpoints: () => Record<string, Breakpoint[]>;
  exceptions: () => { caught: boolean; uncaught: boolean };
  onOutput: (text: string, kind: "stdout" | "stderr" | "info") => void;
  onStopped: (s: { reason: string; text?: string; threadId: number; frames: Frame[] }) => void;
  onRunning: () => void;
  onEnd: () => void;
  onVerified: (path: string, lines: { line: number; verified: boolean }[]) => void;
};

export class DebugSession {
  private seq = 1;
  private pending = new Map<number, { resolve: (v: any) => void; reject: (e: Error) => void }>();
  private ended = false;
  private configured = false;
  private kind = "";
  private lastError = "";
  threadId = 1;
  can: Record<string, any> = {};
  constructor(private channel: Channel, private host: DebugHost, kind: string) {
    this.kind = kind;
    channel.onMessage = (m) => this.receive(m);
    channel.onClose = (why) => {
      this.lastError = why;
      this.pending.forEach((p) => p.reject(new Error(why.split("\n").pop() || "The debugger closed.")));
      this.pending.clear();
      this.finish();
    };
  }

  static async start(host: DebugHost, config: LaunchConfig, file: string): Promise<DebugSession> {
    const kind = adapterFor(config);
    if (!kind) throw new Error(`Saker can't debug "${config.type || "this"}" yet. It debugs Node.js, Python, Go, C, C++ and Rust.`);
    if (!(await hasNativeTools())) throw new Error("Update Saker for desktop to debug here.");
    const a = ADAPTERS[kind];
    const found = await findTools(host.root, a.programs.map((p) => p.program));
    const p = a.programs.find((x) => found.includes(x.program));
    if (!p) throw new DebugMissing(a.help, a.install);
    const s = new DebugSession(await startTool(host.root, p.program, p.args), host, kind);
    try {
      s.can = await s.request("initialize", { clientID: "saker", clientName: "Saker Editor", adapterID: kind, pathFormat: "path", linesStartAt1: true, columnsStartAt1: true, supportsVariableType: true, supportsRunInTerminalRequest: false });
      const c = fillIn(config, { root: host.root, file }) as LaunchConfig;
      const args: Record<string, unknown> = { cwd: host.root, ...c };
      if (kind === "python") Object.assign(args, { console: "internalConsole", justMyCode: c.justMyCode ?? true, type: "python" });
      if (kind === "go") Object.assign(args, { mode: c.mode || "debug" });
      delete args.preLaunchTask;
      await s.request(c.request === "attach" ? "attach" : "launch", args, 0);
    } catch (e) {
      s.stop();
      if (/No module named debugpy/.test(s.lastError)) throw new DebugMissing(a.help, a.install);
      throw e;
    }
    return s;
  }

  request(command: string, args: object = {}, ms = 20000): Promise<any> {
    const seq = this.seq++;
    return new Promise((resolve, reject) => {
      this.pending.set(seq, { resolve, reject });
      this.channel.send({ seq, type: "request", command, arguments: args });
      if (ms) window.setTimeout(() => { if (this.pending.delete(seq)) reject(new Error("The debugger didn't answer.")); }, ms);
    });
  }

  private receive(m: any) {
    if (m.type === "response") {
      const p = this.pending.get(m.request_seq);
      this.pending.delete(m.request_seq);
      if (m.success) p?.resolve(m.body || {}); else p?.reject(new Error(m.body?.error?.format?.replace(/\{(\w+)\}/g, (_: string, k: string) => m.body.error.variables?.[k] ?? "") || m.message || "That didn't work."));
      return;
    }
    if (m.type === "request") { this.channel.send({ seq: this.seq++, type: "response", request_seq: m.seq, command: m.command, success: false, message: "Not supported" }); return; }
    const b = m.body || {};
    if (m.event === "initialized") void this.configure();
    else if (m.event === "output" && b.output && b.category !== "telemetry") this.host.onOutput(b.output, b.category === "stderr" ? "stderr" : b.category === "stdout" ? "stdout" : "info");
    else if (m.event === "continued") this.host.onRunning();
    else if (m.event === "stopped") void this.stopped(b);
    else if (m.event === "terminated" || (m.event === "exited" && this.kind !== "python")) { this.stop(); }
  }

  private async configure() {
    for (const path of Object.keys(this.host.breakpoints())) await this.sendBreakpoints(path).catch(() => undefined);
    const ex = this.host.exceptions();
    const filters = (this.can.exceptionBreakpointFilters || []).map((f: { filter: string }) => f.filter)
      .filter((f: string) => (/^(all|raised)$/.test(f) ? ex.caught : /uncaught|userUnhandled|unhandled/.test(f) ? ex.uncaught && f !== "userUnhandled" : false));
    await this.request("setExceptionBreakpoints", { filters }).catch(() => undefined);
    this.configured = true;
    if (this.can.supportsConfigurationDoneRequest !== false) await this.request("configurationDone").catch(() => undefined);
  }

  async sendBreakpoints(path: string) {
    const sep = this.host.root.includes("\\") ? "\\" : "/";
    const list = (this.host.breakpoints()[path] || []).filter((b) => !b.off);
    const r = await this.request("setBreakpoints", { source: { name: path.split("/").pop(), path: `${this.host.root}${sep}${path.replace(/\//g, sep)}` }, sourceModified: false,
      breakpoints: list.map((b) => ({ line: b.line, condition: b.condition || undefined, logMessage: b.logMessage || undefined })) });
    this.host.onVerified(path, list.map((b, i) => ({ line: b.line, verified: r.breakpoints?.[i]?.verified !== false })));
  }
  breakpointsChanged(path: string) { if (this.configured && !this.ended) void this.sendBreakpoints(path).catch(() => undefined); }

  private async stopped(b: any) {
    this.threadId = b.threadId || this.threadId;
    const r = await this.request("stackTrace", { threadId: this.threadId, startFrame: 0, levels: 60 }).catch(() => ({ stackFrames: [] }));
    this.host.onStopped({ reason: b.reason, text: b.text || b.description, threadId: this.threadId, frames: r.stackFrames || [] });
  }

  scopes = (frameId: number): Promise<Scope[]> => this.request("scopes", { frameId }).then((r) => r.scopes || []);
  variables = (variablesReference: number): Promise<Variable[]> => this.request("variables", { variablesReference }).then((r) => r.variables || []);
  evaluate = (expression: string, frameId: number | undefined, context: "watch" | "repl" | "hover"): Promise<{ result: string; variablesReference: number }> => this.request("evaluate", { expression, frameId, context });
  setVariable = (variablesReference: number, name: string, value: string) => this.request("setVariable", { variablesReference, name, value });
  async step(command: "continue" | "next" | "stepIn" | "stepOut" | "pause") {
    if (command !== "pause") this.host.onRunning();
    await this.request(command, { threadId: this.threadId });
  }

  private finish() { if (!this.ended) { this.ended = true; this.host.onEnd(); } }
  stop() {
    if (this.ended) return;
    void this.request("disconnect", { terminateDebuggee: true }, 0).catch(() => undefined);
    window.setTimeout(() => this.channel.close(), 600);
    this.finish();
  }
}

/** The debugger isn't installed; `install` is a command that installs it. */
export class DebugMissing extends Error { constructor(message: string, public install?: string) { super(message); } }
