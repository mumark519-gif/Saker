#!/usr/bin/env node
// Saker Connect — let Saker work in a folder on this computer.
//
//   node saker-connect.mjs --server https://code.saker.llc ABCD-1234
//
// Run it inside the folder you want Saker to use (or pass --dir). Saker can then read and edit files
// in that folder and run commands there, and nowhere else. Everything it does is printed below.
// Press Ctrl+C to disconnect. Options:
//   --dir <path>     the folder to share (default: the current folder)
//   --read-only      Saker can read and search, but not change files or run commands
//   --server <url>   your Saker address
//   --yes            skip the trust question (for scripts)
// Needs Node.js 22 or newer.

import { spawn } from "node:child_process";
import { promises as fs, constants as fsc } from "node:fs";
import os from "node:os";
import path from "node:path";
import readline from "node:readline/promises";

const VERSION = 2; // 2: background jobs (job_*)
const SKIP_DIRS = new Set([".git", "node_modules", ".venv", "venv", "__pycache__", "dist", "build", ".next", ".turbo", ".cache", "target"]);
const MAX_READ = 2_000_000;
const MAX_OUT = 200_000;
const MAX_TREE = 20_000;

// ------------------------------------------------------------------ arguments
const argv = process.argv.slice(2);
const opt = { dir: process.cwd(), server: process.env.SAKER_URL || "https://code.saker.llc", readOnly: false, yes: false, code: "" };
for (let i = 0; i < argv.length; i++) {
  const a = argv[i];
  if (a === "--dir") opt.dir = argv[++i];
  else if (a === "--server") opt.server = argv[++i];
  else if (a === "--read-only") opt.readOnly = true;
  else if (a === "--yes" || a === "-y") opt.yes = true;
  else if (a === "--help" || a === "-h") { console.log("Usage: node saker-connect.mjs [--dir <folder>] [--read-only] [--server <url>] [CODE]"); process.exit(0); }
  else if (!a.startsWith("-")) opt.code = a.trim().toUpperCase();
}

const c = { dim: (s) => `\x1b[2m${s}\x1b[0m`, green: (s) => `\x1b[32m${s}\x1b[0m`, red: (s) => `\x1b[31m${s}\x1b[0m`, bold: (s) => `\x1b[1m${s}\x1b[0m` };

if (typeof WebSocket === "undefined") {
  console.error(c.red(`Saker Connect needs Node.js 22 or newer. You have ${process.version}. Get it at https://nodejs.org`));
  process.exit(1);
}

const ROOT = await fs.realpath(path.resolve(opt.dir)).catch(() => null);
if (!ROOT || !(await fs.stat(ROOT)).isDirectory()) {
  console.error(c.red(`Can't open the folder ${opt.dir}`));
  process.exit(1);
}
if (ROOT === path.parse(ROOT).root || ROOT === os.homedir()) {
  console.error(c.red("Pick a project folder, not your whole drive or home folder."));
  process.exit(1);
}
const SERVER = opt.server.replace(/\/+$/, "");
const STORE = path.join(os.homedir(), ".saker", "connect.json");

async function loadStore() {
  try { return JSON.parse(await fs.readFile(STORE, "utf8")); } catch { return {}; }
}
async function saveToken(token) {
  const store = await loadStore();
  store[ROOT] = { ...(store[ROOT] || {}), server: SERVER, token };
  await fs.mkdir(path.dirname(STORE), { recursive: true });
  await fs.writeFile(STORE, JSON.stringify(store, null, 2), { mode: 0o600 });
}

// ------------------------------------------------------------------ safe paths
class OpError extends Error { constructor(msg, status = 400) { super(msg); this.status = status; } }

async function safe(rel) {
  if (typeof rel !== "string" || !rel || path.isAbsolute(rel) || rel.split(/[\\/]/).includes("..")) throw new OpError("Path outside the folder");
  const full = path.resolve(ROOT, rel);
  if (full !== ROOT && !full.startsWith(ROOT + path.sep)) throw new OpError("Path outside the folder");
  // Follow links on the deepest part that exists, so a link can't lead outside the folder.
  let probe = full;
  while (probe !== ROOT) {
    try { const real = await fs.realpath(probe); if (real !== ROOT && !real.startsWith(ROOT + path.sep)) throw new OpError("Path outside the folder"); break; }
    catch (e) { if (e instanceof OpError) throw e; probe = path.dirname(probe); }
  }
  return full;
}
const rel = (full) => path.relative(ROOT, full).split(path.sep).join("/");

