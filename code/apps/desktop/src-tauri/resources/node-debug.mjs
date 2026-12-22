// Node's debugger as a debug adapter: the Debug Adapter Protocol on stdin/stdout, the Chrome DevTools Protocol to Node.
// Started by Saker Editor with the person's own Node (22 or newer). Runs .js, .mjs, .cjs, and .ts where Node does.
import { spawn } from "node:child_process";
import { fileURLToPath, pathToFileURL } from "node:url";
import path from "node:path";

let seq = 1, ws = null, child = null, cdpId = 1, done = false, stopOnEntry = false, sawEntry = false;
const waiting = new Map();
const scripts = new Map();       // scriptId -> url
const breakpoints = new Map();   // file -> CDP breakpoint ids
const handles = new Map();       // variablesReference -> { objectId, scope?, frame? }
let nextHandle = 1, frames = [], exception = null, launch = null, exitCode = 0;

const send = (m) => { const b = Buffer.from(JSON.stringify({ seq: seq++, ...m })); process.stdout.write(`Content-Length: ${b.length}\r\n\r\n`); process.stdout.write(b); };
const event = (name, body) => send({ type: "event", event: name, body });
const cdp = (method, params = {}) => new Promise((resolve, reject) => {
  if (!ws || ws.readyState !== 1) { reject(new Error("The program isn't running.")); return; }
  const id = cdpId++;
  waiting.set(id, { resolve, reject });
  ws.send(JSON.stringify({ id, method, params }));
});
const handle = (h) => { handles.set(nextHandle, h); return nextHandle++; };
const fileOf = (url) => { try { return url.startsWith("file:") ? fileURLToPath(url) : url; } catch { return url; } };

function show(o) {
  if (!o) return "undefined";
  if (o.type === "undefined") return "undefined";
  if (o.unserializableValue) return o.unserializableValue;
  if (o.type === "string") return JSON.stringify(o.value);
  if ("value" in o) return String(o.value);
  const p = o.preview;
  if (p?.properties?.length && o.subtype !== "error") {
    const bits = p.properties.slice(0, 6).map((x) => (p.subtype === "array" ? "" : `${x.name}: `) + (x.type === "string" ? JSON.stringify(x.value) : x.value ?? x.type));
    if (p.overflow || p.properties.length > 6) bits.push("…");
    return p.subtype === "array" ? `(${o.description?.match(/\((\d+)\)/)?.[1] ?? bits.length}) [${bits.join(", ")}]` : `${o.className === "Object" ? "" : `${o.className} `}{${bits.join(", ")}}`;
  }
  return o.type === "function" ? `ƒ ${(o.description || "").split("\n")[0].slice(0, 80)}` : (o.description || o.className || o.type).split("\n")[0];
}
const variable = (name, o, extra = {}) => ({ name, value: show(o), type: o?.subtype || o?.type || "", variablesReference: o?.objectId ? handle({ objectId: o.objectId }) : 0, ...extra });

function finish() {
  if (done) return;
  done = true;
  event("exited", { exitCode });
  event("terminated", {});
}

async function onCdp(m) {
  if (m.id) {
    const w = waiting.get(m.id);
    waiting.delete(m.id);
    if (m.error) w?.reject(new Error(m.error.message)); else w?.resolve(m.result);
    return;
  }
  const p = m.params || {};
  if (m.method === "Debugger.scriptParsed") scripts.set(p.scriptId, p.url);
  else if (m.method === "Debugger.resumed") { handles.clear(); frames = []; }
  else if (m.method === "Debugger.paused") {
    // --inspect-brk stops on the first line so breakpoints can be set in time. Go on unless a stop there was wanted.
    if (!sawEntry) {
      sawEntry = true;
      if (!stopOnEntry && !(p.hitBreakpoints || []).length) { await cdp("Debugger.resume").catch(() => {}); return; }
    }
    frames = p.callFrames || [];
    exception = p.reason === "exception" || p.reason === "promiseRejection" ? p.data : null;
    const reason = exception ? "exception" : (p.hitBreakpoints || []).length ? "breakpoint" : p.reason === "Break on start" ? "entry" : p.reason === "other" ? "step" : "pause";
    event("stopped", { reason, threadId: 1, allThreadsStopped: true, ...(exception ? { text: (exception.description || String(exception.value ?? "Exception")).split("\n")[0], description: "Paused on an exception" } : {}) });
  } else if (m.method === "Runtime.executionContextDestroyed") {
    // The program is done; Node keeps running until the debugger lets go.
    ws?.close();
  }
}