async function* walk(dir) {
  let items;
  try { items = await fs.readdir(dir, { withFileTypes: true }); } catch { return; }
  items.sort((a, b) => a.name.localeCompare(b.name));
  for (const it of items) {
    const full = path.join(dir, it.name);
    if (it.isDirectory()) {
      if (SKIP_DIRS.has(it.name)) continue;
      yield { full, type: "dir" };
      yield* walk(full);
    } else if (it.isFile()) yield { full, type: "file" };
  }
}

// ------------------------------------------------------------------ operations
const WRITE_OPS = new Set(["write", "write_b64", "delete", "mkdir", "rename", "exec", "term_open", "term_write", "job_start", "job_stop"]);

// ------------------------------------------------------------------ background jobs (dev servers, watchers)
// A command Saker keeps running in this folder, e.g. `npm run dev`. It runs in its own process group so stopping it
// also stops what it started (npm -> vite -> esbuild). Its output stays in memory here, never in your folder.
// Jobs stop when Saker Connect stops, so nothing Saker started keeps holding a port after you disconnect.
const jobs = new Map();
const MAX_JOBS = 8;
const JOB_BUFFER = 512 * 1024;
const JOB_READ = 24_000;
const SIGNAL_CODES = { SIGINT: 130, SIGKILL: 137, SIGTERM: 143 };

function jobView(id, j) {
  return { job_id: id, command: j.command, state: j.exit == null ? "running" : "exited", exit_code: j.exit, started_at: j.started };
}
function wake(j) { j.waiters.splice(0).forEach((w) => w()); }
function killGroup(j, signal) {
  if (j.exit != null || !j.child.pid) return;
  try {
    if (process.platform === "win32") spawn("taskkill", ["/pid", String(j.child.pid), "/T", "/F"], { windowsHide: true });
    else process.kill(-j.child.pid, signal);
  } catch { try { j.child.kill(signal); } catch { /* already gone */ } }
}
function stopAllJobs() { for (const j of jobs.values()) { j.stopping = true; killGroup(j, "SIGTERM"); } }

function startJob(command) {
  for (const [id, j] of jobs) if (j.exit != null && jobs.size >= MAX_JOBS) jobs.delete(id);
  const running = [...jobs.values()].filter((j) => j.exit == null).length;
  if (running >= MAX_JOBS) throw new OpError(`${MAX_JOBS} background jobs are already running here. Stop one first.`, 429);
  const id = Array.from({ length: 8 }, () => "0123456789abcdef"[Math.floor(Math.random() * 16)]).join("");
  const child = spawn(String(command), { cwd: ROOT, shell: true, env: process.env, windowsHide: true,
    detached: process.platform !== "win32", stdio: ["ignore", "pipe", "pipe"] });
  const j = { command: String(command).slice(0, 500), child, chunks: [], start: 0, end: 0, exit: null, stopping: false,
    started: Math.floor(Date.now() / 1000), waiters: [] };
  const push = (d) => {
    j.chunks.push(Buffer.from(d)); j.end += d.length;
    while (j.end - j.start > JOB_BUFFER && j.chunks.length > 1) j.start += j.chunks.shift().length;
    wake(j);
  };
  child.stdout.on("data", push);
  child.stderr.on("data", push);
  child.on("error", (err) => { push(Buffer.from(`${err.message}\n`)); if (j.exit == null) { j.exit = 127; wake(j); } });
  child.on("close", (code, signal) => {
    // Stopped on purpose (by Saker or Ctrl+C) counts as stopped, the same on every system.
    j.exit = j.stopping ? 143 : code ?? SIGNAL_CODES[signal] ?? 1;
    console.log(c.dim(`  background job ${id} ${j.stopping ? "stopped" : `ended · exit ${j.exit}`}`));
    wake(j);
  });
  jobs.set(id, j);
  log("started in the background", `${command}  (job ${id})`);
  return id;
}