const commands = {
  initialize() {
    return { supportsConfigurationDoneRequest: true, supportsConditionalBreakpoints: true, supportsHitConditionalBreakpoints: false, supportsLogPoints: true,
      supportsEvaluateForHovers: true, supportsSetVariable: true, supportsTerminateRequest: true,
      exceptionBreakpointFilters: [{ filter: "uncaught", label: "Uncaught exceptions", default: true }, { filter: "all", label: "Caught exceptions" }] };
  },
  async launch(a) {
    launch = a;
    stopOnEntry = !!a.stopOnEntry;
    const program = path.resolve(a.cwd || ".", a.program);
    child = spawn(a.runtimeExecutable || process.execPath, [...(a.runtimeArgs || []), "--inspect-brk=127.0.0.1:0", program, ...(a.args || [])],
      { cwd: a.cwd || path.dirname(program), env: { ...process.env, ...(a.env || {}) }, stdio: ["pipe", "pipe", "pipe"] });
    const url = await new Promise((resolve, reject) => {
      let text = "";
      const timer = setTimeout(() => reject(new Error("The program didn't start in time.")), 20000);
      child.on("error", (e) => { clearTimeout(timer); reject(e); });
      child.on("exit", (code) => { clearTimeout(timer); exitCode = code ?? 1; reject(new Error(text.trim().split("\n").slice(-3).join("\n") || "The program ended before it started.")); if (ws) finish(); });
      child.stdout.on("data", (d) => event("output", { category: "stdout", output: d.toString() }));
      child.stderr.on("data", (d) => {
        text += d;
        const found = /Debugger listening on (ws:\S+)/.exec(text);
        if (found && !ws) { clearTimeout(timer); resolve(found[1]); }
        const own = d.toString().split(/(?<=\n)/).filter((l) => !/^(Debugger (listening on|attached|ending on)|For help, see|Waiting for the debugger to disconnect)/.test(l)).join("");
        if (own) event("output", { category: "stderr", output: own });
      });
    });
    await new Promise((resolve, reject) => {
      ws = new WebSocket(url);
      ws.onopen = resolve;
      ws.onerror = () => reject(new Error("Couldn't connect to Node's debugger."));
      ws.onmessage = (m) => void onCdp(JSON.parse(m.data));
      ws.onclose = () => { for (const w of waiting.values()) w.reject(new Error("The program ended.")); waiting.clear(); };
    });
    await cdp("Runtime.enable");
    await cdp("Debugger.enable");
    await cdp("Debugger.setAsyncCallStackDepth", { maxDepth: 8 });
    await cdp("Debugger.setBlackboxPatterns", { patterns: ["^node:"] }).catch(() => {});
    setImmediate(() => event("initialized"));
    return {};
  },
  async setBreakpoints(a) {
    const file = a.source.path;
    for (const id of breakpoints.get(file) || []) await cdp("Debugger.removeBreakpoint", { breakpointId: id }).catch(() => {});
    const ids = [], out = [];
    for (const b of a.breakpoints || []) {
      const log = b.logMessage && `console.log(${JSON.stringify(b.logMessage).replace(/\{([^{}]+)\}/g, (_, e) => `" + (${JSON.parse(`"${e}"`)}) + "`)}), false`;
      const condition = log ? (b.condition ? `(${b.condition}) && (${log})` : log) : b.condition || "";
      try {
        const r = await cdp("Debugger.setBreakpointByUrl", { lineNumber: b.line - 1, url: pathToFileURL(file).href, columnNumber: 0, condition });
        ids.push(r.breakpointId);
        const at = r.locations?.[0];
        out.push({ verified: true, line: at ? at.lineNumber + 1 : b.line });
      } catch (e) { out.push({ verified: false, line: b.line, message: e.message }); }
    }
    breakpoints.set(file, ids);
    return { breakpoints: out };
  },
  async setExceptionBreakpoints(a) {
    const f = a.filters || [];
    await cdp("Debugger.setPauseOnExceptions", { state: f.includes("all") ? "all" : f.includes("uncaught") ? "uncaught" : "none" });
    return {};
  },
  async configurationDone() { await cdp("Runtime.runIfWaitingForDebugger"); return {}; },
  threads() { return { threads: [{ id: 1, name: launch ? path.basename(launch.program) : "main" }] }; },
  stackTrace() {
    return { totalFrames: frames.length, stackFrames: frames.map((f, i) => {
      const file = fileOf(f.url || scripts.get(f.location.scriptId) || "");
      return { id: i + 1, name: f.functionName || "(top level)", line: f.location.lineNumber + 1, column: (f.location.columnNumber || 0) + 1,
        source: { name: path.basename(file), path: file }, presentationHint: file.startsWith("node:") ? "subtle" : "normal" };
    }) };
  },
  scopes(a) {
    const f = frames[a.frameId - 1];
    if (!f) return { scopes: [] };
    const NAMES = { local: "Local", closure: "Closure", block: "Block", module: "Module", script: "Script", global: "Global", catch: "Catch", eval: "Eval", with: "With" };
    const scopes = f.scopeChain.map((s, i) => ({ name: NAMES[s.type] || s.type, expensive: s.type === "global",
      variablesReference: handle({ objectId: s.object.objectId, frame: f.callFrameId, scope: i, self: s.type === "local" ? f.this : null }) }));
    if (exception) scopes.unshift({ name: "Exception", expensive: false, variablesReference: handle({ one: exception }) });
    return { scopes };
  },
  async variables(a) {
    const h = handles.get(a.variablesReference);
    if (!h) return { variables: [] };
    if (h.one) return { variables: [variable("exception", h.one)] };
    const r = await cdp("Runtime.getProperties", { objectId: h.objectId, ownProperties: true, generatePreview: true });
    const list = (r.result || []).slice(0, 500).filter((p) => p.value || p.get).map((p) => p.value ? variable(p.name, p.value) : { name: p.name, value: "(getter)", variablesReference: 0 });
    if (h.self && h.self.type !== "undefined") list.unshift(variable("this", h.self));
    for (const p of r.internalProperties || []) if (p.value && p.name === "[[Prototype]]") list.push(variable("[[Prototype]]", p.value, { presentationHint: { visibility: "internal" } }));
    return { variables: list };
  },
  async setVariable(a) {
    const h = handles.get(a.variablesReference);
    const top = frames[0]?.callFrameId;
    const v = await cdp("Debugger.evaluateOnCallFrame", { callFrameId: h?.frame || top, expression: `(${a.value})`, silent: true });
    if (v.exceptionDetails) throw new Error("That isn't a valid value.");
    const arg = v.result.objectId ? { objectId: v.result.objectId } : v.result.unserializableValue ? { unserializableValue: v.result.unserializableValue } : { value: v.result.value };
    if (h?.scope != null) await cdp("Debugger.setVariableValue", { scopeNumber: h.scope, variableName: a.name, newValue: arg, callFrameId: h.frame });
    else await cdp("Runtime.callFunctionOn", { objectId: h.objectId, functionDeclaration: "function(k, v) { this[k] = v; }", arguments: [{ value: a.name }, arg] });
    return { value: show(v.result), variablesReference: 0 };
  },
  async evaluate(a) {
    const f = a.frameId ? frames[a.frameId - 1] : frames[0];
    const opts = { expression: a.expression, generatePreview: true, silent: true, replMode: a.context === "repl" && !f, throwOnSideEffect: a.context === "hover" };
    const r = f ? await cdp("Debugger.evaluateOnCallFrame", { ...opts, replMode: undefined, callFrameId: f.callFrameId }) : await cdp("Runtime.evaluate", opts);
    if (r.exceptionDetails) throw new Error((r.exceptionDetails.exception?.description || r.exceptionDetails.text || "Error").split("\n")[0]);
    return { result: show(r.result), type: r.result.type, variablesReference: r.result.objectId ? handle({ objectId: r.result.objectId }) : 0 };
  },
  async continue() { await cdp("Debugger.resume"); return { allThreadsContinued: true }; },
  async next() { await cdp("Debugger.stepOver"); return {}; },
  async stepIn() { await cdp("Debugger.stepInto"); return {}; },
  async stepOut() { await cdp("Debugger.stepOut"); return {}; },
  async pause() { await cdp("Debugger.pause"); return {}; },
  terminate() { child?.kill(); setTimeout(() => child?.kill("SIGKILL"), 2000).unref(); return {}; },
  disconnect() { child?.kill("SIGKILL"); setTimeout(() => process.exit(0), 50); return {}; },
};

async function onRequest(m) {
  const base = { type: "response", request_seq: m.seq, command: m.command };
  const fn = commands[m.command];
  if (!fn) { send({ ...base, success: false, message: `Not supported: ${m.command}` }); return; }
  try { const body = await fn(m.arguments || {}); send({ ...base, success: true, body }); }
  catch (e) { send({ ...base, success: false, message: e.message }); }
}

if (typeof WebSocket === "undefined") {
  process.stderr.write(`Debugging needs Node.js 22 or newer. You have ${process.version}.\n`);
  process.exit(1);
}
let buf = Buffer.alloc(0), chain = Promise.resolve();
process.stdin.on("data", (d) => {
  buf = Buffer.concat([buf, d]);
  for (;;) {
    const end = buf.indexOf("\r\n\r\n");
    if (end < 0) return;
    const n = Number(/content-length: *(\d+)/i.exec(buf.subarray(0, end).toString())?.[1] || 0);
    if (buf.length < end + 4 + n) return;
    const m = JSON.parse(buf.subarray(end + 4, end + 4 + n).toString());
    buf = buf.subarray(end + 4 + n);
    chain = chain.then(() => onRequest(m));
  }
});
process.stdin.on("end", () => { child?.kill("SIGKILL"); process.exit(0); });