async function readJob({ job_id: id, since = 0, wait = 0 }) {
  const j = jobs.get(String(id));
  if (!j) return { job_id: String(id), state: "missing" };
  const from0 = Math.max(0, Number(since) || 0);
  if (from0 >= j.end && j.exit == null && Number(wait) > 0) {
    await new Promise((resolve) => {
      const timer = setTimeout(resolve, Math.min(Number(wait), 10) * 1000);
      j.waiters.push(() => { clearTimeout(timer); resolve(); });
    });
  }
  // Only the newest part comes back; the server asks again from `size` for more.
  const from = Math.max(from0, j.start, j.end - JOB_READ);
  let pos = j.start;
  const parts = [];
  for (const chunk of j.chunks) {
    const next = pos + chunk.length;
    if (next > from) parts.push(chunk.subarray(Math.max(0, from - pos)));
    pos = next;
  }
  return { ...jobView(id, j), size: j.end, output: Buffer.concat(parts).toString("utf8") };
}

async function stopJob({ job_id: id }) {
  const j = jobs.get(String(id));
  if (!j) return { job_id: String(id), result: "missing" };
  if (j.exit != null) return { ...jobView(id, j), result: "already" };
  j.stopping = true;
  killGroup(j, "SIGTERM");
  const ended = () => j.exit != null;
  for (let i = 0; i < 10 && !ended(); i++) await new Promise((r) => setTimeout(r, 300));
  if (!ended()) {
    killGroup(j, "SIGKILL");
    for (let i = 0; i < 10 && !ended(); i++) await new Promise((r) => setTimeout(r, 200));
  }
  log("stopped background job", id);
  return { ...jobView(id, j), result: ended() ? "stopped" : "killed" };
}

// ------------------------------------------------------------------ terminals (the IDE's terminal, in this folder)
// A real terminal without extra installs: `script` gives the shell a pseudo-terminal on macOS and Linux.
const terms = new Map();
const MAX_TERMS = 4;
const TERM_BUFFER = 256 * 1024;
function shellCommand(cols, rows) {
  const size = { COLUMNS: String(cols), LINES: String(rows) };
  if (process.platform === "win32") return { cmd: "powershell.exe", args: ["-NoLogo"], env: size };
  const shell = process.env.SHELL || "/bin/bash";
  if (process.platform === "darwin") return { cmd: "script", args: ["-q", "/dev/null", shell, "-i"], env: size };
  return { cmd: "script", args: ["-qfc", `${shell} -i`, "/dev/null"], env: size };
}
function openTerm(cols, rows) {
  const { cmd, args, env } = shellCommand(cols, rows);
  const child = spawn(cmd, args, { cwd: ROOT, env: { ...process.env, ...env, TERM: "xterm-256color" }, windowsHide: true });
  const term = { child, chunks: [], start: 0, end: 0, alive: true, waiters: [] };
  const push = (d) => {
    term.chunks.push(Buffer.from(d)); term.end += d.length;
    while (term.end - term.start > TERM_BUFFER && term.chunks.length > 1) term.start += term.chunks.shift().length;
    term.waiters.splice(0).forEach((w) => w());
  };
  child.stdout.on("data", push);
  child.stderr.on("data", push);
  child.on("close", () => { term.alive = false; term.waiters.splice(0).forEach((w) => w()); });
  child.on("error", (err) => { push(Buffer.from(`\r\n${err.message}\r\n`)); term.alive = false; });
  return term;
}

const ops = {
  async tree() {
    const out = [];
    for await (const e of walk(ROOT)) { out.push({ path: rel(e.full), type: e.type }); if (out.length >= MAX_TREE) break; }
    return out;
  },
  async read({ path: p }) {
    const full = await safe(p);
    const st = await fs.stat(full).catch(() => null);
    if (!st || !st.isFile()) throw new OpError("File not found", 404);
    if (st.size > MAX_READ) throw new OpError("File too large", 413);
    log("read", p);
    return fs.readFile(full, "utf8");
  },
  async write({ path: p, content }) {
    const full = await safe(p);
    await fs.mkdir(path.dirname(full), { recursive: true });
    await fs.writeFile(full, String(content ?? ""), "utf8");
    log("wrote", p);
    return true;
  },
  async read_b64({ path: p }) {
    const full = await safe(p);
    const st = await fs.stat(full).catch(() => null);
    if (!st || !st.isFile()) throw new OpError("File not found", 404);
    if (st.size > 10_000_000) throw new OpError("File too large", 413);
    log("read", p);
    return (await fs.readFile(full)).toString("base64");
  },
  async write_b64({ path: p, data }) {
    const full = await safe(p);
    await fs.mkdir(path.dirname(full), { recursive: true });
    await fs.writeFile(full, Buffer.from(String(data || ""), "base64"));
    log("wrote", p);
    return true;
  },
  async delete({ path: p, recursive = false }) {
    const full = await safe(p);
    const st = await fs.stat(full).catch(() => null);
    if (!st) throw new OpError("Path not found", 404);
    if (st.isDirectory()) {
      if (recursive) await fs.rm(full, { recursive: true });
      else if ((await fs.readdir(full)).length) throw new OpError("Directory is not empty");
      else await fs.rmdir(full);
    } else await fs.unlink(full);
    log("deleted", p);
    return true;
  },
  async mkdir({ path: p }) { await fs.mkdir(await safe(p), { recursive: true }); log("made folder", p); return true; },
  async rename({ from, to }) {
    const a = await safe(from), b = await safe(to);
    if (await fs.access(b, fsc.F_OK).then(() => true, () => false)) throw new OpError("Destination already exists", 409);
    await fs.mkdir(path.dirname(b), { recursive: true });
    await fs.rename(a, b);
    log("renamed", `${from} → ${to}`);
    return true;
  },
  async search({ query, limit = 50, all = false, ...o }) {
    if (all) return findAll(String(query || ""), Math.min(limit, 5000), o);
    const q = String(query || "").toLowerCase();
    const hits = [];
    if (!q) return hits;
    for await (const e of walk(ROOT)) {
      if (e.type !== "file") continue;
      const st = await fs.stat(e.full).catch(() => null);
      if (!st || st.size > 1_000_000) continue;
      const text = await fs.readFile(e.full, "utf8").catch(() => "");
      const name = path.basename(e.full).toLowerCase();
      if (!text.toLowerCase().includes(q) && !name.includes(q)) continue;
      const lines = text.split(/\r?\n/);
      const i = lines.findIndex((l) => l.toLowerCase().includes(q));
      hits.push({ path: rel(e.full), line: i + 1, snippet: i >= 0 ? lines[i].trim().slice(0, 240) : "" });
      if (hits.length >= limit) break;
    }
    return hits;
  },
  term_open({ cols = 80, rows = 24 }) {
    for (const [id, t] of terms) if (!t.alive) terms.delete(id);
    if (terms.size >= MAX_TERMS) throw new OpError("Close a terminal first: up to 4 can be open on this computer.");
    const id = Math.random().toString(36).slice(2, 10);
    terms.set(id, openTerm(Math.max(20, Math.min(400, Number(cols) || 80)), Math.max(5, Math.min(200, Number(rows) || 24))));
    log("opened a terminal", ROOT);
    return { id };
  },
  term_write({ id, data }) {
    const t = terms.get(String(id));
    if (!t || !t.alive) throw new OpError("This terminal has closed.", 410);
    t.child.stdin.write(Buffer.from(String(data || ""), "base64"));
    return true;
  },
  async term_read({ id, since = 0, wait = 8 }) {
    const t = terms.get(String(id));
    if (!t) throw new OpError("This terminal has closed.", 410);
    if (since >= t.end && t.alive) {
      await new Promise((resolve) => { const timer = setTimeout(resolve, Math.min(Number(wait) || 8, 20) * 1000); t.waiters.push(() => { clearTimeout(timer); resolve(); }); });
    }
    let from = Math.max(Number(since) || 0, t.start), pos = t.start;
    const parts = [];
    for (const chunk of t.chunks) {
      const next = pos + chunk.length;
      if (next > from) parts.push(chunk.subarray(Math.max(0, from - pos)));
      pos = next;
    }
    return { data: Buffer.concat(parts).toString("base64"), next: t.end, alive: t.alive };
  },
  term_resize() { return true; },
  term_close({ id }) {
    const t = terms.get(String(id));
    if (t) { try { t.child.kill(); } catch { /* already gone */ } terms.delete(String(id)); }
    return true;
  },
  exec({ command, timeout = 240 }) {
    const started = Date.now();
    log("running", command);
    return new Promise((resolve) => {
      const child = spawn(String(command), { cwd: ROOT, shell: true, env: process.env, windowsHide: true });
      let stdout = "", stderr = "", killed = false;
      child.stdout.on("data", (d) => { if (stdout.length < MAX_OUT) stdout += d; });
      child.stderr.on("data", (d) => { if (stderr.length < MAX_OUT) stderr += d; });
      const timer = setTimeout(() => { killed = true; child.kill("SIGKILL"); }, Math.min(Number(timeout) || 240, 600) * 1000);
      child.on("close", (code) => {
        clearTimeout(timer);
        const exit = killed ? 124 : (code ?? -1);
        console.log(c.dim(`  exit ${exit} · ${((Date.now() - started) / 1000).toFixed(1)}s`));
        resolve({ exit_code: exit, stdout: stdout.slice(0, MAX_OUT), stderr: (killed ? "Stopped: took too long.\n" : "") + stderr.slice(0, MAX_OUT) });
      });
      child.on("error", (err) => { clearTimeout(timer); resolve({ exit_code: 127, stdout: "", stderr: String(err.message) }); });
    });
  },
  job_start({ command }) {
    if (!String(command || "").trim()) throw new OpError("There's no command to run.");
    return { job_id: startJob(command) };
  },
  job_check: readJob,
  job_stop: stopJob,
  job_list() { return [...jobs].map(([id, j]) => jobView(id, j)); },
};

// Every match in the folder, for the editor's search: case, whole word, regular expressions.
async function findAll(query, limit, { case: match, word, regex }) {
  const hits = [];
  if (!query) return hits;
  let pat;
  try { pat = new RegExp(((b) => (word ? `\\b(?:${b})\\b` : b))(regex ? query : query.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")), match ? "g" : "gi"); }
  catch { throw new OpError("That isn't a valid regular expression."); }
  for await (const e of walk(ROOT)) {
    if (e.type !== "file") continue;
    const st = await fs.stat(e.full).catch(() => null);
    if (!st || st.size > 1_000_000) continue;
    const text = await fs.readFile(e.full, "utf8").catch(() => "");
    if (text.slice(0, 4096).includes("\0")) continue;
    const lines = text.split(/\r?\n/);
    for (let n = 0; n < lines.length; n++) {
      if (lines[n].length > 5000) continue;
      for (const m of lines[n].matchAll(pat)) {
        if (!m[0]) continue;
        const from = Math.max(0, m.index - 60);
        hits.push({ path: rel(e.full), line: n + 1, col: m.index + 1, length: m[0].length, snippet: lines[n].slice(from, from + 300), at: m.index - from });
        if (hits.length >= limit) return hits;
      }
    }
  }
  return hits;
}

function log(what, detail) { console.log(`${c.green("›")} ${what} ${c.dim(String(detail).slice(0, 160))}`); }

async function handle(req) {
  const fn = ops[req.op];
  if (!fn) return { ok: false, error: "Unknown request", status: 400 };
  if (opt.readOnly && WRITE_OPS.has(req.op)) return { ok: false, error: "This folder is shared read-only.", status: 403 };
  try { return { ok: true, result: await fn(req.args || {}) }; }
  catch (e) { return { ok: false, error: e instanceof OpError ? e.message : `That didn't work on this computer: ${e.message}`, status: e.status || 400 }; }
}

// ------------------------------------------------------------------ connection
let retry = 0;
async function connect() {
  const store = await loadStore();
  const saved = store[ROOT]?.server === SERVER ? store[ROOT].token : null;
  if (!saved && !opt.code) {
    console.error(c.red("Add the code from Saker: node saker-connect.mjs --server " + SERVER + " ABCD-1234"));
    process.exit(1);
  }
  const ws = new WebSocket(SERVER.replace(/^http/, "ws") + "/api/bridge/ws");
  let ping;
  ws.addEventListener("open", () => {
    ws.send(JSON.stringify({ type: "hello", version: VERSION, token: saved || undefined, code: saved ? undefined : opt.code,
      folder: path.basename(ROOT), path: ROOT, os: `${os.platform()} ${os.arch()}` }));
    ping = setInterval(() => ws.readyState === 1 && ws.send(JSON.stringify({ type: "ping" })), 20_000);
  });
  ws.addEventListener("message", async (ev) => {
    let msg;
    try { msg = JSON.parse(String(ev.data)); } catch { return; }
    if (msg.type === "welcome") {
      retry = 0;
      if (msg.token) await saveToken(msg.token);
      console.log(`${c.green("✓")} ${c.bold(`Connected as "${msg.name}".`)} In Saker, pick it from the repo menu in the message bar.`);
      console.log(c.dim(opt.readOnly ? "  Read-only: Saker can read and search this folder." : "  Saker can read and edit files in this folder and run commands here. Ctrl+C to disconnect."));
    } else if (msg.type === "error") {
      console.error(c.red(msg.message || "Saker refused the connection."));
      if (saved) { const s = await loadStore(); if (s[ROOT]) { delete s[ROOT].token; delete s[ROOT].server; } await fs.writeFile(STORE, JSON.stringify(s, null, 2), { mode: 0o600 }).catch(() => {}); }
      process.exit(1);
    } else if (msg.type === "req") {
      const res = await handle(msg);
      if (ws.readyState === 1) ws.send(JSON.stringify({ type: "res", id: msg.id, ...res }));
    }
  });
  ws.addEventListener("close", () => {
    clearInterval(ping);
    const wait = [1, 2, 5, 10, 30][Math.min(retry++, 4)];
    console.log(c.dim(`Disconnected. Reconnecting in ${wait}s…`));
    setTimeout(connect, wait * 1000);
  });
  ws.addEventListener("error", () => { /* close follows */ });
}

// Like Claude Code: before Saker touches a folder for the first time, ask whether you trust it.
async function confirmTrust() {
  const store = await loadStore();
  if (store[ROOT]?.trusted || opt.yes) return;
  if (!process.stdin.isTTY) {
    console.error(c.red("Run this in a terminal so you can confirm the folder, or add --yes."));
    process.exit(1);
  }
  console.log("");
  console.log(c.bold("Do you trust the files in this folder?"));
  console.log(`  ${ROOT}`);
  console.log(c.dim(opt.readOnly
    ? "  Saker will be able to read and search the files here."
    : "  Saker will be able to read and edit files here and run commands in this folder.\n  Only trust folders whose code you'd run yourself."));
  console.log("");
  console.log(`  ${c.bold("1.")} Yes, proceed`);
  console.log(`  ${c.bold("2.")} No, exit`);
  const rl = readline.createInterface({ input: process.stdin, output: process.stdout });
  const answer = (await rl.question("\n› ")).trim().toLowerCase();
  rl.close();
  if (!["1", "y", "yes"].includes(answer)) { console.log("Nothing was shared."); process.exit(0); }
  store[ROOT] = { ...(store[ROOT] || {}), trusted: true };
  await fs.mkdir(path.dirname(STORE), { recursive: true });
  await fs.writeFile(STORE, JSON.stringify(store, null, 2), { mode: 0o600 });
}

console.log(c.bold("Saker Connect"));
console.log(c.dim(`Folder: ${ROOT}`));
// Leaving stops what Saker started here (dev servers, watchers), so nothing keeps holding a port.
process.on("SIGINT", () => {
  const running = [...jobs.values()].filter((j) => j.exit == null).length;
  stopAllJobs();
  console.log(`\nDisconnected.${running ? ` Stopped ${running} background job${running > 1 ? "s" : ""}.` : ""}`);
  setTimeout(() => { for (const j of jobs.values()) killGroup(j, "SIGKILL"); process.exit(0); }, running ? 800 : 0);
});
process.on("SIGTERM", () => { stopAllJobs(); setTimeout(() => process.exit(0), 500); });
process.on("exit", () => { for (const j of jobs.values()) killGroup(j, "SIGKILL"); });
await confirmTrust();
console.log(c.dim(`Connecting to ${SERVER}…`));
connect();
